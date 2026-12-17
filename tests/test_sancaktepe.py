"""Sancaktepe (Duyurular'daki karar özeti PDF'leri) ve gündem ↔ karar eşleştirmesi."""
from pathlib import Path

import pymupdf
import pytest

from demokrasitakibi.adapters.sancaktepe import (SancaktepeAdaptor, belge_adresleri, duyuru_metni,
                                                  pdf_satirlari, rapor_bul, raporlari_ayir)
from demokrasitakibi.gundem import GundemMaddesi, benzerlik, eslestir, maddeleri_ayir
from demokrasitakibi.models import Karar

FONT = next((p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                         "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
                         "C:/Windows/Fonts/times.ttf"] if Path(p).exists()), None)

OZET = [  # (sol sütun, sağ sütun) satırları, PDF'teki gibi
    ("", "10.12.2026 TARİHİNDE YAPILAN 4.SEÇİM DÖNEMİ 3.SEÇİM YILI ARALIK AYI MECLİS TOPLANTISI"),
    ("", "2.BİRLEŞİM KARAR ÖZETİ"),
    ("Karar No", "150"),
    ("1- Karar Tarihi", "10.12.2026"),
    ("Karar Özeti", "Kadro Derece Değişikliği Hakkındaki Hukuk ve Tarifeler Komisyonunun 2026/29 Nolu Raporu"),
    ("", "Komisyondan geldiği şekliyle oybirliği ile kabul edildi."),
    ("Karar No", "163"),
    ("2- Karar Tarihi", "10.12.2026"),
    ("Karar Özeti", "Taşınmaz Satışı (Samandıra 8370 Ada 6 Parsel) Hakkındaki Hukuk ve Tarifeler Komisyonu - Plan ve"),
    ("", "Bütçe Komisyonunun 2026/75 Nolu Ortak Raporu Komisyondan geldiği şekliyle oyçokluğu ile kabul edildi."),
    ("Karar No", "165"),
    ("3- Karar Tarihi", "10.12.2026"),
    ("Karar Özeti", "Sancaktepe İlçesi Sarıgazi Mahallesi Namık Kemal Caddesi Yol Düzenlemesi Hakkındaki İmar"),
    ("", "Komisyonunun 2026/29 Nolu Raporu Komisyondan geldiği şekliyle oybirliği ile kabul edildi."),
]
RAPORLAR = [
    ["HUKUK VE TARİFELER KOMİSYONU RAPORU", "RAPOR NO : 2026/29", "TARİHİ : 08.12.2026",
     "TEKLİFİN ÖZÜ : İnsan Kaynakları ve Eğitim Müdürlüğünün kadro derece değişikliği teklifi."],
    ["HUKUK VE TARİFELER KOMİSYONU İLE PLAN VE BÜTÇE KOMİSYONU ORTAK RAPORU", "RAPOR NO : 2026/75",
     "TARİHİ : 08.12.2026", "TEKLİFİN ÖZÜ : Samandıra Mahallesi 8370 ada 6 parselin satışı."],
    ["İMAR KOMİSYONU RAPORU", "RAPOR NO : 2026/29", "TARİHİ : 09.12.2026",
     "KOMİSYON İNCELEMESİ VE KARARI : Namık Kemal Caddesi ile Martı Sokak kesişimi park alanına alındı."],
]


def _pdf(tmp_path) -> bytes:
    """Sancaktepe PDF'i gibi: iki sütunlu künye, Type0 (Identity-H) yazı tipi, ToUnicode yok."""
    doc = pymupdf.open()
    sayfa = doc.new_page()
    sayfa.insert_font(fontname="F0", fontfile=FONT)
    y = 60
    for sol, sag in OZET:
        if sol:
            sayfa.insert_text((40, y), sol, fontname="F0", fontsize=9)
        sayfa.insert_text((130, y), sag, fontname="F0", fontsize=9)
        y += 14
    for rapor in RAPORLAR:
        sayfa = doc.new_page()
        sayfa.insert_font(fontname="F0", fontfile=FONT)
        for i, satir in enumerate(rapor):
            sayfa.insert_text((60, 80 + i * 16), satir, fontname="F0", fontsize=10)
    ham = tmp_path / "ham.pdf"
    doc.save(ham)
    doc = pymupdf.open(ham)
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, "ToUnicode")[0] != "null":
            doc.xref_set_key(x, "ToUnicode", "null")
    return doc.tobytes()


