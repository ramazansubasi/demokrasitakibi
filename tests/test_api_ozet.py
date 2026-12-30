"""Claude API (Message Batches) ile toplu Halk Özeti: sahte istemciyle, ağ gerekmez."""
import json
from types import SimpleNamespace as NS

from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Karar
from demokrasitakibi.ozet import api

METIN = ("KARAR NO 136 İlçemiz Şifa Mahallesi Gül Sokağı üzerindeki 1195 ada 15 parselde bulunan 2.400 m² "
         "alanın Şifa Parkı olarak düzenlenmesine oybirliği ile karar verildi.")
METIN2 = ("KARAR NO 137 İlçemiz Aydınlı Mahallesi Zambak Sokağı 88 ada 3 parselde bina yüksekliği 5 kattan 8 kata "
          "çıkarılmasına oybirliği ile karar verildi.")
METIN3 = "KARAR NO 138 Belediyemiz 2027 yılı bütçesi 1.250.000.000 TL olarak oybirliği ile kabul edildi."
IYI = "Şifa Mahallesi'ndeki Gül Sokağı'nda 1195 ada 15 parseldeki 2.400 m²'lik alan Şifa Parkı olacak. Karar oybirliğiyle alındı."
UYDURMA = "Aydınlı Mahallesi'nde 99 ada 3 parselde bina 9 kata çıkacak. Karar oybirliğiyle alındı."
IYI2 = "Aydınlı Mahallesi Zambak Sokağı'ndaki 88 ada 3 parselde bina yüksekliği 5 kattan 8 kata çıktı. Karar oybirliğiyle alındı."
GENEL = "Belediyenin 2027 bütçesi 1.250.000.000 TL olarak kabul edildi. Karar oybirliğiyle alındı."


def _depo(tmp_path):
    d = Depo(tmp_path / "k.sqlite")
    ks = [Karar(belediye="istanbul-tuzla", kaynak_id=str(i), tarih=f"2026-10-0{i}", metin=m, mahalleler=mah)
          for i, (m, mah) in enumerate([(METIN, ["Şifa"]), (METIN2, ["Aydınlı"]), (METIN3, [])], 1)]
    for k in ks:
        d.kaydet(k)
    return d, ks


class SahteIstemci:
    """messages.batches.create/retrieve/results taklidi; yanıtlar karar metnine göre sırayla verilir."""

    def __init__(self, yanitlar):
        self.yanitlar = yanitlar  # karar kimliği → yanıt listesi
        self.toplular = {}
        self.messages = NS(batches=self)

    def create(self, requests):
        kid = f"msgbatch_{len(self.toplular)}"
        self.toplular[kid] = requests
        return NS(id=kid)

    def retrieve(self, kid):
        return NS(processing_status="ended", request_counts=NS(processing=0, succeeded=1))

    def results(self, kid):
        for r in self.toplular[kid]:
            metin = self.yanitlar[api.karar_kimligi(r["custom_id"])].pop(0)
            msg = NS(content=[NS(type="thinking", thinking=""), NS(type="text", text=metin)], stop_reason="end_turn",
                     usage=NS(input_tokens=1000, cache_creation_input_tokens=0, cache_read_input_tokens=2000,
                              output_tokens=300))
            yield NS(custom_id=r["custom_id"], result=NS(type="succeeded", message=msg))


def _y(ozet, mah=()):
    return json.dumps({"ozet": ozet, "mahalleler": [{"ilce": "", "mahalle": m} for m in mah],
                       "ozet_belirsiz": False}, ensure_ascii=False)


def test_ilce_isi_mahalleleri_azdan_coga_ilce_geneli_sonda(tmp_path):
    d, ks = _depo(tmp_path)
    is_ = api.ilce_isi(d, "istanbul-tuzla", set())
    assert [g for g, _ in is_.gruplar] == ["Aydınlı", "Şifa", "İlçe geneli"]
    assert api.ilce_isi(d, "istanbul-tuzla", {ks[0].id}).kimlikler == [ks[1].id, ks[2].id]
    assert len(api.ilce_isi(d, "istanbul-tuzla", set(), sinir=2).kimlikler) == 2


