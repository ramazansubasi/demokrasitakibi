"""Sarıyer, Kartal, Çekmeköy, Üsküdar, Güngören ve Avcılar adaptörleri (ağsız)."""
import base64

from demokrasitakibi.adapters import (AvcilarAdaptor, CekmekoyAdaptor, GungorenAdaptor, KartalAdaptor,
                                       SariyerAdaptor, UskudarAdaptor)
from demokrasitakibi.adapters.cekmekoy import sonuc_satirlari
from demokrasitakibi.depo import Depo
from demokrasitakibi.metin import rtf_metin
from demokrasitakibi.models import Karar
from demokrasitakibi.topla import topla


def test_rtf_metin_turkce_ve_bicim_gruplari():
    rtf = (r"{\rtf1\ansi\deff0{\fonttbl{\f0 Times;}}{\colortbl ;\red0\green0\blue255 ;}"
           r"{\*\generator Riched;}{\header {\b SAYFA}}\pard\b KARAR NO. : 102\b0\par "
           r"\'dcsk\'fcdar\'fd \u350?eker\par Tab\tab son\par}")
    assert rtf_metin(rtf) == "KARAR NO. : 102\nÜsküdarı Şeker\nTab son"


def test_sariyer_sayfalar_ve_belge():
    class Sahte:
        def __init__(self, adres):
            self.kapandi = False

        def sayfalar(self):
            yield [{"parliamentDecisionId": 768, "decisionNo": "107", "decisionDate": "2026-11-06T00:00:00",
                    "title": "Hibe Tuz Yardımının Kabulü hk", "filePath": "Uploads/ParliamentDecision/768/a.PDF"}]
            yield [{"parliamentDecisionId": 5, "decisionNo": "2000/3", "decisionDate": None, "title": "Eski",
                    "filePath": None, "summary": "Kısa özet"}]

        def kapat(self):
            Sahte.kapandi = True

    a = SariyerAdaptor("istanbul-sariyer")
    a.tarayici_sinifi = Sahte
    k = list(a.kararlari_listele())
    assert [(x.kaynak_id, x.karar_no, x.tarih) for x in k] == [("768", 107, "2026-11-06"), ("5", None, None)]
    assert k[0].belgeler[0].url == "https://sariyer.bel.tr/Uploads/ParliamentDecision/768/a.PDF"
    assert k[1].belgeler == [] and k[1].metin == "Kısa özet"
    assert Sahte.kapandi


def test_kartal_tablo_ve_tarayici_ile_belge(tmp_path, monkeypatch):
    url = "https://yonsis.kartal.bel.tr/Dokumanlar/KurumsalSite/Upload/Document/MeclisKarar/2026-111.pdf"

    class Sahte:
        def __init__(self, adres):
            pass

        def satirlar(self):
            return [{"tarih": "05.11.2026", "no": "2026/111", "baslik": "Yunus Mahallesi plan  değişikliği",
                     "dosya": url},
                    {"tarih": "", "no": "", "baslik": "boş satır", "dosya": ""}]

        def indir(self, u):
            assert u == url
            return b"%PDF-sahte"

        def kapat(self):
            pass

    monkeypatch.setattr(KartalAdaptor, "tarayici_sinifi", Sahte)
    monkeypatch.setattr("demokrasitakibi.topla.pdf_metni", lambda veri: "Yunus Mahallesi karar metni")
    depo = Depo(tmp_path / "db.sqlite")
    sonuc = topla("istanbul-kartal", depo, onbellek=tmp_path / "c", adaptor=KartalAdaptor("istanbul-kartal"))
    assert sonuc == {"yeni": 1, "atlandi": 0, "hata": 0}
    k = depo.getir(Karar(belediye="istanbul-kartal", kaynak_id=url).id)
    assert (k.karar_no, k.tarih, k.konu) == (111, "2026-11-05", "Yunus Mahallesi plan değişikliği")
    assert k.mahalleler == ["Yunus"]