@pytest.mark.skipif(FONT is None, reason="TrueType yazı tipi yok")
def test_tounicode_suz_pdf_cozulur_ve_kararlara_bolunur(tmp_path):
    veri = _pdf(tmp_path)
    with pymupdf.open(stream=veri, filetype="pdf") as d:
        assert "Karar" not in d[0].get_text()  # düz okuma glif numarası verir (".DUDU")
    metin = pdf_satirlari(veri, ocr=False)
    assert "Karar No 150" in metin and "Değişikliği" in metin and "Sarıgazi" in metin
    a = SancaktepeAdaptor("istanbul-sancaktepe", getir=lambda u: None, getir_metin=lambda u: "")
    a._gundem = []
    k = Karar(belediye="istanbul-sancaktepe", kaynak_id="https://x/duyuru/", ham={})
    p = a.bol(k, metin)
    assert [(x.karar_no, x.tarih) for x in p] == [(150, "2026-12-10"), (163, "2026-12-10"), (165, "2026-12-10")]
    assert p[0].baslik == "Kadro Derece Değişikliği Hakkında"
    assert p[0].metin.startswith("Kadro Derece Değişikliği Hakkındaki Hukuk")
    assert "Karar Tarihi" not in p[0].metin and "2-" not in p[0].metin.split("RAPOR")[0]
    # Her karara kendi raporu: aynı numaralı (2026/29) iki komisyon raporu ayrılır
    assert p[0].ham["rapor"] == "2026/29" and "kadro derece değişikliği teklifi" in p[0].metin
    assert "Namık Kemal" not in p[0].metin
    assert p[1].ham["rapor"] == "2026/75" and "8370 ada 6 parselin" in p[1].metin
    assert p[2].ham["rapor"] == "2026/29" and "Martı Sokak" in p[2].metin
    assert p[1].kaynak_id == "https://x/duyuru/#163"


def test_rapor_eslestirme_ortak_ve_komisyon_adina_gore():
    metin = "\n".join("\n".join(r) for r in RAPORLAR)
    raporlar = raporlari_ayir(metin)
    assert [(r["no"], r["ortak"], r["komisyonlar"][:1]) for r in raporlar] == [
        (29, False, ["hukuk"]), (75, True, ["hukuk"]), (29, False, ["imar"])]
    imar = "Uygulama İmar Planı Değişikliği Hakkındaki İmar Komisyonunun 2026/29 Nolu Raporu kabul edildi."
    assert rapor_bul(imar, raporlar)["komisyonlar"] == ["imar"]
    assert rapor_bul("Bir şey Hakkında Plan ve Bütçe Komisyonunun 2026/99 Nolu Raporu", raporlar) is None


SEARCH = """<a href="/sancaktepe/duyurular/meclis-karar-ozeti-ve-raporu-2026-12-17-32-36-11/">MECLİS KARAR ÖZETİ VE RAPORU</a>
<a href="/sancaktepe/duyurular/meclis-karar-ozeti-ve-raporu-2026-12-17-32-36-11/">İncele</a>
<a href="/sancaktepe/duyurular/aralik-ayi-meclis-gundemi-2026-12-03-34-16-20/">ARALIK AYI MECLİS GÜNDEMİ</a>
<a href="/sancaktepe/duyurular/ekim-ayi-meclis-toplantisi-1birlesim-karar-ozeti/">EKİM AYI MECLİS TOPLANTISI 1.BİRLEŞİM KARAR ÖZETİ</a>"""
DUYURU_PDF = """<h2>MECLİS KARAR ÖZETİ VE RAPORU</h2><div class="file-block">
<iframe src="/documents/693/Meclis_Karar_%C3%96zeti_ve_Raporu.pdf" width="100%"></iframe></div>"""
DUYURU_ESKI = """<nav><a href="/">ANASAYFA</a></nav><h2>EKİM AYI MECLİS TOPLANTISI</h2><a>Önceki</a><a>Sonraki</a>
<p>07.10.2024 Tarihinde Yapılan 1.Seçim Dönemi 4.Seçim Yılı Ekim Ayı Meclis Toplantısı 1.Birleşim Karar Özeti;</p>
<p>Karar No : 119</p><p>Karar Tarihi : 07.10.2024</p>
<p>Karar Özeti : Muhtar Kazım ÖZMEN Spor Parkı hakkındaki önerge, önergenin geldiği şekliyle teklif karar
olarak kabulüne oybirliği ile karar verildi.</p><a>Paylaş</a><h3>DUYURULAR</h3><p>RİNG SEFERİ DUYURUSU</p>"""


def test_duyurular_aramadan_ve_belgeler_iframeden():
    a = SancaktepeAdaptor("istanbul-sancaktepe", getir=lambda u: None,
                          getir_metin=lambda u: SEARCH if "search" in u else DUYURU_PDF)
    kayitlar = list(a.kararlari_listele())
    assert [k.kaynak_id.rsplit("/", 2)[-2] for k in kayitlar] == [
        "meclis-karar-ozeti-ve-raporu-2026-12-17-32-36-11", "ekim-ayi-meclis-toplantisi-1birlesim-karar-ozeti"]
    assert kayitlar[0].baslik == "MECLİS KARAR ÖZETİ VE RAPORU"
    assert kayitlar[0].ham["yayin_tarihi"] == "2026-12-17"
    a.hazirla(kayitlar[0])
    assert [b.url for b in kayitlar[0].belgeler] == [
        "https://www.sancaktepe.bel.tr/documents/693/Meclis_Karar_%C3%96zeti_ve_Raporu.pdf"]
    assert belge_adresleri(DUYURU_ESKI, a.TABAN) == []


