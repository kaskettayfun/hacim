import sqlite3

DB_ADI = 'yeni_filo_veritabani.db'

# Yeni genel taramaya başladığın tarihi buraya yaz (Örn: '2026-12-20')
# Bu tarihten itibaren yaptığın taramalarda HİÇ GÖRÜLMEYEN eski ilanlara 'Satıldı' yazar, görülenler BOŞ kalır!
TARAMA_BASLANGIC_TARIHI = '2026-12-20'

baglanti = sqlite3.connect(DB_ADI)
imlec = baglanti.cursor()

imlec.execute("""
    UPDATE sahibinden_ilanlar
    SET Satildi = 'Satıldı'
    WHERE (Son_Gorulme_Tarihi IS NULL OR Son_Gorulme_Tarihi < ?)
      AND (Satildi IS NULL OR Satildi != 'Satıldı')
""", (TARAMA_BASLANGIC_TARIHI,))

print(f"✅ İşlem tamam! {TARAMA_BASLANGIC_TARIHI} tarihinden beri listede bulunamayan {imlec.rowcount} ilana 'Satıldı' yazıldı.")
baglanti.commit()
baglanti.close()