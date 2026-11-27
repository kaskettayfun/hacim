import sqlite3
import urllib.parse
import winsound
import re
import traceback
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from bs4 import BeautifulSoup

# =====================================================================
# VERİTABANI ADI
# =====================================================================
DB_ADI = 'yeni_filo_veritabani.db'

PARCA_SOZLUGU = {
    'front-bumper': 'Ön Tampon', 'front-hood': 'Kaput', 'roof': 'Tavan',
    'front-right-mudguard': 'Sağ Ön Çamurluk', 'front-right-door': 'Sağ Ön Kapı',
    'rear-right-door': 'Sağ Arka Kapı', 'rear-right-mudguard': 'Sağ Arka Çamurluk',
    'front-left-mudguard': 'Sol Ön Çamurluk', 'front-left-door': 'Sol Ön Kapı',
    'rear-left-door': 'Sol Arka Kapı', 'rear-left-mudguard': 'Sol Arka Çamurluk',
    'rear-hood': 'Bagaj', 'rear-bumper': 'Arka Tampon'
}

ANA_KATEGORILER = {
    'Anasayfa', 'Vasıta', 'Otomobil', 'Arazi, SUV & Pickup', 'Ticari Araçlar',
    'Minivan & Panelvan', 'Elektrikli Araçlar', 'Elektrikli Otomobil', 'Elektrikli SUV',
    'Motosiklet', 'Emlak', 'Tüm İlanlar', 'İkinci El ve Sıfır Alışveriş',
    'Yedek Parça, Aksesuar, Donanım & Tuning', 'İş Makineleri & Sanayi',
    'Ustalar ve Hizmetler', 'Özel Ders Verenler', 'İş İlanları',
    'Hayvanlar Alemi', 'Yardımcı Arayanlar', 'Kiralık Araçlar', 'Hasarlı Araçlar',
    'Klasik Araçlar', 'Modifiye Araçlar', 'Karavan', 'Deniz Araçları', 'Hava Araçları',
    'ATV', 'UTV', 'Engelli Plakalı Araçlar'
}

YENI_SUTUNLAR = [
    "Kilometre", "Yil", "Ilan_Tarihi", "Marka", "Seri", "Model", "Paket",
    "Yakit", "Vites", "Ilk_Fiyat", "Eski_Fiyat", "Guncel_Fiyat",
    "Fiyat_Degisimi", "Fiyat_Tarihcesi", "Kimden", "Magaza_Linki",
    "Satildi", "Son_Gorulme_Tarihi", "Arac_Durumu", "Kasa_Tipi",
    "Motor_Gucu", "Motor_Hacmi", "Renk", "Garanti", "Agir_Hasar"
]


def veritabani_hazirla():
    """
    Sunucu ilk açıldığında 1 kez çalışır:
    1) Yeni sütunları açar,
    2) Veritabanına önceden sızmış sahte/tuzak (-sb2f- veya noktalı tarihli) satırları temizler,
    3) Mevcut 150.000+ gerçek ilanın fiyatını 'Ilk_Fiyat' olarak koruma altına alır,
    4) Hız indekslerini oluşturur.
    """
    baglanti = sqlite3.connect(DB_ADI)
    imlec = baglanti.cursor()

    imlec.execute('''CREATE TABLE IF NOT EXISTS sahibinden_ilanlar (
                        Ilan_No TEXT PRIMARY KEY, 
                        Marka TEXT, 
                        Seri TEXT, 
                        Model TEXT,
                        Paket TEXT,
                        Yil TEXT, 
                        Kilometre TEXT, 
                        Vites TEXT, 
                        Yakit TEXT,
                        Fiyat TEXT,
                        Ilk_Fiyat TEXT,
                        Eski_Fiyat TEXT,
                        Guncel_Fiyat TEXT,
                        Fiyat_Degisimi TEXT,
                        Fiyat_Tarihcesi TEXT,
                        Baslik TEXT, 
                        Ilan_Tarihi TEXT,
                        Kimden TEXT,
                        Magaza_Linki TEXT,
                        Satildi TEXT,
                        Son_Gorulme_Tarihi TEXT,
                        Arac_Durumu TEXT, 
                        Kasa_Tipi TEXT,
                        Motor_Gucu TEXT, 
                        Motor_Hacmi TEXT, 
                        Renk TEXT,
                        Garanti TEXT, 
                        Agir_Hasar TEXT, 
                        Ekspertiz_Durumu TEXT,
                        Ilan_Linki TEXT)''')

    for sutun in YENI_SUTUNLAR:
        try:
            imlec.execute(f"ALTER TABLE sahibinden_ilanlar ADD COLUMN {sutun} TEXT")
        except Exception:
            pass

    # Önceden veritabanına girmiş sahte/gizli satırları otomatik temizle
    imlec.execute("SELECT Ilan_No, Ilan_Tarihi, Ilan_Linki FROM sahibinden_ilanlar")
    sahte_idler = []
    for ilan_no, tarih, link in imlec.fetchall():
        tarih_str = str(tarih or '').strip()
        link_str = str(link or '').lower()
        if re.match(r'^\d{1,2}\.\d{1,2}\.\d{4}$', tarih_str) or '-sb2f-' in link_str:
            sahte_idler.append((ilan_no,))

    if sahte_idler:
        imlec.executemany("DELETE FROM sahibinden_ilanlar WHERE Ilan_No = ?", sahte_idler)
        print(f"🧹 Başlangıç Temizliği: Veritabanındaki {len(sahte_idler)} adet sahte/gizli satır temizlendi!")

    # Mevcut gerçek ilanların fiyatını 'Ilk_Fiyat' ve 'Guncel_Fiyat' olarak kilitle
    imlec.execute("""
        UPDATE sahibinden_ilanlar 
        SET Ilk_Fiyat = Fiyat,
            Guncel_Fiyat = COALESCE(Guncel_Fiyat, Fiyat)
        WHERE Ilk_Fiyat IS NULL AND Fiyat IS NOT NULL AND Fiyat != 'Fiyat Yok'
    """)

    # 150.000+ satırda yüksek hız için indeksler
    imlec.execute("CREATE INDEX IF NOT EXISTS idx_arac_grup ON sahibinden_ilanlar (Marka, Seri, Model, Paket)")
    imlec.execute("CREATE INDEX IF NOT EXISTS idx_gorulme_satildi ON sahibinden_ilanlar (Son_Gorulme_Tarihi, Satildi)")

    baglanti.commit()
    baglanti.close()


