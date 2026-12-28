"""Eksik karar taramasında (Aralık 2026) bulunan toplayıcı hataları için testler (ağsız)."""
import gzip
import io
import json
import zipfile

from demokrasitakibi.adapters.adalar import AdalarAdaptor
from demokrasitakibi.adapters.base import Adaptor
from demokrasitakibi.adapters.kartal import belge_mi
from demokrasitakibi.adapters.ozet_pdf import KucukcekmeceAdaptor, SisliAdaptor, UmraniyeAdaptor
from demokrasitakibi.depo import Depo
from demokrasitakibi.metin import pdf_metni, tarih_bul
from demokrasitakibi.models import Karar
from demokrasitakibi.topla import topla


def test_eski_belge_bicimleri_okunur():
    rtf = rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 KARARIN \'d6Z\'dc : Yaz\'fd \'ddsleri\par Karar No : 2010/5}"
    assert "KARARIN ÖZÜ : Yazı İsleri" in pdf_metni(rtf)
    htm = ('<html xmlns:o="urn:schemas-microsoft-com:office:office"><head><meta charset="x">'
           '<xml><o:DocumentProperties>nalan</o:DocumentProperties></xml></head><body><p>' + "x" * 10
           + '</p><p>Karar No : 2010/120</p></body></html>')
    htm = htm.replace('charset="x"', 'http-equiv=Content-Type content="text/html; charset=windows-1254"')
    metin = pdf_metni(htm.encode("cp1254") + "<!-- KARTAL BELEDİYE BAŞKANLIĞI -->".encode("cp1254"))
    assert "Karar No : 2010/120" in metin and "nalan" not in metin
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:p><w:r><w:t>KARARIN ÖZÜ</w:t></w:r></w:p></w:document>")
    assert "KARARIN ÖZÜ" in pdf_metni(b.getvalue())


def test_kartal_waf_sinamasi_belge_sayilmaz():
    assert belge_mi(b"%PDF-1.4 ...", "application/pdf")
    assert belge_mi(b"{\\rtf1\\ansi ...", "application/msword")
    word = b"<html><head></head><body>" + b"Karar No : 2010/120 " * 200 + b"</body></html>"
    assert belge_mi(word, "text/html")
    assert not belge_mi(b"<head>\r\n<APM_DO_NOT_TOUCH>\r\n<script>" + b"x" * 5000 + b"<body>", "text/html")
    assert not belge_mi(b"<html><body>Request Rejected" + b" " * 3000 + b"</body></html>", "text/html")


def test_adalar_yilsiz_karar_basliklari():
    sayfa = ("<p>2010 Yılı Meclis Kararı</p><p>Karar No : 1 Karar Tarihi : 04.01.2010 Kararın Konusu : Denetim"
             " komisyonu.</p><p>Karar No : 2 Karar Tarihi : 04.01.2010 Kararın Konusu : Tatil ayı.</p>"
             "<p>Karar No: 3 Karar Tarihi: Kararın Konusu: 2011 yılı Kasım ayı toplantılarının 07.11.2011 tarihli"
             " 1. birleşiminde ... 2010/2 sayılı karar</p><p>Karar No = 2010/4 Karar Tarihi = 05.02.2010 ...</p>")
    a = AdalarAdaptor("istanbul-adalar", getir_metin=lambda u: sayfa)
    k = Karar(belediye="istanbul-adalar", kaynak_id="https://adalar/2010-yili/", kaynak_url="https://adalar/2010-yili/",
              ham={"yil": 2010})
    p = a.bol(k, "")
    assert [x.kaynak_id for x in p] == ["2010/1", "2010/2", "2010/3", "2010/4"]
    assert [x.tarih for x in p] == ["2010-01-04", "2010-01-04", None, "2010-02-05"]
    k2 = Karar(belediye="istanbul-adalar", kaynak_id="2011/109",
               metin="Karar No: 109 Karar Tarihi: Kararın Konusu: toplantılarının 07.11.2011 tarihli 1. birleşiminde")
    AdalarAdaptor.tarih_duzelt(k2)
    assert k2.tarih == "2011-11-07"
    assert tarih_bul("Karar Tarih:08.01.2018 TEKLİF") == "2018-01-08"


def test_umraniye_sayfa_basligindan_bolme():
    a = UmraniyeAdaptor("istanbul-umraniye")
    k = Karar(belediye="istanbul-umraniye", kaynak_id="https://u/2026/04/20120809-088-089.pdf", baslik="b",
              ham={"yil": 2012})
    metin = ("Sayfa: 1/2 09/08/2012 2012/88 KONU : Çakmak 212 ada\nKARAR : kabul\n"
             "Sayfa: 2/2 09/08/2012 2012/88 devamı\nSayfa: 1/1 :09/08/2012 :2012/89 KONU : park")
    p = a.bol(k, metin)
    assert [(x.karar_no, x.tarih) for x in p] == [(88, "2012-08-09"), (89, "2012-08-09")]
    assert "devamı" in p[0].metin


