import json
from pathlib import Path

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


def test_yukle_tohum_ve_onbellegi_birlestirir(tmp_path):
    t, o = tmp_path / "t", tmp_path / "o"
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"1/1": {"g": [[[1, 2]]]}, "2/2": {"yok": "2026-01-01"}}}, t)
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"1/1": {"yok": "2026-12-01"}, "2/2": {"g": [[[3, 4]]]}}}, o)
    v = konum.yukle("istanbul-tuzla", o, t)
    assert v["parsel"]["1/1"] == {"g": [[[1, 2]]]} and v["parsel"]["2/2"] == {"g": [[[3, 4]]]}
    assert json.loads((o / "istanbul-tuzla.json").read_text("utf-8"))["parsel"]["1/1"]["yok"] == "2026-12-01"


def test_topla_yalniz_osm_sorgular_parselleri_korur(tmp_path, monkeypatch):
    sorgu = []
    monkeypatch.setattr(konum, "_get", lambda url, **kw: sorgu.append(url) or b"[]")
    eski = {"g": [[[29, 40], [29, 41], [30, 41], [29, 40]]]}
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"8068/1": eski}}, tmp_path)
    k = {"id": "a", "belediye": "istanbul-tuzla", "tarih": "2026-12-01", "konu": "Aydınlı Mahallesi 154 ada 1 parsel"}
    ihtiyac = konum.ihtiyaclar([k], {"a": [("istanbul-tuzla", "Aydınlı")]})
    assert konum.topla(ihtiyac, onbellek=tmp_path) == {"istanbul-tuzla": 0}   # Tuzla sınırları depoda hazır
    assert konum.topla({"istanbul-eyupsultan": {"mahalle": {"Olmayan": "2026"}, "yer": {}}}, onbellek=tmp_path) \
        == {"istanbul-eyupsultan": 1}
    assert len(sorgu) == 1 and sorgu[0].startswith(konum.NOMINATIM)
    assert konum.yukle("istanbul-tuzla", tmp_path, tmp_path)["parsel"] == {"8068/1": eski}


def test_ag_hatasi_bulunamadi_sayilmaz(tmp_path, monkeypatch):
    monkeypatch.setattr(konum, "_nominatim", lambda q: None)
    konum.topla({"istanbul-eyupsultan": {"mahalle": {"Deneme": "2026"}, "yer": {}}}, onbellek=tmp_path)
    assert konum.yukle("istanbul-eyupsultan", tmp_path, tmp_path)["mahalle"] == {}


def test_taranmis_metinde_bir_yerine_l():
    k = {"belediye": "istanbul-bakirkoy", "metin": "938 ada, 30 parsel, l39 ada, 72 ve 102 parseller"}
    assert [p.anahtar for p in parseller(k)] == ["938/30", "139/72", "139/102"]


def test_kagithane_sapkali_yazim(monkeypatch):
    r = {"category": "boundary", "display_name": "Çağlayan Mahallesi, Kâğıthane, İstanbul",
         "geojson": {"type": "Polygon", "coordinates": [[[28.9, 41], [29, 41], [29, 41.1], [28.9, 41]]]}}
    monkeypatch.setattr(konum, "_nominatim", lambda q: [r])
    assert konum.mahalle_sorgula("Çağlayan", "Kağıthane", "İstanbul")["g"]


def test_tkgm_mahalle_numarasi():
    from demokrasitakibi import konum
    from demokrasitakibi.parsel import Parsel
    no = konum.tkgm_mahalleleri()["istanbul-kartal"]
    p = lambda ipucu: Parsel("istanbul-kartal", "2883", "4", ipucu)  # noqa: E731
    assert konum.tkgm_no(p("ait olan kartal atalar mahallesi 187 pafta"), no) == 206212
    assert konum.tkgm_no(p("187 pafta"), no, tapu="Atalar") == 206212
    assert konum.tkgm_no(p("bilinmeyen mahallesi"), no) == 0
    assert konum.tkgm_no(p("187 pafta"), no) == 0
    assert konum.tkgm_no(p("petrol iş mahallesi"), no) == 206211   # listede "Petrol-iş"


def test_ankara_sinirlari_kaynakli():
    """OSM'de olmayan Ankara mahalleleri Şeffaf Ankara'dan; kaynağı kayıtta ve sitede yazar (CC BY 4.0)."""
    v = konum.yukle("ankara-polatli", onbellek=Path("/yok"))["mahalle"]
    abb = [m for m in v.values() if m.get("s") == "abb"]
    assert len(abb) > 50 and all(len(h) >= 4 and h[0] == h[-1] for m in abb for h in m["g"])
    assert "Şeffaf Ankara" in (Path(__file__).resolve().parents[1] / "site/index.html").read_text("utf-8")


def test_eksik_sinirlar_tamam():
    """Ankara'nın bütün mahallelerinin sınırı var; İstanbul'da yalnız bugün mahalle olmayan eski adlar eksik."""
    from demokrasitakibi.kayit import ilceler, mahalleler
    eksik = {il: [m for kod in ilceler(il) for m in mahalleler(kod)
                  if "g" not in konum.yukle(kod, onbellek=Path("/yok"))["mahalle"].get(m, {})] for il in ("Ankara", "İstanbul")}
    assert eksik["Ankara"] == [] and len(eksik["İstanbul"]) == 11
