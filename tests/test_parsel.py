import json

from demokrasitakibi import konum
from demokrasitakibi.parsel import parseller


def test_ibb_karari_ilceyi_kunyenin_onunden_alir():
    k = {"belediye": "istanbul-ibb",
         "baslik": "Tuzla İlçesi, Mimar Sinan Mahallesi, 8068 Ada 1 Parsele İlişkin 1/1000 Ölçekli UİP Değişikliği",
         "metin": "... Kartal İlçesi, Yakacık Mahallesi, 1546 ada 1 parsel ..."}
    ps = parseller(k)
    assert [(p.ilce, p.anahtar) for p in ps] == [("istanbul-tuzla", "8068/1"), ("istanbul-kartal", "1546/1")]
    assert "mimar sinan mahallesi" in ps[0].ipucu


def test_ilce_belediyesi_ve_parsel_listeleri():
    k = {"belediye": "istanbul-tuzla", "konu": "Orhanlı 7747 ada 6 ve 7 parseller ile 120 ada, 3 nolu parsel",
         "metin": "Aydınlı Mah. 6070 Ada 2 Parsel - Tahsis; 9100 Ada 1 Parsel"}
    assert [p.anahtar for p in parseller(k)] == ["7747/6", "7747/7", "120/3", "6070/2", "9100/1"]
    assert all(p.ilce == "istanbul-tuzla" for p in parseller(k))


def test_ilcesi_bilinmeyen_kunye_mahallenin_ilcesine_yazilir():
    k = {"belediye": "istanbul-ibb", "konu": "Aydınlı Mahallesi 154 ada 1 parsel"}
    assert [p.ilce for p in parseller(k, ["istanbul-tuzla"])] == ["istanbul-tuzla"]
    assert parseller(k) == []  # hiçbir ilçe bilinmiyorsa yer gösterilmez
    assert parseller({"belediye": "istanbul-tuzla", "konu": "Bütçe"}) == []


def test_yer_adlari():
    assert konum.yer_adlari({"baslik": "Kömürcü Sokak Parkı'nın isminin değiştirilmesi"}) == ["Kömürcü Sokak Parkı"]
    assert konum.yer_adlari({"konu": "Şehit Ahmet Yılmaz Parkına isim verilmesi"}) == ["Şehit Ahmet Yılmaz Parkı"]
    assert konum.yer_adlari({"konu": "park yapımı"}) == []


def test_halkalar_ve_sadelestirme():
    kare = {"type": "Polygon", "coordinates": [[[29.0, 40.0], [29.0000001, 40.00005], [29.0, 40.0001],
                                                [29.0001, 40.0001], [29.0001, 40.0], [29.0, 40.0]]]}
    assert len(konum.halkalar(kare)[0]) == 6
    assert len(konum.halkalar(kare, tol=0.00001)[0]) == 5
    assert konum.halkalar({"type": "Point", "coordinates": [29, 40]}) == []


def test_parsel_sorgula_ipucu_ve_belirsizlik(monkeypatch):
    tkgm = {"ilce": 532, "mahalleler": {"Akfırat": 1, "Aydınlı": 2, "Orhanlı": 3}}
    var = {(2, "8068", "1"), (3, "154", "1"), (1, "154", "1")}
    sorgu = []

    def sahte(url, tries=3):
        mid, ada, parsel = url.rsplit("/", 3)[1:]
        sorgu.append(int(mid))
        if (int(mid), ada, parsel) in var:
            return {"geometry": {"type": "Polygon", "coordinates": [[[29, 40], [29, 41], [30, 41], [29, 40]]]},
                    "properties": {"mahalleAd": {1: "Akfırat", 2: "Aydınlı", 3: "Orhanlı"}[int(mid)], "alan": "118,00",
                                   "nitelik": "Arsa"}}
        return None

    monkeypatch.setattr(konum, "_json", sahte)
    # İpucundaki tapu mahallesi önce denenir ve bulununca başkası sorulmaz
    assert konum.parsel_sorgula(tkgm, "154", "1", "tuzla orhanlı ")["m"] == "Orhanlı" and sorgu == [3]
    # İpucu yoksa iki mahallede çıkan parsel belirsiz: harita gösterilmez
    assert "belirsiz" in konum.parsel_sorgula(tkgm, "154", "1")
    # Tek mahallede çıkan parsel kabul edilir
    assert konum.parsel_sorgula(tkgm, "8068", "1", "mimar sinan mahallesi")["a"] == "118,00"
    assert "yok" in konum.parsel_sorgula(tkgm, "1", "1")


