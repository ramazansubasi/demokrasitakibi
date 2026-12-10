"""Önceden yazılmış (ör. Claude ile) Halk Özetlerinin tohum/halk-ozeti/ dosyalarından havuza aktarılması."""
import json

from demokrasitakibi import cli
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Karar
from demokrasitakibi.ozet.hazir import ozet_dosyasi_uygula

METIN = ("KARAR TARİHİ 09.10.2026 KARAR NO 136 İlçemiz Şifa Mahallesi Gül Sokağı üzerindeki 1195 ada 15 "
         "parselde bulunan 2.400 m² alanın Şifa Parkı olarak düzenlenmesine oybirliği ile karar verildi. "
         "Başvuru sahibi Orhanlı Mahallesi sakinidir.")
IYI = ("Şifa Mahallesi'ndeki Gül Sokağı'nda 1195 ada 15 parseldeki 2.400 m²'lik alan Şifa Parkı olacak. "
       "Karar oybirliğiyle alındı.")


def _hazirla(tmp_path, ozetler):
    depo = Depo(tmp_path / "k.sqlite")
    k = Karar(belediye="istanbul-tuzla", kaynak_id="t1", tarih="2026-10-09", karar_no=136, metin=METIN,
              mahalleler=["Orhanlı", "Şifa"])
    depo.kaydet(k)
    yol = tmp_path / "ozet.json"
    yol.write_text(json.dumps({"saglayici": "claude", "model": "claude-opus-5-5",
                               "kararlar": [dict(id=k.id, **o) for o in ozetler]}, ensure_ascii=False))
    return depo, k.id, yol


def test_hazir_ozet_denetlenip_kaydedilir(tmp_path):
    depo, kid, yol = _hazirla(tmp_path, [{"ozet": IYI, "mahalleler": [{"ilce": "Tuzla", "mahalle": "Şifa"}]}])
    assert ozet_dosyasi_uygula(depo, yol)["yeni"] == 1
    k = depo.getir(kid)
    assert k.halk_ozeti == IYI and k.mahalleler == ["Şifa"]  # tesadüfen geçen Orhanlı elendi
    assert k.ozet_bilgi["model"] == "claude-opus-5-5" and k.ozet_bilgi["durum"] == "tamam"
    # ikinci çalıştırma karara dokunmaz; Ollama işi de bu kararı bekleyen saymaz
    assert ozet_dosyasi_uygula(depo, yol)["ayni"] == 1
    from demokrasitakibi.ozet import ISTEM_SURUMU
    assert depo.ozet_bekleyenler(istem_surumu=ISTEM_SURUMU) == []


def test_uydurma_sayili_hazir_ozet_reddedilir(tmp_path):
    depo, kid, yol = _hazirla(tmp_path, [{"ozet": "Şifa Parkı 9.999 m² olacak. Karar oybirliğiyle alındı."}])
    assert ozet_dosyasi_uygula(depo, yol)["reddedildi"] == 1
    assert depo.getir(kid).halk_ozeti == ""


def test_ice_aktar_hazir_ozetleri_de_yazar(tmp_path, monkeypatch):
    depo, kid, yol = _hazirla(tmp_path, [{"ozet": IYI}])
    depo.db.close()
    (tmp_path / "tohum" / "halk-ozeti").mkdir(parents=True)
    yol.rename(tmp_path / "tohum" / "halk-ozeti" / "istanbul-tuzla-01.json")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--veritabani", str(tmp_path / "k.sqlite"), "ice-aktar"]) == 0
    assert Depo(tmp_path / "k.sqlite").getir(kid).halk_ozeti == IYI