def db_baglan():
    baglanti = sqlite3.connect(DB_ADI)
    return baglanti, baglanti.cursor()


def temiz_deger(val):
    if not val:
        return None
    v = " ".join(str(val).split()).strip()
    if v in ['', '-', 'Yok', 'Belirtilmemiş', 'None']:
        return None
    return v


def fiyat_sayiya_cevir(fiyat_str):
    if not fiyat_str or fiyat_str == "Fiyat Yok":
        return None
    temiz = re.sub(r'[^\d]', '', str(fiyat_str))
    return int(temiz) if temiz.isdigit() and int(temiz) > 0 else None


def fiyat_guncelleme_hesapla(mevcut_kayit, yeni_fiyat, bugun):
    """
    Aynı ilanın 1-2-3 ay sonraki fiyat dalgalanmalarını yakalar.
    mevcut_kayit: (Fiyat, Ilk_Fiyat, Eski_Fiyat, Guncel_Fiyat, Fiyat_Degisimi, Fiyat_Tarihcesi)
    """
    yeni_sayi = fiyat_sayiya_cevir(yeni_fiyat)

    if mevcut_kayit is None:
        ilk = yeni_fiyat if yeni_sayi else None
        guncel = yeni_fiyat if yeni_sayi else None
        tarihce = f"{bugun}: {yeni_fiyat}" if yeni_sayi else None
        return (yeni_fiyat, ilk, None, guncel, None, tarihce, False)

    m_fiyat, m_ilk, m_eski, m_guncel, m_degisim, m_tarihce = mevcut_kayit
    ilk_fiyat = m_ilk or (m_fiyat if fiyat_sayiya_cevir(m_fiyat) else None) or (yeni_fiyat if yeni_sayi else None)
    son_bilinen = m_guncel or m_fiyat
    eski_sayi = fiyat_sayiya_cevir(son_bilinen)

    if yeni_sayi and eski_sayi and yeni_sayi != eski_sayi:
        eski_fiyat = son_bilinen
        guncel_fiyat = yeni_fiyat
        ilk_sayi = fiyat_sayiya_cevir(ilk_fiyat) or eski_sayi
        fark = yeni_sayi - ilk_sayi

        if fark > 0:
            fiyat_degisimi = f"+{fark:,} TL".replace(",", ".")
        elif fark < 0:
            fiyat_degisimi = f"-{abs(fark):,} TL".replace(",", ".")
        else:
            fiyat_degisimi = "0 TL"

        baslangic_tarihce = m_tarihce if m_tarihce else ilk_fiyat
        fiyat_tarihcesi = f"{baslangic_tarihce} -> {bugun}: {yeni_fiyat}"
        return (yeni_fiyat, ilk_fiyat, eski_fiyat, guncel_fiyat, fiyat_degisimi, fiyat_tarihcesi, True)

    kayit_fiyat = yeni_fiyat if yeni_sayi else (son_bilinen or "Fiyat Yok")
    guncel_fiyat = yeni_fiyat if yeni_sayi else (m_guncel or son_bilinen)
    tarihce = m_tarihce or (ilk_fiyat if ilk_fiyat else None)
    return (kayit_fiyat, ilk_fiyat, m_eski, guncel_fiyat, m_degisim, tarihce, False)