def test_cekmekoy_sonuc_tablosu_ve_pdf(tmp_path, monkeypatch):
    tablo = """<table><tr><td>YILI</td><td>KARAR NO</td><td>TARİHİ</td><td>ÖZET</td><td>KARAR</td><td>EKLER</td></tr>
      <tr><td>2026</td><td>95</td><td>07-10-2026</td><td>MİMAR SİNAN MAHALLESİ 4287 PARSEL HİSSE SATIŞI</td>
          <td><span class="icon-pdf" onclick="dok_pdf(17217,'' )"></span></td><td></td></tr>
      <tr><td>2026</td><td>96</td><td>07-10-2026</td><td>606 ADA</td>
          <td><span class="icon-pdf" onclick="dok_pdf(17218,'' )"></span></td>
          <td><span onclick="ekgoster(1044495,'' )">Ek-1</span></td></tr></table>"""
    satirlar = sonuc_satirlari(tablo)
    assert [(x["no"], x["tarih"], x["dok"]) for x in satirlar] == [(95, "2026-10-07", "17217"),
                                                                   (96, "2026-10-07", "17218")]

    class Sahte:
        def __init__(self, adres):
            self.sorgular = []

        def sorgula(self, yil, ay):
            return satirlar if (yil, ay) == (2026, 10) else []

        def pdf(self, dok):
            return dok.encode()

        def kapat(self):
            pass

    monkeypatch.setattr("demokrasitakibi.adapters.cekmekoy.pdf_metni", lambda b: "Mimar Sinan Mahallesi karar " + b.decode())
    a = CekmekoyAdaptor("istanbul-cekmekoy", {"son_yil": 2026})
    a.tarayici_sinifi = Sahte
    depo = Depo(tmp_path / "db.sqlite")
    assert topla("istanbul-cekmekoy", depo, adaptor=a)["yeni"] == 2
    k = depo.getir(Karar(belediye="istanbul-cekmekoy", kaynak_id="2026/95").id)
    assert k.metin == "Mimar Sinan Mahallesi karar 17217" and k.mahalleler == ["Mimar Sinan"]


def test_uskudar_donem_oturum_karar():
    rtf = base64.b64encode(rb"{\rtf1 KARAR NO. : 102\par Kuleli Mahallesi\par}").decode()

    def getir(url):
        if "meclis-donem" in url:
            return {"Results": [{"ID": 4064, "ADI": "2025 MECLİS DÖNEMİ"}]}
        assert "donemId=4064" in url
        return {"Results": [{"ID": 81619, "OTURUM_TARIHI": "2025-12-04T00:00:00", "ACIKLAMA": "ARALIK 2025"}]}

    class Sahte(UskudarAdaptor):
        def gonder(self, url, govde):
            assert govde["ObjectFilter"] == {"YI_MEC_ENC_OTURUM_ID": 81619}
            return {"Results": [
                {"ID": 4308, "KARAR_NO": 102, "TARIH": "2025-12-04T00:00:00", "KONU": None,
                 "TEKLIF": "ÖZEL KALEM MÜDÜRLÜĞÜNÜN  TEKLİFİ.", "KARAR_METNI": rtf, "INT_YAYINLANSIN": True},
                {"ID": 4309, "KARAR_NO": 103, "TARIH": "2025-12-04T00:00:00", "TEKLIF": "Gizli",
                 "KARAR_METNI": None, "INT_YAYINLANSIN": False}]}

    k = list(Sahte("istanbul-uskudar", getir=getir).kararlari_listele())
    assert len(k) == 1
    assert (k[0].kaynak_id, k[0].karar_no, k[0].tarih) == ("81619/4308", 102, "2025-12-04")
    assert k[0].metin == "KARAR NO. : 102\nKuleli Mahallesi"
    assert k[0].konu == "ÖZEL KALEM MÜDÜRLÜĞÜNÜN TEKLİFİ"
    assert k[0].kaynak_url.endswith("/gundemler/81619/0")


def test_gungoren_graphql_ve_ozet_tablosu():
    sayfalar = [
        {"pageInfo": {"hasNextPage": True, "endCursor": "c1"}, "edges": [{"node": {
            "id": "d1", "title": "Meclis Karar Özeti 2026 Kasım Ayı 1. Birleşim", "date": 1793923200000,
            "description": "Kasım Ayı Meclis Toplantılarının 02.11.2026 tarihli 1.Birleşiminde", "pdfIds": ["p1"]}}]},
        {"pageInfo": {"hasNextPage": False, "endCursor": None}, "edges": [{"node": {
            "id": "d0", "title": "Meclis Kararlar 2023 Ocak 1. Birleşim", "date": 1672617600000,
            "description": "", "pdfIds": ["p0"]}}]},
    ]
    istekler = []

    class Sahte(GungorenAdaptor):
        def gonder(self, url, govde):
            istekler.append(govde["variables"]["after"])
            return {"data": {"announcements": sayfalar[len(istekler) - 1]}}

    a = Sahte("istanbul-gungoren")
    k = list(a.kararlari_listele())
    assert istekler == [None, "c1"]
    assert [(x.kaynak_id, x.tarih) for x in k] == [("https://one.gungoren.bel.tr/file/view/p1", "2026-11-02"),
                                                  ("https://one.gungoren.bel.tr/file/view/p0", "2023-01-02")]
    metin = ("S.NO\nKARAR NO\nKARARIN ÖZÜ\n1\n55\nKomisyon üyeliğine seçim\n2\n56\nGüneştepe Mahallesi plan\n"
             "l\nl\nOCR'lı eski satır\n")
    p = a.bol(k[0], metin)
    assert [(x.karar_no, x.konu) for x in p] == [(55, "Komisyon üyeliğine seçim"),
                                                (56, "Güneştepe Mahallesi plan"), (1, "OCR'lı eski satır")]


