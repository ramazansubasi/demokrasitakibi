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