def magaza_url_ayikla(soup_veya_etiket):
    yasakli_alt_alanlar = {
        'www', 'secure', 'banaozel', 'yardim', 's0', 's1', 's2',
        'i0', 'shbdn', 'kurumsal', 'emlak', 'vasita', 'm'
    }
    for a_el in soup_veya_etiket.find_all('a', href=True):
        h = a_el['href'].strip()
        eslesme = re.match(r'^https?://([a-z0-9\-]+)\.sahibinden\.com/?', h, flags=re.IGNORECASE)
        if eslesme:
            alt_alan = eslesme.group(1).lower()
            if alt_alan not in yasakli_alt_alanlar:
                return f"https://{alt_alan}.sahibinden.com"
    return None


def satirdan_rozet_ve_magaza_coz(satir):
    kimden = None
    rozet_gorselleri = satir.select('div.search-result-badge img, td.searchResultsTitleValue .badge img')
    for img in rozet_gorselleri:
        ebeveyn = img.find_parent('div', class_='badge')
        if ebeveyn:
            eb_class = " ".join(ebeveyn.get('class', [])).lower()
            eb_style = (ebeveyn.get('style') or '').lower().replace(' ', '')
            if 'hidden' in eb_class or 'd-none' in eb_class or 'display:none' in eb_style:
                continue

        img_style = (img.get('style') or '').lower().replace(' ', '')
        if 'display:none' in img_style:
            continue

        src = (img.get('src') or img.get('data-src') or '').lower()
        alt_title = f"{img.get('title') or ''} {img.get('alt') or ''}".lower()

        if '/store/badge/' in src or 'vehiclepremium' in src or 'authorizeddealer' in src:
            if any(k in src or k in alt_title for k in ['authorized', 'dealer', 'yetkili', 'bayi']):
                kimden = 'Yetkili Bayiden'
            else:
                kimden = 'Galeriden'
            break

    if not kimden:
        rozet_kutusu = satir.select_one('div.search-result-badge')
        if rozet_kutusu:
            rozet_metni = " ".join(rozet_kutusu.text.split()).lower()
            if 'yetkili' in rozet_metni or 'bayi' in rozet_metni:
                kimden = 'Yetkili Bayiden'
            elif 'galeri' in rozet_metni:
                kimden = 'Galeriden'

    magaza_linki = magaza_url_ayikla(satir)
    return kimden, magaza_linki


def metinden_vites_yakit_bul(metin):
    if not metin:
        return None, None
    m_temiz = re.sub(r'[\(\)\/\,\-]', ' ', metin.lower())
    m = " " + " ".join(m_temiz.split()) + " "
    vites, yakit = None, None

    if any(k in m for k in [' yarı otomatik ', ' yari otomatik ']):
        vites = 'Yarı Otomatik'
    elif any(k in m for k in [' otomatik ', ' oto ', ' auto ', ' dsg ', ' edc ', ' eat8 ', ' eat6 ', ' dct ', ' tct ', ' cvt ', ' tronic ', ' tiptronic ', ' geartronic ', ' powershift ', ' s tronic ', ' stronic ', ' e tense ']):
        vites = 'Otomatik'
    elif any(k in m for k in [' manuel ', ' düz vites ', ' duz vites ']):
        vites = 'Manuel'

    low_raw = metin.lower()
    if 'plug-in' in low_raw or 'plug in' in low_raw or 'phev' in m:
        yakit = 'Benzin (Plug-in Hibrit)' if 'benzin' in low_raw else 'Plug-in Hibrit'
    elif 'hafif hibrit' in low_raw or 'mhev' in m:
        yakit = 'Dizel (Hafif Hibrit)' if 'dizel' in low_raw else 'Benzin (Hafif Hibrit)'
    elif 'hibrit' in m or 'hybrid' in m or 'hybrit' in m or 'e tense' in m or 'e tech' in m:
        if 'benzin' in low_raw:
            yakit = 'Benzin (Hibrit)'
        elif 'dizel' in low_raw:
            yakit = 'Dizel (Hibrit)'
        else:
            yakit = 'Hibrit'
    elif 'lpg' in m or 'eco g' in m or 'ecog' in m:
        yakit = 'Benzin (LPG)'
    elif any(k in m for k in [' dizel ', ' diesel ', ' dci ', ' tdi ', ' bluehdi ', ' hdi ', ' multijet ', ' cdti ', ' tdci ', ' crdi ', ' d 4d ', ' bluedci ']):
        yakit = 'Dizel'
    elif any(k in m for k in [' elektrik ', ' elektrikli ', ' electric ', ' togg ', ' t10x ', ' t10f ', ' tesla ']):
        yakit = 'Elektrik'
    elif any(k in m for k in [' benzin ', ' benzinli ', ' tsi ', ' tce ', ' vti ', ' puretech ', ' tfsi ', ' gdi ', ' tgdi ', ' ecotsi ']):
        yakit = 'Benzin'

    return vites, yakit