def test_avcilar_yil_sayfalari_ve_bolme():
    sayfalar = {
        "https://www.avcilar.bel.tr/meclis-kararlari":
            '<a href="https://www.avcilar.bel.tr/meclis-kararlari/2026-meclis-kararlari">2026 Meclis Kararları</a>',
        "https://www.avcilar.bel.tr/meclis-kararlari/2026-meclis-kararlari":
            '<a href="https://www.avcilar.bel.tr/upload/files/2026-meclis-kararlari/a_1.pdf">Ocak Ayı Görüntüle</a>'
            '<a href="https://www.avcilar.bel.tr/upload/files/2026-meclis-kararlari/a_2.pdf">Kasım Ayı Görüntüle</a>',
    }
    a = AvcilarAdaptor("istanbul-avcilar", getir_metin=sayfalar.__getitem__)
    k = list(a.kararlari_listele())
    assert [(x.kaynak_id.rsplit("/", 1)[1], x.baslik) for x in k] == [("a_2.pdf", "2026 Kasım Ayı"),
                                                                     ("a_1.pdf", "2026 Ocak Ayı")]
    metin = ("T.C.\nAVCILAR BELEDİYESİ\nMECLİS KARARI\nToplantının Ayı : Kasım 2026/11\n"
             "Karar No Karar Tarihi Karar Konusu\n94 02/11/2026 | Taşınmaz Tahsisi ve İşbirliği\n"
             "Protokolü\nBELEDİYE MECLİSİ, 02.11.2026 TARİHİ toplandı. Ambarlı Mahallesi\nSayfa 1/2\n"
             "ikinci sayfa metni\n"
             "T.C.\nAVCILAR BELEDİYESİ\nMECLİS KARARI\nKarar No Karar Tarihi Karar Konusu\n"
             "95 | 02/11/2026 | Kadro Değişikliği\nBELEDİYE MECLİSİ toplandı.")
    p = a.bol(k[0], metin)
    assert [(x.karar_no, x.tarih, x.konu) for x in p] == [
        (94, "2026-11-02", "Taşınmaz Tahsisi ve İşbirliği Protokolü"), (95, "2026-11-02", "Kadro Değişikliği")]
    assert "ikinci sayfa metni" in p[0].metin and "AVCILAR" not in p[0].metin


def test_cekmekoy_yarida_kalan_tarama_kaldigi_yildan_surer(tmp_path, monkeypatch):
    yillar = {2026: 9, 2025: 8, 2024: 7}  # yıl -> o yılın ilk ayındaki karar sayısı

    class Sahte:
        sorgulanan: list = []

        def __init__(self, adres):
            pass

        def sorgula(self, yil, ay):
            Sahte.sorgulanan.append(yil)
            return [{"yil": yil, "no": n, "tarih": f"{yil}-0{ay}-01", "ozet": "X", "dok": f"{yil}{n}"}
                    for n in range(1, yillar.get(yil, 0) + 1)] if ay == 1 else []

        def pdf(self, dok):
            return dok.encode()

        def kapat(self):
            pass

    monkeypatch.setattr("demokrasitakibi.adapters.cekmekoy.pdf_metni", lambda b: "karar " + b.decode())
    saat = iter(range(0, 10_000, 10))
    monkeypatch.setattr("demokrasitakibi.topla.time.monotonic", lambda: next(saat))
    depo = Depo(tmp_path / "db.sqlite")

    def yap():
        a = CekmekoyAdaptor("istanbul-cekmekoy", {"son_yil": 2026})
        a.tarayici_sinifi = Sahte
        return a

    s = topla("istanbul-cekmekoy", depo, adaptor=yap(), sure=120)  # 2025'in ortasında süre dolar
    assert s["sure_doldu"] and depo.ayar("devam:istanbul-cekmekoy") == "2025"
    Sahte.sorgulanan = []
    topla("istanbul-cekmekoy", depo, adaptor=yap())
    assert Sahte.sorgulanan[0] == 2025 and 2026 not in Sahte.sorgulanan  # bilinen yıl yeniden listelenmez
    assert len(list(depo.kararlar())) == 24
    assert depo.ayar("sonuna_kadar_tarandi:istanbul-cekmekoy") and not depo.ayar("devam:istanbul-cekmekoy")
