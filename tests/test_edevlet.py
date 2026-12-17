"""e-Devlet karar sorgulama adaptörü (Silivri) — ağsız."""
from demokrasitakibi.adapters import ADAPTORLER, EDevletAdaptor
from demokrasitakibi.adapters.edevlet import detay_coz, liste_coz
from demokrasitakibi.kayit import belediyeler
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Karar
from demokrasitakibi.topla import topla

LISTE = """<table><thead><tr><th>Karar Numarası</th><th>Karar Özeti</th><th>Karar Sonucu</th><th>İşlem</th></tr></thead>
<tbody>
  <tr>
    <td>141</td>
    <td>Plan ve B&uuml;t&ccedil;e Komisyonu &Uuml;ye se&ccedil;imi.</td>
    <td>-</td>
    <td><a href="/silivri-belediyesi-meclis-karari-sorgulama?karar=Detay&index=0">Detay</a></td>
  </tr>
  <tr>
    <td>142</td>
    <td>Alibey Mahallesi 120 ada 5 parsel imar planı değişikliği.</td>
    <td>-</td>
    <td><a href="/silivri-belediyesi-meclis-karari-sorgulama?karar=Detay&amp;index=1">Detay</a></td>
  </tr>
</tbody></table>"""

DETAY = """<div class="resultContainer"> <dl class="compact"> <dt>Sorgulama Türü</dt> <dd>Meclis Kararı</dd>
<dt>Karar Tarihi</dt> <dd>07/12/2026</dd> <dt>Karar Numarası</dt> <dd>142</dd>
<dt>Karar Özeti</dt> <dd>Alibey Mahallesi 120 ada 5 parsel imar planı değişikliği.</dd>
<dt>Karar Sonucu</dt> <dd>-</dd> </dl>
<h3 class="definitionHeader">Teklif</h3> <div class="richText"> 2576079, 03.12.2026, Kalem Bürosu [Yazı İşleri Müdürlüğü] </div>
<h3 class="definitionHeader">Karar</h3> <div class="richText"> Alibey Mahallesi 120 ada 5 parselde
plan değişikliğinin oy birliği ile kabulüne, karar verildi. </div> </div>"""


def test_liste_ve_detay_cozumleme():
    assert liste_coz(LISTE) == [
        {"no": 141, "ozet": "Plan ve Bütçe Komisyonu Üye seçimi.", "index": 0},
        {"no": 142, "ozet": "Alibey Mahallesi 120 ada 5 parsel imar planı değişikliği.", "index": 1}]
    d = detay_coz(DETAY)
    assert d["Karar Numarası"] == "142" and d["Karar Tarihi"] == "07/12/2026"
    assert d["Teklif"].startswith("2576079")
    assert d["Karar"] == ("Alibey Mahallesi 120 ada 5 parselde\n"
                          "plan değişikliğinin oy birliği ile kabulüne, karar verildi.")


class Sahte:
    """Oturum tarihleri ve listeleri sabit; detayı yalnızca son listeden verir (gerçek sitedeki gibi)."""

    oturumlar = {2026: {"07/12/2026": [141, 142], "02/11/2026": [133]}, 2025: {"01/12/2025": [150]}}
    istenen: list = []

    def __init__(self, hizmet, bekleme):
        self.son = []

    def yillar(self):
        return sorted(self.oturumlar, reverse=True)

    def tarihler(self, yil):
        return list(self.oturumlar[yil])  # e-Devlet eskiden yeniye veriyor; adaptör sıralar

    def liste(self, yil, tarih):
        Sahte.istenen.append(tarih)
        self.son = [(n, tarih) for n in self.oturumlar[yil][tarih]]
        return [{"no": n, "ozet": f"Karar {n}", "index": i} for i, n in enumerate(self.oturumlar[yil][tarih])]

    def detay(self, index):
        n, tarih = self.son[index]
        metin = "Alibey Mahallesinde park yapılmasına karar verildi." if n == 142 else f"Karar {n} metni."
        return {"Karar Numarası": str(n), "Karar Tarihi": tarih, "Karar": metin, "Karar Sonucu": "-"}


def test_silivri_kayit_defterinde_edevlet():
    b = belediyeler()["istanbul-silivri"]
    assert ADAPTORLER[b["adaptor"]] is EDevletAdaptor
    assert b["ayarlar"]["hizmet"] == "silivri-belediyesi-meclis-karari-sorgulama"


def test_topla_tam_metni_detaydan_alir(tmp_path):
    a = EDevletAdaptor("istanbul-silivri", {"hizmet": "silivri-belediyesi-meclis-karari-sorgulama"})
    a.oturum_sinifi = Sahte
    depo = Depo(tmp_path / "db.sqlite")
    assert topla("istanbul-silivri", depo, adaptor=a)["yeni"] == 4
    k = depo.getir(Karar(belediye="istanbul-silivri", kaynak_id="2026-12-07/142").id)
    assert (k.tarih, k.karar_no, k.baslik) == ("2026-12-07", 142, "Karar 142")
    assert k.metin == "Alibey Mahallesinde park yapılmasına karar verildi."
    assert k.mahalleler == ["Alibey"]


def test_devam_noktasindan_surer():
    Sahte.istenen = []
    a = EDevletAdaptor("istanbul-silivri", {"hizmet": "x"})
    a.oturum_sinifi = Sahte
    a.devam = "02/11/2026"
    k = list(a.kararlari_listele())
    assert Sahte.istenen == ["02/11/2026", "01/12/2025"]
    assert [x.kaynak_id for x in k] == ["2026-11-02/133", "2025-12-01/150"]
    assert a.devam_noktasi(k[0]) == "02/11/2026"


def test_kesme_isareti_duzeltilir():
    satir = LISTE.replace("Plan ve B&uuml;t&ccedil;e Komisyonu &Uuml;ye se&ccedil;imi.",
                          "Silivri Ezgi A.Ş.?nin UYSAL?ın temsili. Uygun mu? Evet")
    assert liste_coz(satir)[0]["ozet"] == "Silivri Ezgi A.Ş.’nin UYSAL’ın temsili. Uygun mu? Evet"


def test_bos_ya_da_basarisiz_liste_yinelenir():
    from demokrasitakibi.adapters.edevlet import EDevletOturumu

    o = EDevletOturumu("x", bekleme=0)
    cevaplar = iter([
        "<html>form</html>",                                   # 1. deneme: Sorgula
        "<div class='asyncRequired'></div> var redirectURL = 'eA==';",  # sıraya alındı
        '{"requestStatus": "FAILED"}',
        "{}",                                                  # 2. deneme: tarihler (ajax)
        "<html>form</html>",
        "<p>boş</p>",                                          # sıraya alınmadan boş liste
        "{}", "<html>form</html>", LISTE,                      # 3. deneme: sonuç
    ])
    o._istek = lambda sorgu, veri=None: next(cevaplar)
    assert [s["no"] for s in o.liste(2026, "16/10/2026", ara=0)] == [141, 142]