def ust_bar_zincirini_oku(soup):
    zincir = []
    seciciler = soup.select('div.search-result-bc ul li.bc-item, div.classifiedBreadCrumb ul li')
    for li in seciciler:
        a_el = li.find('a', recursive=False) or li.find('span', recursive=False) or li.find('a')
        if not a_el:
            continue
        span_el = a_el.find('span')
        txt = (span_el.text if span_el else (a_el.get('title') or a_el.text or '')).strip()
        txt = re.sub(r'\(\d+[\.\d]*\)', '', txt).strip()

        if txt and txt not in ANA_KATEGORILER and 'İlan No' not in txt:
            if txt not in zincir:
                zincir.append(txt)

    if not zincir:
        for el in soup.select('#searchResultLeft-category ul li a.selected, #_cllpsID_c ~ dd ul li a.selected'):
            txt = (el.get('title') or el.text or '').strip()
            txt = re.sub(r'\(\d+[\.\d]*\)', '', txt).strip()
            if txt and txt not in ANA_KATEGORILER:
                if txt not in zincir:
                    zincir.append(txt)

    return zincir


def sayfa_baglamini_coz(soup):
    baglam = {
        'Zincir': [],
        'Marka': None, 'Seri': None, 'Model': None, 'Paket': None,
        'Vites': None, 'Yakit': None
    }

    secili_kutular = soup.select('ul.selectedFormEnumValues a.checked, a.facetedCheckbox.checked')
    for kutu in secili_kutular:
        secim_metni = (kutu.get('title') or kutu.get('data-title') or kutu.text or '').strip()
        if not secim_metni:
            continue

        ust_bolum = kutu.find_parent(['dl', 'div'], class_=re.compile(r'search-filter-section|selected'))
        bolum_basligi = ""
        if ust_bolum:
            dt_el = ust_bolum.find('dt')
            if dt_el:
                bolum_basligi = dt_el.text.strip().lower()

        secim_low = secim_metni.lower()
        if 'yakıt' in bolum_basligi or 'yakit' in bolum_basligi or any(k in secim_low for k in ['benzin', 'dizel', 'hibrit', 'hybrid', 'elektrik', 'lpg']):
            baglam['Yakit'] = secim_metni
        elif 'vites' in bolum_basligi or any(k in secim_low for k in ['otomatik', 'manuel', 'düz']):
            baglam['Vites'] = secim_metni

    if not baglam['Yakit'] or not baglam['Vites']:
        for item in soup.select('.searched-values li, .search-filter-tag'):
            metin = " ".join(item.text.split())
            if 'Yakıt' in metin and not baglam['Yakit']:
                deger = metin.split('Tipi')[-1].replace('x', '').strip()
                if deger: baglam['Yakit'] = deger
            elif 'Vites' in metin and not baglam['Vites']:
                deger = metin.split('Vites')[-1].replace('x', '').strip()
                if deger: baglam['Vites'] = deger

    zincir = ust_bar_zincirini_oku(soup)
    baglam['Zincir'] = zincir

    if len(zincir) >= 1: baglam['Marka'] = zincir[0]
    if len(zincir) >= 2: baglam['Seri'] = zincir[1]
    if len(zincir) >= 3: baglam['Model'] = zincir[2]
    if len(zincir) >= 4: baglam['Paket'] = " ".join(zincir[3:])

    return baglam