def test_pdfsiz_eski_duyuru_sayfadan_okunur():
    a = SancaktepeAdaptor("istanbul-sancaktepe", getir=lambda u: None, getir_metin=lambda u: DUYURU_ESKI)
    a._gundem = []
    k = Karar(belediye="istanbul-sancaktepe", kaynak_id="https://x/ekim/", kaynak_url="https://x/ekim/", ham={})
    a.hazirla(k)
    assert "RİNG SEFERİ" not in k.metin
    p = a.bol(k, k.metin)
    assert [(x.karar_no, x.tarih) for x in p] == [(119, "2024-10-07")]
    assert p[0].metin.startswith("Muhtar Kazım ÖZMEN Spor Parkı hakkındaki önerge")


GUNDEM = """T.C.
SANCAKTEPE BELEDİYE BAŞKANLIĞI
MECLİS GÜNDEMİ
Toplantının Tarihi : 07/12/2026 PAZARTESİ
GÜNDEM :
Tutanak Özeti : 05.11.2026 Tarihinde Yapılan Kasım Ayı Meclis Toplantısı Tutanak Özeti.
TEKLİFLER
1. Kadro Derece Değişikliği Hakkındaki İnsan Kaynakları ve Eğitim Müdürlüğünün
20.11.2026 Tarih ve 2026-119731 Sayılı Teklifi.
2. Görev ve Çalışma Yönetmeliği Değişikliği Hakkındaki Yapı Kontrol Müdürlüğünün 03.11.2026
Tarih ve 2026-112398 Sayılı Teklifi.
3. Taşınmaz Satışı (Samandıra 8370 Ada 6 Parsel) Hakkındaki Emlak ve İstimlak
Müdürlüğünün 02.12.2026 Tarih ve 2026-124491 Sayılı Teklifi.
\f4. Taşınmaz Satışı (Samandıra 8370 Ada 9 Parsel) Hakkındaki Emlak ve İstimlak
Müdürlüğünün 02.12.2026 Tarih ve 2026-124492 Sayılı Teklifi."""


def test_gundem_maddeleri_ve_eslestirme():
    maddeler = maddeleri_ayir(GUNDEM, kaynak_url="g")
    assert [(m.sira, m.tarih, m.bolum) for m in maddeler] == [
        (1, "2026-12-07", "TEKLİFLER"), (2, "2026-12-07", "TEKLİFLER"),
        (3, "2026-12-07", "TEKLİFLER"), (4, "2026-12-07", "TEKLİFLER")]
    assert maddeler[0].metin.endswith("2026-119731 Sayılı Teklifi.")
    kararlar = [
        Karar("b", "k150", tarih="2026-12-10", konu="Kadro Derece Değişikliği Hakkında"),
        Karar("b", "k152", tarih="2026-12-10", konu="Görev ve Çalışma Yönetmeliği Değişikliği Hakkında"),
        Karar("b", "k163", tarih="2026-12-10", konu="Taşınmaz Satışı (Samandıra 8370 Ada 6 Parsel) Hakkında"),
        Karar("b", "eski", tarih="2026-06-10", konu="Kadro Derece Değişikliği Hakkında"),  # gündemden önce
        Karar("b", "yok", tarih="2026-12-10", konu="Emekli Kafe Ücret Tarifesi Hakkında"),
    ]
    es = {k.kaynak_id: m.sira for k, m, _ in eslestir(kararlar, maddeler)}
    assert es == {"k150": 1, "k152": 2, "k163": 3}  # ada/parsel numarası 9 parseli eler
    assert benzerlik("Kadro Derece Değişikliği", maddeler[1].metin) < 0.75


def test_gundem_karara_eklenir():
    from demokrasitakibi.gundem import ekle
    k = Karar("b", "k", metin="Özet.")
    m = GundemMaddesi(tarih="2026-12-07", sira=3, metin="Taşınmaz Satışı … Teklifi.", bolum="TEKLİFLER")
    ekle(k, m, 0.9)
    ekle(k, m, 0.9)  # iki kez eklenmez
    assert k.metin == "Özet.\n\nGündem maddesi (2026-12-07, TEKLİFLER 3): Taşınmaz Satışı … Teklifi."
    assert k.ham["gundem"]["sira"] == 3 and k.ham["gundem"]["skor"] == 0.9


def test_html_gundem_numarasiz_liste():
    s = ("<a>Sonraki</a><p>Toplantının Tarihi : 02/09/2024 PAZARTESİ</p><p>TEKLİFLER</p><ol>"
         "<li>Memur Kadro Değişikliği Hakkındaki İnsan Kaynakları ve Eğitim Müdürlüğünün 21.08.2024 Tarih ve 154520 Sayılı Teklifi.</li>"
         "<li>Yönetmelik Değişikliği Hakkındaki Halkla İlişkiler Müdürlüğünün 27.08.2024 Tarih ve 1 Sayılı Teklifi.</li>"
         "</ol><a>Paylaş</a>")
    maddeler = maddeleri_ayir(duyuru_metni(s))
    assert [(m.sira, m.tarih) for m in maddeler] == [(1, "2024-09-02"), (2, "2024-09-02")]
    assert maddeler[1].metin.startswith("Yönetmelik Değişikliği")
