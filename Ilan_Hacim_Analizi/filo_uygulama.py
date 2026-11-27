import os
import io
import sqlite3
from datetime import datetime
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from openpyxl.utils import get_column_letter

# =====================================================================
# SAYFA AYARLARI VE KURUMSAL TASARIM
# =====================================================================
st.set_page_config(
    page_title="Kurumsal Filo Alım-Satım & Hacim Karar Destek",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    .karar-karti {
        padding: 18px 20px;
        border-radius: 12px;
        color: #111827;
        margin-bottom: 10px;
        border: 1px solid rgba(0,0,0,0.08);
        box-shadow: 0 2px 6px rgba(0,0,0,0.04);
    }
    .kart-alim { background: linear-gradient(135deg, #ecfdf5 0%, #d1fae5 100%); border-left: 6px solid #059669; }
    .kart-medyan { background: linear-gradient(135deg, #eff6ff 0%, #dbeafe 100%); border-left: 6px solid #2563eb; }
    .kart-satis { background: linear-gradient(135deg, #fff7ed 0%, #ffedd5 100%); border-left: 6px solid #ea580c; }
    .kart-baslik { font-size: 0.9rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; opacity: 0.8; }
    .kart-fiyat { font-size: 1.9rem; font-weight: 800; margin: 6px 0; }
    .kart-alt { font-size: 0.85rem; opacity: 0.85; line-height: 1.4; }
    .hacim-rozet {
        background-color: #1e293b;
        color: #f8fafc;
        padding: 10px 16px;
        border-radius: 10px;
        text-align: center;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# =====================================================================
# YARDIMCI FONKSİYONLAR
# =====================================================================
def veriyi_yukle(db_yolu: str) -> pd.DataFrame:
    if not os.path.exists(db_yolu):
        return pd.DataFrame()

    baglanti = sqlite3.connect(db_yolu)
    try:
        df = pd.read_sql_query("SELECT * FROM sahibinden_ilanlar", baglanti)
    except Exception:
        baglanti.close()
        return pd.DataFrame()
    baglanti.close()

    if df.empty:
        return df

    # Eski/yeni veritabanı uyumu için eksik sütunları güvenle tamamla
    gerekli_metin_sutunlari = [
        'Marka', 'Seri', 'Model', 'Paket', 'Vites', 'Yakit',
        'Ilan_Tarihi', 'Baslik', 'Ilan_Linki', 'Ekspertiz_Durumu'
    ]
    for col in gerekli_metin_sutunlari:
        if col not in df.columns:
            df[col] = None

    # Boş/None değerleri filtrelerde kaybolmaması için etiketle
    for col in ['Marka', 'Seri', 'Model', 'Paket', 'Vites', 'Yakit']:
        df[col] = (
            df[col]
            .fillna('Belirtilmemiş')
            .astype(str)
            .str.strip()
            .replace({'': 'Belirtilmemiş', 'None': 'Belirtilmemiş', 'nan': 'Belirtilmemiş'})
        )

    # Fiyatı sayıya çevir ("1.250.000 TL" -> 1250000.0)
    fiyat_str = (
        df['Fiyat'].astype(str)
        .str.replace('TL', '', regex=False)
        .str.replace('.', '', regex=False)
        .str.replace(',', '', regex=False)
        .str.replace(' ', '', regex=False)
        .str.strip()
    )
    df['Fiyat_Sayisal'] = pd.to_numeric(fiyat_str, errors='coerce')

    # Kilometreyi sayıya çevir ("85.000 km" -> 85000.0)
    km_str = (
        df['Kilometre'].astype(str)
        .str.replace('km', '', case=False, regex=False)
        .str.replace('.', '', regex=False)
        .str.replace(',', '', regex=False)
        .str.replace(' ', '', regex=False)
        .str.strip()
    )
    df['KM_Sayisal'] = pd.to_numeric(km_str, errors='coerce')

    # Yılı sayıya çevir
    df['Yil_Sayisal'] = pd.to_numeric(df['Yil'], errors='coerce')

    # Sadece geçerli fiyatı olanları tut (0 TL veya hatalı girişleri ele)
    df = df[df['Fiyat_Sayisal'].notna() & (df['Fiyat_Sayisal'] > 10000)].copy()
    return df


def secenek_listesi_olustur(seri: pd.Series, tumu_etiketi="Tümü"):
    """Her seçeneğin yanına kaç adet ilan olduğunu yazar: 'Renault (1.250)'"""
    sayim = seri.value_counts()
    secenekler = [f"{tumu_etiketi} ({len(seri):,})"]
    harita = {secenekler[0]: None}
    for deger, adet in sayim.items():
        etiket = f"{deger} ({adet:,})"
        secenekler.append(etiket)
        harita[etiket] = deger
    return secenekler, harita


def excel_olustur(df_kaynak: pd.DataFrame, sayfa_adi: str = "Veriler") -> bytes:
    tampon = io.BytesIO()
    with pd.ExcelWriter(tampon, engine='openpyxl') as writer:
        df_kaynak.to_excel(writer, index=False, sheet_name=sayfa_adi)
        ws = writer.sheets[sayfa_adi]
        for idx, col in enumerate(df_kaynak.columns):
            max_len = max(
                df_kaynak[col].astype(str).map(len).max() if not df_kaynak.empty else 0,
                len(str(col))
            ) + 4
            ws.column_dimensions[get_column_letter(idx + 1)].width = min(max_len, 48)
    return tampon.getvalue()


def tl_format(sayi: float) -> str:
    if pd.isna(sayi):
        return "-"
    return f"{sayi:,.0f} TL".replace(",", ".")


# =====================================================================
# SOL MENÜ (VERİTABANI, REFRESH VE KIRPMA AYARLARI)
# =====================================================================
st.sidebar.title("⚙️ Kontrol Merkezi")

# Veritabanı seçimi (klasördeki tüm .db dosyalarını otomatik görür)
mevcut_dbler = [f for f in os.listdir('.') if f.endswith('.db')]
varsayilan_db = 'yeni_filo_veritabani.db'
if varsayilan_db in mevcut_dbler:
    varsayilan_idx = mevcut_dbler.index(varsayilan_db)
else:
    varsayilan_idx = 0

if mevcut_dbler:
    secili_db = st.sidebar.selectbox("🗄️ Veritabanı Dosyası", mevcut_dbler, index=varsayilan_idx)
else:
    secili_db = st.sidebar.text_input("🗄️ Veritabanı Dosya Adı", value=varsayilan_db)

# Canlı Yenileme Butonu
if st.sidebar.button("🔄 Verileri Anında Yenile (Refresh)", type="primary", use_container_width=True):
    st.rerun()

st.sidebar.caption(f"Son okuma: {datetime.now().strftime('%H:%M:%S')}")
st.sidebar.divider()

# Veriyi canlı oku
ham_df = veriyi_yukle(secili_db)

if ham_df.empty:
    st.title("🚗 Kurumsal Filo Alım-Satım & Hacim Karar Destek")
    st.error(
        f"⚠️ **`{secili_db}`** veritabanı bulunamadı veya içinde henüz geçerli ilan yok.\n\n"
        "Lütfen `filo_uygulama.py` dosyasının `yeni_filo_veritabani.db` ile **aynı klasörde** olduğundan emin olun."
    )
    st.stop()

# Kırpma ve Marj Ayarları
st.sidebar.subheader("📐 Akıllı Fiyatlama Ayarları")

kirpma_orani = st.sidebar.slider(
    "Alt & Üst Eleme Oranı (%)",
    min_value=0, max_value=35, value=20, step=5,
    help="Örn: %20 seçilirse en ucuz %20 (hasarlı/riskli) ve en pahalı %20 (şişirilmiş) ilanlar dışarıda bırakılır; ortadaki %60'lık temiz piyasa analiz edilir."
)

alim_marji = st.sidebar.slider(
    "Hedef Alım Kâr Marjı (%)",
    min_value=2.0, max_value=25.0, value=8.0, step=0.5,
    help="Sağlıklı piyasa medyanının yüzde kaç altı 'Mantıklı Alım Fiyatı' sayılsın?"
)

hizli_satis_iskonto = st.sidebar.slider(
    "Hızlı Satış İskontosu (%)",
    min_value=0.0, max_value=10.0, value=2.5, step=0.5,
    help="Aracı hızla nakde çevirmek için sağlıklı piyasa medyanının yüzde kaç altına koymalısınız?"
)

# =====================================================================
# ÜST BAŞLIK VE CANLI VERİTABANI HACİM KÖŞESİ
# =====================================================================
baslik_col, hacim_col = st.columns([3.2, 1.3])
with baslik_col:
    st.title("🚗 Filo Alım-Satım & Piyasa Hacim Paneli")
    st.caption("Ekspertizsiz liste verilerinde uç değerleri (en ucuz / en pahalı dilimleri) temizleyerek gerçek alım-satım fiyat bandını hesaplar.")

with hacim_col:
    st.markdown(f"""
    <div class="hacim-rozet">
        <div style="font-size: 0.78rem; opacity: 0.8;">VERİTABANI TOPLAM HACİM</div>
        <div style="font-size: 1.55rem; color: #38bdf8;">{len(ham_df):,} İlan</div>
        <div style="font-size: 0.75rem; opacity: 0.75;">{ham_df['Marka'].nunique()} Marka • {ham_df['Seri'].nunique()} Seri</div>
    </div>
    """, unsafe_allow_html=True)

st.divider()

# =====================================================================
# SEKMELER
# =====================================================================
tab_analiz, tab_hacim = st.tabs([
    "🎯 Araç Fiyatlandırma & Alım-Satım Kararı",
    "📊 Genel Veritabanı Hacim Raporu"
])

# =====================================================================
# SEKME 1: ARAÇ SEÇİMİ VE AKILLI FİYATLAMA
# =====================================================================
with tab_analiz:
    st.subheader("1️⃣ Araç Filtreleme (Kademeli Seçim)")

    # 1. Satır: Marka -> Seri -> Model -> Paket
    f1, f2, f3, f4 = st.columns(4)

    with f1:
        marka_secenek, marka_harita = secenek_listesi_olustur(ham_df['Marka'], "Tüm Markalar")
        secili_marka_lbl = st.selectbox("Marka", marka_secenek)
        secili_marka = marka_harita[secili_marka_lbl]

    df_step1 = ham_df if secili_marka is None else ham_df[ham_df['Marka'] == secili_marka]

    with f2:
        seri_secenek, seri_harita = secenek_listesi_olustur(df_step1['Seri'], "Tüm Seriler")
        secili_seri_lbl = st.selectbox("Seri", seri_secenek)
        secili_seri = seri_harita[secili_seri_lbl]

    df_step2 = df_step1 if secili_seri is None else df_step1[df_step1['Seri'] == secili_seri]

    with f3:
        model_secenek, model_harita = secenek_listesi_olustur(df_step2['Model'], "Tüm Modeller")
        secili_model_lbl = st.selectbox("Model", model_secenek)
        secili_model = model_harita[secili_model_lbl]

    df_step3 = df_step2 if secili_model is None else df_step2[df_step2['Model'] == secili_model]

    with f4:
        paket_secenek, paket_harita = secenek_listesi_olustur(df_step3['Paket'], "Tüm Paketler")
        secili_paket_lbl = st.selectbox("Paket", paket_secenek)
        secili_paket = paket_harita[secili_paket_lbl]

    df_step4 = df_step3 if secili_paket is None else df_step3[df_step3['Paket'] == secili_paket]

    # 2. Satır: Vites, Yakıt, Yıl Aralığı, KM Aralığı
    f5, f6, f7, f8 = st.columns(4)

    with f5:
        vites_secenek, vites_harita = secenek_listesi_olustur(df_step4['Vites'], "Tümü")
        secili_vites = vites_harita[st.selectbox("Vites Tipi", vites_secenek)]

    df_step5 = df_step4 if secili_vites is None else df_step4[df_step4['Vites'] == secili_vites]

    with f6:
        yakit_secenek, yakit_harita = secenek_listesi_olustur(df_step5['Yakit'], "Tümü")
        secili_yakit = yakit_harita[st.selectbox("Yakıt Tipi", yakit_secenek)]

    df_step6 = df_step5 if secili_yakit is None else df_step5[df_step5['Yakit'] == secili_yakit]

    with f7:
        gecerli_yillar = df_step6['Yil_Sayisal'].dropna()
        if not gecerli_yillar.empty and gecerli_yillar.min() < gecerli_yillar.max():
            y_min, y_max = int(gecerli_yillar.min()), int(gecerli_yillar.max())
            secili_yil_araligi = st.slider("Model Yılı Aralığı", y_min, y_max, (y_min, y_max))
            df_step7 = df_step6[
                (df_step6['Yil_Sayisal'].isna()) |
                ((df_step6['Yil_Sayisal'] >= secili_yil_araligi[0]) & (df_step6['Yil_Sayisal'] <= secili_yil_araligi[1]))
            ]
        else:
            st.info(f"Yıl: {int(gecerli_yillar.iloc[0]) if not gecerli_yillar.empty else 'Belirtilmemiş'}")
            df_step7 = df_step6

    with f8:
        gecerli_kmler = df_step7['KM_Sayisal'].dropna()
        if not gecerli_kmler.empty and gecerli_kmler.min() < gecerli_kmler.max():
            k_min, k_max = int(gecerli_kmler.min()), int(gecerli_kmler.max())
            secili_km_araligi = st.slider("Kilometre Aralığı", k_min, k_max, (k_min, k_max), step=5000)
            df_filtreli = df_step7[
                (df_step7['KM_Sayisal'].isna()) |
                ((df_step7['KM_Sayisal'] >= secili_km_araligi[0]) & (df_step7['KM_Sayisal'] <= secili_km_araligi[1]))
            ].copy()
        else:
            st.info("KM aralığı tek değer / boş")
            df_filtreli = df_step7.copy()

    st.divider()

    # =================================================================
    # AKILLI KIRPMA (İLK %20 VE SON %20 ELEME) MOTORU
    # =================================================================
    toplam_secili = len(df_filtreli)

    if toplam_secili == 0:
        st.warning("Seçtiğiniz filtrelere uygun ilan bulunamadı. Lütfen filtreleri biraz genişletin.")
        st.stop()

    df_sirali = df_filtreli.sort_values(by='Fiyat_Sayisal', ascending=True).reset_index(drop=True)

    # Kırpma hesabı: En az 3 araç ortada kalacak şekilde uygula
    kirpma_adet = int(toplam_secili * (kirpma_orani / 100.0))
    if toplam_secili - (2 * kirpma_adet) < 3:
        kirpma_adet = 0
        kirpma_uygulandi = False
    else:
        kirpma_uygulandi = (kirpma_adet > 0)

    # Bölgeleri etiketle
    bolgeler = []
    for i in range(toplam_secili):
        if kirpma_uygulandi and i < kirpma_adet:
            bolgeler.append("🔴 Alt Dilim (Elenen - Ucuz/Riskli)")
        elif kirpma_uygulandi and i >= (toplam_secili - kirpma_adet):
            bolgeler.append("🟠 Üst Dilim (Elenen - Pahalı/Şişirilmiş)")
        else:
            bolgeler.append("🟢 Sağlıklı Piyasa Gövdesi")

    df_sirali['Piyasa_Bolgesi'] = bolgeler
    saglikli_df = df_sirali[df_sirali['Piyasa_Bolgesi'] == "🟢 Sağlıklı Piyasa Gövdesi"].copy()

    # Temel İstatistikler (Sağlıklı Gövde Üzerinden)
    medyan_fiyat = saglikli_df['Fiyat_Sayisal'].median()
    ortalama_fiyat = saglikli_df['Fiyat_Sayisal'].mean()
    saglikli_min = saglikli_df['Fiyat_Sayisal'].min()
    saglikli_max = saglikli_df['Fiyat_Sayisal'].max()
    q25_fiyat = saglikli_df['Fiyat_Sayisal'].quantile(0.25)
    q75_fiyat = saglikli_df['Fiyat_Sayisal'].quantile(0.75)

    # Alım ve Satım Karar Fiyatları
    ideal_alim = medyan_fiyat * (1 - alim_marji / 100.0)
    tavan_alim = medyan_fiyat * (1 - max(0.0, alim_marji - 2.5) / 100.0)
    hizli_satis = medyan_fiyat * (1 - hizli_satis_iskonto / 100.0)
    ideal_satis = medyan_fiyat
    ust_satis = q75_fiyat

    # Seçili Araç Özeti & Kırpma Bilgisi
    secim_metni = " / ".join([x for x in [secili_marka, secili_seri, secili_model, secili_paket] if x]) or "Tüm Veritabanı"
    st.subheader(f"2️⃣ Fiyat Analizi & Karar Özeti: **{secim_metni}**")

    if kirpma_uygulandi:
        st.info(
            f"📌 Toplam **{toplam_secili:,} ilan** fiyata göre sıralandı. "
            f"En ucuz **{kirpma_adet} ilan** (%{kirpma_orani}) ve en pahalı **{kirpma_adet} ilan** (%{kirpma_orani}) analiz dışı bırakıldı. "
            f"Hesaplamalar ortadaki **{len(saglikli_df):,} temiz piyasa ilanı** üzerinden yapılmaktadır."
        )
    else:
        st.warning(
            f"📌 Seçili kriterde **{toplam_secili} ilan** bulunduğu için uç değer kırpması uygulanmadı; "
            "tüm ilanlar doğrudan hesaplamaya dahil edildi."
        )

    # 3 BÜYÜK KARAR KARTI
    c_alim, c_medyan, c_satis = st.columns(3)

    with c_alim:
        st.markdown(f"""
        <div class="karar-karti kart-alim">
            <div class="kart-baslik">🟢 Mantıklı Alım Fiyatı (Alış)</div>
            <div class="kart-fiyat">{tl_format(ideal_alim)}</div>
            <div class="kart-alt">
                <b>Pazarlık Tavan Sınırı:</b> {tl_format(tavan_alim)}<br>
                <b>Hedef Marj:</b> Medyanın -%{alim_marji:.1f} altı<br>
                <i>Bu bandın altındaki temiz araçlar alım için kârlıdır.</i>
            </div>
        </div>
        """, unsafe_allow_html=True)

    with c_medyan:
        st.markdown(f"""
        <div class="karar-karti kart-medyan">
            <div class="kart-baslik">🔵 Gerçek Piyasa Medyanı</div>
            <div class="kart-fiyat">{tl_format(medyan_fiyat)}</div>
            <div class="kart-alt">
                <b>Sağlıklı Ortalama:</b> {tl_format(ortalama_fiyat)}<br>
                <b>Sağlıklı Piyasa Bandı:</b> {tl_format(saglikli_min)} – {tl_format(saglikli_max)}<br>
                <b>Analiz Edilen Hacim:</b> {len(saglikli_df):,} / {toplam_secili:,} İlan
            </div>
        </div>
        """, unsafe_allow_html=True)

    with c_satis:
        st.markdown(f"""
        <div class="karar-karti kart-satis">
            <div class="kart-baslik">🟠 Mantıklı Satış Fiyatı (Satış)</div>
            <div class="kart-fiyat">{tl_format(hizli_satis)}</div>
            <div class="kart-alt">
                <b>Hızlı Nakit Satış (-%{hizli_satis_iskonto:.1f}):</b> {tl_format(hizli_satis)}<br>
                <b>Normal Perakende Satış:</b> {tl_format(ideal_satis)}<br>
                <b>Üst Band (Temiz / Düşük KM):</b> {tl_format(ust_satis)}
            </div>
        </div>
        """, unsafe_allow_html=True)

    # =================================================================
    # HIZLI KM BAZLI TEKLİF KONTROLÜ
    # =================================================================
    gecerli_km_saglikli = saglikli_df.dropna(subset=['KM_Sayisal'])
    if len(gecerli_km_saglikli) >= 5:
        with st.expander("🧮 Belirli Bir Kilometre İçin Hızlı Alım/Satım Kontrolü (Opsiyonel)", expanded=False):
            km_col1, km_col2 = st.columns([1, 2.5])
            with km_col1:
                hedef_km = st.number_input(
                    "İncelediğiniz Aracın Kilometresi",
                    min_value=0, max_value=600000,
                    value=int(gecerli_km_saglikli['KM_Sayisal'].median()),
                    step=5000
                )
            gecerli_km_saglikli = gecerli_km_saglikli.copy()
            gecerli_km_saglikli['KM_Fark'] = (gecerli_km_saglikli['KM_Sayisal'] - hedef_km).abs()
            yakin_araclar = gecerli_km_saglikli.sort_values('KM_Fark').head(min(15, max(5, len(gecerli_km_saglikli) // 3)))
            km_medyan = yakin_araclar['Fiyat_Sayisal'].median()
            km_alim = km_medyan * (1 - alim_marji / 100.0)
            km_hizli_satis = km_medyan * (1 - hizli_satis_iskonto / 100.0)

            with km_col2:
                st.markdown(
                    f"**{hedef_km:,} KM** civarındaki en yakın **{len(yakin_araclar)} sağlıklı emsal** baz alındığında:\n"
                    f"- 🟢 **Önerilen Alım:** `{tl_format(km_alim)}`  |  "
                    f"🔵 **KM Emsal Medyanı:** `{tl_format(km_medyan)}`  |  "
                    f"🟠 **Hızlı Satış:** `{tl_format(km_hizli_satis)}`"
                )

    st.divider()

    # =================================================================
    # GRAFİKLER (FİYAT HİSTOGRAMI + KM-FİYAT DAĞILIMI)
    # =================================================================
    g1, g2 = st.columns(2)

    renk_haritasi = {
        "🔴 Alt Dilim (Elenen - Ucuz/Riskli)": "#ef4444",
        "🟢 Sağlıklı Piyasa Gövdesi": "#10b981",
        "🟠 Üst Dilim (Elenen - Pahalı/Şişirilmiş)": "#f59e0b"
    }

    with g1:
        st.markdown("#### 📊 Fiyat Yığılım Grafiği (Kırpma Bölgeleri)")
        fig_hist = px.histogram(
            df_sirali,
            x='Fiyat_Sayisal',
            color='Piyasa_Bolgesi',
            nbins=30,
            color_discrete_map=renk_haritasi,
            labels={'Fiyat_Sayisal': 'İlan Fiyatı (TL)', 'count': 'İlan Adedi', 'Piyasa_Bolgesi': 'Bölge'}
        )
        fig_hist.add_vline(x=ideal_alim, line_dash="dash", line_color="#059669", annotation_text="Alım Hedefi", annotation_position="top left")
        fig_hist.add_vline(x=medyan_fiyat, line_dash="solid", line_color="#2563eb", annotation_text="Sağlıklı Medyan", annotation_position="top right")
        fig_hist.update_layout(height=400, legend=dict(orientation="h", yanchor="bottom", y=-0.35, xanchor="center", x=0.5))
        st.plotly_chart(fig_hist, use_container_width=True)

    with g2:
        st.markdown("#### 📉 Kilometre - Fiyat Dağılımı")
        km_grafik_df = df_sirali.dropna(subset=['KM_Sayisal'])
        if not km_grafik_df.empty:
            fig_scat = px.scatter(
                km_grafik_df,
                x='KM_Sayisal',
                y='Fiyat_Sayisal',
                color='Piyasa_Bolgesi',
                color_discrete_map=renk_haritasi,
                hover_data=['Ilan_No', 'Baslik', 'Yil', 'Vites', 'Yakit', 'Fiyat'],
                labels={'KM_Sayisal': 'Kilometre', 'Fiyat_Sayisal': 'Fiyat (TL)', 'Piyasa_Bolgesi': 'Bölge'}
            )
            fig_scat.add_hline(y=medyan_fiyat, line_dash="dot", line_color="#2563eb", annotation_text="Medyan")
            fig_scat.update_layout(height=400, legend=dict(orientation="h", yanchor="bottom", y=-0.35, xanchor="center", x=0.5))
            st.plotly_chart(fig_scat, use_container_width=True)
        else:
            st.info("Bu seçimde grafik çizilecek geçerli kilometre verisi bulunamadı.")

    st.divider()

    # =================================================================
    # İLAN LİSTESİ VE EXCEL ÇIKTISI
    # =================================================================
    st.subheader("3️⃣ Seçili İlan Listesi")

    liste_col1, liste_col2 = st.columns([2, 1])
    with liste_col1:
        gorunum_modu = st.radio(
            "Listede Gösterilecek İlanlar:",
            ["🟢 Sadece Sağlıklı Piyasa Gövdesi", "📋 Tüm İlanlar (Elenenler Dahil)", "🔴 Sadece Alt Dilim (Ucuz / Fırsat Kontrolü)"],
            horizontal=True
        )

    if gorunum_modu.startswith("🟢"):
        tablo_df = saglikli_df.copy()
    elif gorunum_modu.startswith("🔴"):
        tablo_df = df_sirali[df_sirali['Piyasa_Bolgesi'].str.startswith("🔴")].copy()
    else:
        tablo_df = df_sirali.copy()

    gosterim_sutunlari = [
        'Piyasa_Bolgesi', 'Ilan_No', 'Marka', 'Seri', 'Model', 'Paket',
        'Yil', 'Kilometre', 'Vites', 'Yakit', 'Fiyat_Sayisal', 'Ilan_Tarihi', 'Baslik', 'Ilan_Linki'
    ]
    mevcut_gosterim = [c for c in gosterim_sutunlari if c in tablo_df.columns]

    with liste_col2:
        excel_bytes = excel_olustur(tablo_df[mevcut_gosterim], sayfa_adi="Fiyat_Analizi")
        st.download_button(
            label=f"📥 Bu Listeyi Excel İndir ({len(tablo_df)} İlan)",
            data=excel_bytes,
            file_name=f"Filo_Analiz_{datetime.now().strftime('%Y-%m-%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True
        )

    st.dataframe(
        tablo_df[mevcut_gosterim],
        column_config={
            "Piyasa_Bolgesi": "Bölge",
            "Ilan_No": "İlan No",
            "Fiyat_Sayisal": st.column_config.NumberColumn("Fiyat", format="%d TL"),
            "Ilan_Linki": st.column_config.LinkColumn("İlan", display_text="İlana Git 🔗")
        },
        hide_index=True,
        use_container_width=True
    )


# =====================================================================
# SEKME 2: GENEL VERİTABANI HACİM RAPORU (SÜPERVİZÖR ÖZETİ)
# =====================================================================
with tab_hacim:
    st.subheader("📊 Veritabanı Marka / Seri / Model / Paket Hacim Özeti")
    st.caption("Şimdiye kadar veritabanına çektiğiniz tüm araçların ilan adetleri, medyan fiyatları ve ortalama kilometreleri.")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Toplam İlan", f"{len(ham_df):,}")
    k2.metric("Farklı Marka", f"{ham_df['Marka'].nunique():,}")
    k3.metric("Farklı Seri", f"{ham_df['Seri'].nunique():,}")
    k4.metric("Genel Medyan Fiyat", tl_format(ham_df['Fiyat_Sayisal'].median()))

    gruplama_seviyesi = st.multiselect(
        "Hangi Kırılımda Gruplamak İstersiniz?",
        options=['Marka', 'Seri', 'Model', 'Paket', 'Vites', 'Yakit', 'Yil'],
        default=['Marka', 'Seri', 'Model', 'Paket']
    )

    if gruplama_seviyesi:
        ozet_df = (
            ham_df.groupby(gruplama_seviyesi, dropna=False)
            .agg(
                Ilan_Adedi=('Ilan_No', 'count'),
                Medyan_Fiyat=('Fiyat_Sayisal', 'median'),
                Ortalama_Fiyat=('Fiyat_Sayisal', 'mean'),
                Min_Fiyat=('Fiyat_Sayisal', 'min'),
                Max_Fiyat=('Fiyat_Sayisal', 'max'),
                Ortalama_KM=('KM_Sayisal', 'mean')
            )
            .reset_index()
            .sort_values(by='Ilan_Adedi', ascending=False)
        )

        ozet_df['Medyan_Fiyat'] = ozet_df['Medyan_Fiyat'].round(0)
        ozet_df['Ortalama_Fiyat'] = ozet_df['Ortalama_Fiyat'].round(0)
        ozet_df['Ortalama_KM'] = ozet_df['Ortalama_KM'].round(0)

        st.download_button(
            label="📥 Hacim Özet Tablosunu Excel (.xlsx) İndir",
            data=excel_olustur(ozet_df, sayfa_adi="Hacim_Ozeti"),
            file_name=f"Piyasa_Hacim_Ozeti_{datetime.now().strftime('%Y-%m-%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary"
        )

        st.dataframe(
            ozet_df,
            column_config={
                "Ilan_Adedi": st.column_config.NumberColumn("İlan Adedi", format="%d"),
                "Medyan_Fiyat": st.column_config.NumberColumn("Medyan Fiyat", format="%d TL"),
                "Ortalama_Fiyat": st.column_config.NumberColumn("Ort. Fiyat", format="%d TL"),
                "Min_Fiyat": st.column_config.NumberColumn("En Düşük", format="%d TL"),
                "Max_Fiyat": st.column_config.NumberColumn("En Yüksek", format="%d TL"),
                "Ortalama_KM": st.column_config.NumberColumn("Ort. KM", format="%d km"),
            },
            hide_index=True,
            use_container_width=True
        )
    else:
        st.info("Lütfen en az bir gruplama sütunu seçin.")