def test_kucukcekmece_pdfsiz_ay_sayfasi(monkeypatch):
    T = KucukcekmeceAdaptor.TABAN
    sayfalar = {
        f"{T}/icerikler/meclis-kararlari": '<a href="/icerikler/2017-47">2017</a>',
        f"{T}/icerikler/2017-47": '<a href="/icerikler/2017-47/2017-aralik-meclis-kararlari/15445">2017 ARALIK</a>',
        f"{T}/icerikler/2017-47/2017-aralik-meclis-kararlari/15445":
            "<p>ARALIK AYI MECLİS TOPLANTISINDA ALINAN KARARLARA AİT ÖZETTİR.</p><p>04.12.2017 103 Halkalı 560 ada"
            " 7 parsel tahsis, oy birliğiyle kabul edildi.</p><p>08.12.2017 104 Tarife raporu kabul edildi.</p>",
    }
    a = KucukcekmeceAdaptor("istanbul-kucukcekmece", getir_metin=lambda u: sayfalar[u])
    [k] = list(a.kararlari_listele())
    assert not k.belgeler and "ALINAN KARARLAR" in k.metin
    p = a.bol(k, k.metin)
    assert [(x.tarih, x.karar_no) for x in p] == [("2017-12-04", 103), ("2017-12-08", 104)]


def test_sisli_encumen_kategorisi_de_okunur():
    istenen = []

    def getir(u):
        istenen.append(u)
        if "page=1&" in u and "categoryId=5" in u:
            return '<a href="/Content/council-resolution/file-1.pdf">2026 Yılı Ekim Ayı Meclis Sıfatlı Encümen</a>'
        if "page=1&" in u:
            return '<a href="/Content/council-resolution/file-2.pdf">2025 Yılı Mart Ayı Karar Özetleri</a>'
        return ""
    adresler = [u for u, _ in SisliAdaptor("istanbul-sisli", getir_metin=getir).pdfler()]
    assert adresler == ["https://www.sisli.bel.tr/Content/council-resolution/file-1.pdf",
                        "https://www.sisli.bel.tr/Content/council-resolution/file-2.pdf"]


def test_sisli_olaganustu_toplanti_satirlari_ayrilir():
    metin = ("09.12.2026 117 Kreş ücretlerinde kademeli tarife hk.\n14.12.2026 Olağanüstü Meclis\nSıfatlı Encümen 118 "
             "Turizm Müdürlüğü kurulması hk.\n14.12.2026 Olağanüstü Meclis Sıfatlı Encümen 119 Kadın Müdürlüğü hk.")
    k = Karar(belediye="istanbul-sisli", kaynak_id="u", kaynak_url="u")
    parcalar = SisliAdaptor("istanbul-sisli").bol(k, metin)
    assert [(p.karar_no, p.tarih) for p in parcalar] == [(117, "2026-12-09"), (118, "2026-12-14"), (119, "2026-12-14")]
    assert parcalar[1].metin == "Turizm Müdürlüğü kurulması hk."


def test_bozuk_karar_kaynagin_kalanini_durdurmaz(tmp_path):
    class A(Adaptor):
        def kararlari_listele(self):
            for i in (1, 2, 3):
                yield Karar(belediye=self.belediye, kaynak_id=str(i), metin=f"karar {i}")

        def bol(self, karar, metin):
            if karar.kaynak_id == "2":
                raise RuntimeError("HTTP Error 404")
            return super().bol(karar, metin)

    depo = Depo(tmp_path / "k.sqlite")
    s = topla("istanbul-atasehir", depo, onbellek=tmp_path / "c", adaptor=A("istanbul-atasehir"))
    assert s["yeni"] == 2 and s["hata"] == 1


def test_tohumlar_okunur():
    for ad in ("adalar", "umraniye", "kartal", "kadikoy", "beylikduzu", "maltepe"):
        with gzip.open(f"tohum/istanbul-{ad}.json.gz", "rt", encoding="utf-8") as f:
            d = json.load(f)
        assert d and all("kaynak_id" in r for r in d)


def test_cityplus_formunda_ham_sekme():
    from demokrasitakibi.adapters.cityplus import form_coz
    govde = '{"meta": ["KARAR-KARAR_TARIH","KARAR-KARAR_NO","KARAR-KARAR_METIN"],"item": [["08.10.2026","80","a\tb"]]}'
    assert form_coz(govde)["KARAR_METIN"] == "a\tb"


def test_denetim_eksikleri_yil_yil_sayar(tmp_path):
    from demokrasitakibi.denetle import kaynak_karsilastir, numara_bosluklari

    class A(Adaptor):
        def kararlari_listele(self):
            for i, t in ((1, "2020-01-02"), (2, "2021-03-04"), (3, "2021-05-06")):
                yield Karar(belediye=self.belediye, kaynak_id=str(i), tarih=t, karar_no=i * 20, metin="m")

    depo = Depo(tmp_path / "k.sqlite")
    depo.kaydet(Karar(belediye="istanbul-kartal", kaynak_id="1", tarih="2020-01-02", karar_no=20, metin="m"))
    s = kaynak_karsilastir("istanbul-kartal", depo, adaptor=A("istanbul-kartal"))
    assert (s["listede"], s["eksik"], dict(s["yillar"]), s["tamam"]) == (3, 2, {"2021": 2}, True)
    assert numara_bosluklari(depo, "istanbul-kartal") == {"2020": (1, 20)}