class VeriYakala(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        try:
            uzunluk = int(self.headers['Content-Length'])
            veri = self.rfile.read(uzunluk).decode('utf-8', errors='ignore')
            ayristirilmis = urllib.parse.parse_qs(veri)

            html_icerik = ayristirilmis.get('html', [''])[0]
            mevcut_url = ayristirilmis.get('url', [''])[0]
            islem_modu = ayristirilmis.get('mode', ['normal'])[0]
            bugun = datetime.now().strftime('%Y-%m-%d')

            soup = BeautifulSoup(html_icerik, 'html.parser')
            baglanti, imlec = db_baglan()

            # =================================================================
            # SENARYO 1: İLAN DETAY SAYFASI
            # =================================================================
            if "/ilan/" in mevcut_url and "/detay" in mevcut_url:
                eslesme = re.search(r'-(\d{8,12})/detay', mevcut_url) or re.search(r'/ilan/(\d{8,12})/detay', mevcut_url)
                if eslesme:
                    ilan_no = eslesme.group(1)

                    ekspertiz_alani = soup.find('div', class_='car-parts')
                    boyali, degisen, lokal = [], [], []
                    rapor = "Ekspertiz Tablosu Yok"
                    if ekspertiz_alani:
                        for div in ekspertiz_alani.find_all('div', class_=True):
                            durum, parca_kodu = None, None
                            for sinif in div.get('class'):
                                if sinif == 'changed-new': durum = 'degisen'
                                elif sinif == 'localpainted-new': durum = 'lokal'
                                elif sinif == 'painted-new': durum = 'boyali'
                                elif sinif == 'original-new': durum = 'orijinal'
                                elif sinif in PARCA_SOZLUGU: parca_kodu = sinif
                            if durum and durum != 'orijinal' and parca_kodu:
                                pt = PARCA_SOZLUGU.get(parca_kodu)
                                if durum == 'degisen': degisen.append(pt)
                                elif durum == 'boyali': boyali.append(pt)
                                elif durum == 'lokal': lokal.append(pt)
                        rapor = f"Değişen: {', '.join(degisen) if degisen else 'Yok'} | Boyalı: {', '.join(boyali) if boyali else 'Yok'} | Lokal: {', '.join(lokal) if lokal else 'Yok'}"

                    baslik = "Başlık Yok"
                    baslik_div = soup.find('div', class_='classifiedDetailTitle')
                    if baslik_div and baslik_div.find('h1'):
                        baslik = baslik_div.find('h1').text.strip()
                    elif soup.find('h1'):
                        baslik = soup.find('h1').text.strip()

                    fiyat = "Fiyat Yok"
                    fiyat_div = soup.find('div', class_='classifiedInfo')
                    if fiyat_div:
                        for Etiket in fiyat_div.find_all(['h3', 'span', 'div']):
                            metin = " ".join(Etiket.text.split()).strip()
                            if 'TL' in metin and len(metin) < 30 and any(c.isdigit() for c in metin):
                                fiyat_eslesme = re.search(r'([\d\.]+\s*TL)', metin)
                                fiyat = fiyat_eslesme.group(1) if fiyat_eslesme else metin
                                break

                    detaylar = {
                        'Kilometre': None, 'Yil': None, 'Ilan_Tarihi': None,
                        'Marka': None, 'Seri': None, 'Model': None, 'Paket': None,
                        'Yakit': None, 'Vites': None, 'Arac_Durumu': None,
                        'Kasa_Tipi': None, 'Motor_Gucu': None, 'Motor_Hacmi': None,
                        'Renk': None, 'Garanti': None, 'Agir_Hasar': None,
                        'Kimden': None, 'Magaza_Linki': magaza_url_ayikla(soup)
                    }

                    detay_zincir = ust_bar_zincirini_oku(soup)
                    if len(detay_zincir) >= 1: detaylar['Marka'] = detay_zincir[0]
                    if len(detay_zincir) >= 2: detaylar['Seri'] = detay_zincir[1]
                    if len(detay_zincir) >= 3: detaylar['Model'] = detay_zincir[2]
                    if len(detay_zincir) >= 4: detaylar['Paket'] = " ".join(detay_zincir[3:])

                    bilgi_satirlari = soup.select('div.classifiedInfoItem, dl.classifiedInfoList div, ul.classifiedInfoList li')
                    for satir in bilgi_satirlari:
                        baslik_el = satir.find('dt') or satir.find('strong')
                        deger_el = satir.find('dd') or satir.find('span')
                        if not baslik_el or not deger_el:
                            continue

                        etiket = " ".join(baslik_el.text.split()).strip()
                        deger = temiz_deger(deger_el.text)

                        if 'İlan Tarihi' in etiket: detaylar['Ilan_Tarihi'] = deger
                        elif etiket == 'Marka': detaylar['Marka'] = deger
                        elif etiket == 'Seri': detaylar['Seri'] = deger
                        elif etiket == 'Model' and not detaylar['Model']: detaylar['Model'] = deger
                        elif etiket in ['Paket', 'Donanım'] and not detaylar['Paket']: detaylar['Paket'] = deger
                        elif etiket == 'Yıl': detaylar['Yil'] = deger
                        elif 'Yakıt' in etiket: detaylar['Yakit'] = deger
                        elif etiket == 'Vites': detaylar['Vites'] = deger
                        elif 'Araç Durumu' in etiket: detaylar['Arac_Durumu'] = deger
                        elif etiket in ['KM', 'Kilometre']: detaylar['Kilometre'] = deger
                        elif 'Kasa Tipi' in etiket: detaylar['Kasa_Tipi'] = deger
                        elif 'Motor Gücü' in etiket: detaylar['Motor_Gucu'] = deger
                        elif 'Motor Hacmi' in etiket: detaylar['Motor_Hacmi'] = deger
                        elif etiket == 'Renk': detaylar['Renk'] = deger
                        elif 'Garanti' in etiket: detaylar['Garanti'] = deger
                        elif 'Ağır Hasar' in etiket: detaylar['Agir_Hasar'] = deger
                        elif etiket == 'Kimden': detaylar['Kimden'] = deger

                    imlec.execute(
                        "SELECT Fiyat, Ilk_Fiyat, Eski_Fiyat, Guncel_Fiyat, Fiyat_Degisimi, Fiyat_Tarihcesi FROM sahibinden_ilanlar WHERE Ilan_No=?",
                        (ilan_no,)
                    )
                    mevcut_kayit = imlec.fetchone()
                    k_fiyat, ilk_f, eski_f, guncel_f, degisim_f, tarihce_f, _ = fiyat_guncelleme_hesapla(mevcut_kayit, fiyat, bugun)

                    if mevcut_kayit:
                        imlec.execute("""
                            UPDATE sahibinden_ilanlar 
                            SET Ekspertiz_Durumu=?, Marka=?, Seri=?, Model=?, Paket=?, Yakit=?, Vites=?,
                                Fiyat=?, Ilk_Fiyat=?, Eski_Fiyat=?, Guncel_Fiyat=?, Fiyat_Degisimi=?, Fiyat_Tarihcesi=?,
                                Arac_Durumu=?, Kasa_Tipi=?, Motor_Gucu=?, Motor_Hacmi=?,
                                Renk=?, Garanti=?, Agir_Hasar=?,
                                Kimden=COALESCE(?, Kimden),
                                Magaza_Linki=COALESCE(?, Magaza_Linki),
                                Son_Gorulme_Tarihi=?,
                                Satildi=NULL
                            WHERE Ilan_No=?
                        """, (
                            rapor, detaylar['Marka'], detaylar['Seri'], detaylar['Model'], detaylar['Paket'],
                            detaylar['Yakit'], detaylar['Vites'],
                            k_fiyat, ilk_f, eski_f, guncel_f, degisim_f, tarihce_f,
                            detaylar['Arac_Durumu'], detaylar['Kasa_Tipi'], detaylar['Motor_Gucu'], detaylar['Motor_Hacmi'],
                            detaylar['Renk'], detaylar['Garanti'], detaylar['Agir_Hasar'],
                            detaylar['Kimden'], detaylar['Magaza_Linki'], bugun, ilan_no
                        ))
                        if detaylar['Kilometre']: imlec.execute("UPDATE sahibinden_ilanlar SET Kilometre=? WHERE Ilan_No=?", (detaylar['Kilometre'], ilan_no))
                        if detaylar['Yil']: imlec.execute("UPDATE sahibinden_ilanlar SET Yil=? WHERE Ilan_No=?", (detaylar['Yil'], ilan_no))
                        if detaylar['Ilan_Tarihi']: imlec.execute("UPDATE sahibinden_ilanlar SET Ilan_Tarihi=? WHERE Ilan_No=?", (detaylar['Ilan_Tarihi'], ilan_no))
                    else:
                        imlec.execute("""
                            INSERT INTO sahibinden_ilanlar (
                                Ilan_No, Marka, Seri, Model, Paket, Yil, Kilometre, Vites, Yakit,
                                Fiyat, Ilk_Fiyat, Eski_Fiyat, Guncel_Fiyat, Fiyat_Degisimi, Fiyat_Tarihcesi,
                                Baslik, Ilan_Tarihi, Kimden, Magaza_Linki, Satildi, Son_Gorulme_Tarihi,
                                Arac_Durumu, Kasa_Tipi, Motor_Gucu, Motor_Hacmi, Renk, Garanti, Agir_Hasar,
                                Ekspertiz_Durumu, Ilan_Linki
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            ilan_no, detaylar['Marka'], detaylar['Seri'], detaylar['Model'], detaylar['Paket'],
                            detaylar['Yil'] or "Yıl Yok", detaylar['Kilometre'] or "KM Yok",
                            detaylar['Vites'], detaylar['Yakit'],
                            k_fiyat, ilk_f, eski_f, guncel_f, degisim_f, tarihce_f,
                            baslik, detaylar['Ilan_Tarihi'] or "Tarih Yok",
                            detaylar['Kimden'], detaylar['Magaza_Linki'], None, bugun,
                            detaylar['Arac_Durumu'], detaylar['Kasa_Tipi'], detaylar['Motor_Gucu'], detaylar['Motor_Hacmi'],
                            detaylar['Renk'], detaylar['Garanti'], detaylar['Agir_Hasar'], rapor, mevcut_url
                        ))

                    arac_ozet = f"{detaylar['Marka'] or ''} | {detaylar['Seri'] or 'BOŞ'} | Güncel: {guncel_f} | Fark: {degisim_f or 'Yok'}"
                    print(f"✅ DETAY | {ilan_no} | {arac_ozet}")
                    winsound.Beep(1000, 200)

            # =================================================================
            # SENARYO 2: ARAMA LİSTESİ SAYFASI (SAHTE SATIR KALKANLI!)
            # =================================================================
            else:
                sayfa_baglami = sayfa_baglamini_coz(soup)
                ust_zincir = sayfa_baglami['Zincir']

                ilan_satirlari = soup.find_all('tr', {'data-id': True})
                if not ilan_satirlari:
                    ilan_satirlari = soup.find_all('tr', class_='searchResultsItem')

                eklenen, guncellenen, rozetli_sayisi, fiyat_degisen_sayisi, elenen_sahte_sayisi = 0, 0, 0, 0, 0
                ornek_marka, ornek_seri, ornek_model, ornek_paket = None, None, None, None

                for satir in ilan_satirlari:
                    try:
                        ilan_no = satir.get('data-id')
                        if not ilan_no:
                            continue

                        # Gizli (CSS ile saklanmış) satırsa doğrudan atla
                        satir_style = (satir.get('style') or '').lower().replace(' ', '')
                        satir_class = " ".join(satir.get('class', [])).lower()
                        if 'display:none' in satir_style or 'visibility:hidden' in satir_style or 'hidden' in satir_class:
                            elenen_sahte_sayisi += 1
                            continue

                        link_el = satir.select_one('td.searchResultsTitleValue a.classifiedTitle')
                        href = link_el.get('href', '') if link_el else ''
                        ilan_linki = f"https://www.sahibinden.com{href}" if href.startswith('/') else f"https://www.sahibinden.com/ilan/{ilan_no}/detay"

                        baslik_sutunu = satir.find('td', class_='searchResultsTitleValue')
                        baslik = link_el.text.strip() if link_el else (baslik_sutunu.text.strip() if baslik_sutunu else "Başlık Yok")

                        fiyat_sutunu = satir.find('td', class_='searchResultsPriceValue')
                        fiyat = fiyat_sutunu.text.strip() if fiyat_sutunu else "Fiyat Yok"

                        tarih_sutunu = satir.find('td', class_='searchResultsDateValue')
                        ilan_tarihi = " ".join(tarih_sutunu.stripped_strings) if tarih_sutunu else "Tarih Yok"

                        # SAHTE / TUZAK SATIR FİLTRESİ (Noktalı tarih '28.10.2026' veya '-sb2f-' tuzak linki varsa kaydetme, atla!)
                        if '-sb2f-' in href.lower() or re.match(r'^\d{1,2}\.\d{1,2}\.\d{4}$', ilan_tarihi.strip()):
                            elenen_sahte_sayisi += 1
                            continue

                        ozellikler = satir.find_all('td', class_='searchResultsAttributeValue')
                        yil, km = "Yıl Yok", "KM Yok"
                        if len(ozellikler) >= 2:
                            yil = ozellikler[0].text.strip()
                            km = ozellikler[1].text.strip()
                        elif len(ozellikler) == 1:
                            deger = ozellikler[0].text.strip()
                            if deger.isdigit() and len(deger) == 4 and 1980 <= int(deger) <= 2027:
                                yil = deger
                            else:
                                km = deger

                        tag_sutunlari = satir.find_all('td', class_='searchResultsTagAttributeValue')
                        tablo_hucreleri = [temiz_deger(td.text) for td in tag_sutunlari if temiz_deger(td.text)]
                        tam_zincir = list(ust_zincir) + [h for h in tablo_hucreleri if h not in ust_zincir]

                        marka = tam_zincir[0] if len(tam_zincir) >= 1 else None
                        seri  = tam_zincir[1] if len(tam_zincir) >= 2 else None
                        model = tam_zincir[2] if len(tam_zincir) >= 3 else None
                        paket = " ".join(tam_zincir[3:]) if len(tam_zincir) >= 4 else None

                        if marka and not ornek_marka: ornek_marka = marka
                        if seri and not ornek_seri: ornek_seri = seri
                        if model and not ornek_model: ornek_model = model
                        if paket and not ornek_paket: ornek_paket = paket

                        vites_basliktan, yakit_basliktan = metinden_vites_yakit_bul(f"{baslik} {model or ''} {paket or ''}")
                        vites = sayfa_baglami['Vites'] or vites_basliktan
                        yakit = sayfa_baglami['Yakit'] or yakit_basliktan

                        kimden_rozet, magaza_linki = satirdan_rozet_ve_magaza_coz(satir)
                        if kimden_rozet:
                            rozetli_sayisi += 1

                        imlec.execute(
                            "SELECT Fiyat, Ilk_Fiyat, Eski_Fiyat, Guncel_Fiyat, Fiyat_Degisimi, Fiyat_Tarihcesi FROM sahibinden_ilanlar WHERE Ilan_No=?",
                            (ilan_no,)
                        )
                        mevcut_kayit = imlec.fetchone()
                        k_fiyat, ilk_f, eski_f, guncel_f, degisim_f, tarihce_f, degisti_mi = fiyat_guncelleme_hesapla(mevcut_kayit, fiyat, bugun)
                        if degisti_mi:
                            fiyat_degisen_sayisi += 1

                        if mevcut_kayit is None:
                            imlec.execute('''INSERT INTO sahibinden_ilanlar 
                                             (Ilan_No, Marka, Seri, Model, Paket, Yil, Kilometre, Vites, Yakit,
                                              Fiyat, Ilk_Fiyat, Eski_Fiyat, Guncel_Fiyat, Fiyat_Degisimi, Fiyat_Tarihcesi,
                                              Baslik, Ilan_Tarihi, Kimden, Magaza_Linki, Satildi, Son_Gorulme_Tarihi,
                                              Ekspertiz_Durumu, Ilan_Linki)
                                             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                                          (ilan_no, marka, seri, model, paket, yil, km, vites, yakit,
                                           k_fiyat, ilk_f, eski_f, guncel_f, degisim_f, tarihce_f,
                                           baslik, ilan_tarihi, kimden_rozet, magaza_linki, None, bugun,
                                           'Henuz_Cekilmedi', ilan_linki))
                            eklenen += 1
                        else:
                            imlec.execute('''UPDATE sahibinden_ilanlar 
                                             SET Fiyat=?, Ilk_Fiyat=?, Eski_Fiyat=?, Guncel_Fiyat=?,
                                                 Fiyat_Degisimi=?, Fiyat_Tarihcesi=?,
                                                 Yil=?, Kilometre=?, Ilan_Tarihi=?, Baslik=?,
                                                 Marka=?, Seri=?, Model=?, Paket=?, Vites=?, Yakit=?,
                                                 Kimden=COALESCE(?, Kimden),
                                                 Magaza_Linki=COALESCE(?, Magaza_Linki),
                                                 Son_Gorulme_Tarihi=?,
                                                 Satildi=NULL
                                             WHERE Ilan_No=?''',
                                          (k_fiyat, ilk_f, eski_f, guncel_f,
                                           degisim_f, tarihce_f,
                                           yil, km, ilan_tarihi, baslik,
                                           marka, seri, model, paket, vites, yakit,
                                           kimden_rozet, magaza_linki, bugun, ilan_no))
                            guncellenen += 1
                    except Exception:
                        continue

                baglam_ozet = (
                    f"{ornek_marka or 'BOŞ'} | {ornek_seri or 'BOŞ'} | "
                    f"{ornek_model or 'BOŞ'} | {ornek_paket or 'BOŞ'}"
                )
                print(
                    f"📄 LİSTE [{baglam_ozet}] -> {eklenen} yeni, {guncellenen} güncellendi | "
                    f"📉📈 {fiyat_degisen_sayisi} Fiyat Değişimi | 🏷️ {rozetli_sayisi} Rozet | 🛡️ {elenen_sahte_sayisi} Sahte Engellendi"
                )

                if islem_modu == 'mark_sold':
                    hedef_marka = sayfa_baglami['Marka'] or ornek_marka
                    if hedef_marka:
                        kosullar = ["Marka = ?"]
                        parametreler = [hedef_marka]

                        for alan_adi in ['Seri', 'Model', 'Paket', 'Vites', 'Yakit']:
                            deger_filtre = sayfa_baglami.get(alan_adi)
                            if deger_filtre:
                                kosullar.append(f"{alan_adi} = ?")
                                parametreler.append(deger_filtre)

                        kosullar.append("(Son_Gorulme_Tarihi IS NULL OR Son_Gorulme_Tarihi < ?)")
                        parametreler.append(bugun)
                        kosullar.append("(Satildi IS NULL OR Satildi != 'Satıldı')")

                        sql_satildi = f"UPDATE sahibinden_ilanlar SET Satildi = 'Satıldı' WHERE {' AND '.join(kosullar)}"
                        imlec.execute(sql_satildi, parametreler)
                        satilan_adet = imlec.rowcount
                        print(f"🏁 SATILDI KONTROLÜ [{baglam_ozet}] -> Listeden kalkan {satilan_adet} eski ilana 'Satıldı' yazıldı!")
                        winsound.Beep(1800, 120)
                        time.sleep(0.08)
                        winsound.Beep(1800, 120)
                        time.sleep(0.08)
                        winsound.Beep(2100, 250)
                    else:
                        print("⚠️ Satıldı kontrolü için en az bir Marka seçili sayfada olun.")
                        winsound.Beep(400, 500)
                else:
                    winsound.Beep(1500, 150)
                    time.sleep(0.1)
                    winsound.Beep(1500, 150)

            baglanti.commit()
            baglanti.close()

        except Exception:
            print("\n❌ BİR HATA OLUŞTU! İŞLEM YAPILAMADI:")
            print(traceback.format_exc())
            winsound.Beep(300, 800)

        finally:
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            self.wfile.write(b"<html><body onload='window.close();'></body></html>")


if __name__ == '__main__':
    print("⏳ Veritabanı hazırlanıyor, sahte kayıtlar temizleniyor ve 150K+ fiyatlar korunuyor...")
    veritabani_hazirla()
    print("\n" + "="*85)
    print(f"🚀 SUNUCU BAŞLADI (V23 - SAHTE SATIR KALKANLI TAM SÜRÜM) -> {DB_ADI}")
    print("="*85 + "\n")
    server = HTTPServer(('localhost', 8000), VeriYakala)
    server.serve_forever()