def test_yukle_tohum_ve_onbellegi_birlestirir(tmp_path):
    t, o = tmp_path / "t", tmp_path / "o"
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"1/1": {"g": [[[1, 2]]]}, "2/2": {"yok": "2026-01-01"}}}, t)
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"1/1": {"yok": "2026-12-01"}, "2/2": {"g": [[[3, 4]]]}}}, o)
    v = konum.yukle("istanbul-tuzla", o, t)
    assert v["parsel"]["1/1"] == {"g": [[[1, 2]]]} and v["parsel"]["2/2"] == {"g": [[[3, 4]]]}
    assert json.loads((o / "istanbul-tuzla.json").read_text("utf-8"))["parsel"]["1/1"]["yok"] == "2026-12-01"


def test_topla_once_sinirlar_tkgm_reddedince_birakir(tmp_path, monkeypatch):
    sira = []
    monkeypatch.setattr(konum, "_nominatim", lambda q: sira.append(q) or [])
    monkeypatch.setattr(konum, "tkgm_ilce", lambda kod, veri: {"mahalleler": {"X": 1}})

    def red(*a, **k):
        sira.append("tkgm")
        raise OSError("403")
    monkeypatch.setattr(konum, "_json", red)
    ihtiyac = {"istanbul-fatih": {"parsel": {f"{i}/1": ("2026", "", []) for i in range(200)}, "mahalle": {}, "yer": {}},
               "istanbul-eyupsultan": {"parsel": {"1/1": ("2026", "", [])}, "mahalle": {"Deneme": "2026"}, "yer": {}}}
    s = konum.topla(ihtiyac, onbellek=tmp_path)
    assert sira[0].startswith("Deneme Mahallesi") and s == {"istanbul-fatih": 0, "istanbul-eyupsultan": 1}
    assert konum.TKGM_HATA_SINIRI <= sira.count("tkgm") <= konum.TKGM_HATA_SINIRI + 3


def test_ag_hatasi_bulunamadi_sayilmaz(tmp_path, monkeypatch):
    monkeypatch.setattr(konum, "_nominatim", lambda q: None)
    konum.topla({"istanbul-eyupsultan": {"parsel": {}, "mahalle": {"Deneme": "2026"}, "yer": {}}}, onbellek=tmp_path)
    assert konum.yukle("istanbul-eyupsultan", tmp_path, tmp_path)["mahalle"] == {}


def test_taranmis_metinde_bir_yerine_l():
    k = {"belediye": "istanbul-bakirkoy", "metin": "938 ada, 30 parsel, l39 ada, 72 ve 102 parseller"}
    assert [p.anahtar for p in parseller(k)] == ["938/30", "139/72", "139/102"]


def test_kagithane_sapkali_yazim(monkeypatch):
    r = {"category": "boundary", "display_name": "Çağlayan Mahallesi, Kâğıthane, İstanbul",
         "geojson": {"type": "Polygon", "coordinates": [[[28.9, 41], [29, 41], [29, 41.1], [28.9, 41]]]}}
    monkeypatch.setattr(konum, "_nominatim", lambda q: [r])
    assert konum.mahalle_sorgula("Çağlayan", "Kağıthane", "İstanbul")["g"]