def test_istek_bicimi():
    k = Karar(belediye="istanbul-tuzla", kaynak_id="1", metin=METIN)
    i = api.istek(k, "claude-opus-5-5", "low")
    assert i["custom_id"] == "istanbul-tuzla__" + k.id.split(":")[1]
    p = i["params"]
    assert p["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert p["system"][0]["cache_control"]["type"] == "ephemeral"
    assert "Gül Sokağı" in p["messages"][0]["content"]
    assert "temperature" not in p and "thinking" not in p


def test_toplu_calistir_denetler_yeniden_yazdirir_ve_dosyaya_yazar(tmp_path):
    d, ks = _depo(tmp_path)
    istemci = SahteIstemci({ks[0].id: [_y(IYI, ["Şifa"])], ks[1].id: [_y(UYDURMA), _y(IYI2, ["Aydınlı"])],
                            ks[2].id: [_y(GENEL)]})
    t = api.TopluOzetleyici(istemci, "claude-opus-5-5", bekleme=0)
    isler = [api.ilce_isi(d, "istanbul-tuzla", set())]
    sonuc = t.calistir(d, isler[0].kimlikler)
    assert len(istemci.toplular) == 2                      # uydurma sayılı yanıt ikinci turda düzeltildi
    ikinci = istemci.toplular["msgbatch_1"][0]["params"]["messages"][0]["content"]
    assert "metinde olmayan sayılar" in ikinci
    assert all(s.basarili for _, s in sonuc.values())
    assert t.kullanim.cikti == 1200 and t.kullanim.dolar("claude-opus-5-5") > 0
    yazilan = api.dosyalari_yaz(isler, sonuc, "claude-opus-5-5", tmp_path / "ozet")
    assert [p.name for p in yazilan] == ["istanbul-tuzla-01-aydinli.json", "istanbul-tuzla-02-sifa.json",
                                         "istanbul-tuzla-03-ilce-geneli.json"]
    v = json.loads(yazilan[0].read_text("utf-8"))
    assert v["model"] == "claude-opus-5-5"
    assert v["kararlar"][0] == {"id": ks[1].id, "ozet": IYI2, "mahalleler": [{"ilce": "Tuzla", "mahalle": "Aydınlı"}],
                                "ozet_belirsiz": False}
    # ikinci çalıştırma numaradan devam eder
    yazilan2 = api.dosyalari_yaz(isler[:1], {ks[0].id: sonuc[ks[0].id]}, "m", tmp_path / "ozet")
    assert yazilan2[0].name.startswith("istanbul-tuzla-04-")
    # yazılan dosya hazır özet yükleyicisinden geçer
    from demokrasitakibi.ozet.hazir import ozet_dosyasi_uygula
    assert ozet_dosyasi_uygula(d, yazilan[0])["yeni"] == 1


def test_iki_turda_da_gecemeyen_yazilmaz(tmp_path):
    d, ks = _depo(tmp_path)
    istemci = SahteIstemci({ks[1].id: [_y(UYDURMA), _y(UYDURMA)]})
    sonuc = api.TopluOzetleyici(istemci, bekleme=0).calistir(d, [ks[1].id])
    assert not sonuc[ks[1].id][1].basarili
    assert api.dosyalari_yaz([api.IlceIsi("istanbul-tuzla", [("Aydınlı", [ks[1].id])])], sonuc, "m",
                             tmp_path / "o") == []


def test_duzeltme_turu_gonderilemezse_ilk_turun_ozetleri_kalir(tmp_path):
    """Bakiye ilk turdan sonra biterse yazılmış (ücreti ödenmiş) özetler kaybolmaz."""
    d, ks = _depo(tmp_path)
    istemci = SahteIstemci({ks[0].id: [_y(IYI, ["Şifa"])], ks[1].id: [_y(UYDURMA)]})
    asil = istemci.create

    def create(requests):
        if istemci.toplular:
            raise RuntimeError("credit balance is too low")
        return asil(requests)

    istemci.create = create
    sonuc = api.TopluOzetleyici(istemci, bekleme=0).calistir(d, [ks[0].id, ks[1].id])
    assert sonuc[ks[0].id][1].basarili and not sonuc[ks[1].id][1].basarili


def test_tahmin_anahtarsiz_calisir(tmp_path):
    d, _ = _depo(tmp_path)
    satir = api.tahmin(d, [("istanbul-tuzla", 0)], set())
    assert satir[-1]["ilce"] == "TOPLAM" and satir[-1]["karar"] == 3 and satir[-1]["claude-opus-5-5"] > 0


def test_kapsam_mahalle_ve_genel(tmp_path):
    d, ks = _depo(tmp_path)
    assert [g for g, _ in api.ilce_isi(d, "istanbul-tuzla", set(), kapsam="mahalle").gruplar] == ["Aydınlı", "Şifa"]
    assert api.ilce_isi(d, "istanbul-tuzla", set(), kapsam="genel").kimlikler == [ks[2].id]
    assert api.ilce_isi(d, api.IBB, set(), kapsam="mahalle").kimlikler == []
