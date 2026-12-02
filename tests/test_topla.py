import pymupdf as fitz

from demokrasitakibi import http
from demokrasitakibi.adapters.base import Adaptor
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Belge, Karar
from demokrasitakibi.topla import topla


def pdf(metin: str) -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((50, 72), metin, fontname="helv")
    return doc.tobytes()


class Sahte(Adaptor):
    def kararlari_listele(self):
        yield Karar(belediye=self.belediye, kaynak_id="k1", baslik="Karar 1",
                    belgeler=[Belge(url="https://ornek/k1.pdf")])


def test_uctan_uca(tmp_path, monkeypatch):
    # Yerleşik Helvetica Türkçe harf basamadığı için ASCII metin; normalleştirme ayrıca test ediliyor.
    monkeypatch.setattr(http, "get", lambda url: pdf("Orhanli Mahallesi ve Aydinli Mahallesi sinirinda park"))
    monkeypatch.setattr("demokrasitakibi.topla.mahalleler", lambda b: ["Orhanli", "Aydinli"])
    depo = Depo(tmp_path / "db.sqlite")
    s = topla("istanbul-tuzla", depo, onbellek=tmp_path / "c", adaptor=Sahte("istanbul-tuzla", getir=lambda u: None))
    assert s == {"yeni": 1, "atlandi": 0, "hata": 0}
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="k1").id)
    assert "Orhanli Mahallesi" in k.metin
    assert k.mahalleler == ["Aydinli", "Orhanli"]
    assert [x.kaynak_id for x in depo.mahalle_kararlari("istanbul-tuzla", "Orhanli")] == ["k1"]
    # ikinci çalıştırmada aynı karar atlanır
    s2 = topla("istanbul-tuzla", depo, onbellek=tmp_path / "c", adaptor=Sahte("istanbul-tuzla", getir=lambda u: None))
    assert s2 == {"yeni": 0, "atlandi": 1, "hata": 0}


def test_metinden_konu_tarih_no():
    from demokrasitakibi.metin import karar_no_bul, konu_bul, tarih_bul, tarih_cevir
    t = "T.C. TUZLA BELEDİYE BAŞKANLIĞI MECLİS KARARI KARAR TARİHİ 09.10.2026 KARAR NO 136 KARAR KONUSU “Bütçe Tasarısı (2027-2029)” BELEDİYE MECLİSİ"
    assert (tarih_bul(t), karar_no_bul(t), konu_bul(t)) == ("2026-10-09", 136, "Bütçe Tasarısı (2027-2029)")
    b = "Karar Tarihi 05.01.2026 MECLİS KARARI Karar No 2026 / 1 KONU : Denetim Komisyonunun oluşturulması. TEKLİF : Yazı"
    assert (tarih_bul(b), karar_no_bul(b), konu_bul(b)) == ("2026-01-05", 1, "Denetim Komisyonunun oluşturulması.")
    assert tarih_cevir("5 Kasım 2026") == "2026-11-05"


class Sirali(Adaptor):
    yeniden_eskiye = True

    def __init__(self, *a, n=0, **kw):
        super().__init__(*a, **kw)
        self.n = n
        self.okunan = 0

    def kararlari_listele(self):
        for i in range(self.n, 0, -1):
            self.okunan += 1
            yield Karar(belediye=self.belediye, kaynak_id=f"k{i}", metin=f"karar {i}")


def test_bilinen_kararlarda_erken_durma(tmp_path, monkeypatch):
    monkeypatch.setattr("demokrasitakibi.topla.ARDISIK_BILINEN", 3)
    depo = Depo(tmp_path / "db.sqlite")
    yap = lambda n, **kw: Sirali("istanbul-tuzla", getir=lambda u: None, n=n)
    assert topla("istanbul-tuzla", depo, adaptor=yap(10))["yeni"] == 10
    a = yap(12)
    s = topla("istanbul-tuzla", depo, adaptor=a)
    assert s["yeni"] == 2 and a.okunan == 5       # 2 yeni + 3 bilinen, sonra durur
    a = yap(12)
    s = topla("istanbul-tuzla", depo, adaptor=a, tam=True)
    assert s["yeni"] == 0 and a.okunan == 12      # --tam: sonuna kadar tarar
