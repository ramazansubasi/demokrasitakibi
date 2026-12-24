"""Mahalle anmayan İBB kararlarında ilçe haritası."""
import gzip
import json
import sqlite3

import pytest

from demokrasitakibi import konum
from demokrasitakibi.ilce import anilan_ilceler, ozetteki_mahalleler, yer_karari
from demokrasitakibi.kayit import belediyeler
from demokrasitakibi.site import _ozet_uyeleri, disa_aktar


def ilceler(ozet="", baslik="", belediye="istanbul-ibb"):
    return [k.removeprefix("istanbul-") for k in
            anilan_ilceler({"belediye": belediye, "baslik": baslik, "halk_ozeti": ozet})]


@pytest.mark.parametrize("ozet, beklenen", [
    ("Fatih, Zeytinburnu, Bakırköy, Küçükçekmece, Avcılar, Beylikdüzü, Büyükçekmece ve Silivri'de riskli binalara destek",
     ["fatih", "zeytinburnu", "bakirkoy", "kucukcekmece", "avcilar", "beylikduzu", "buyukcekmece", "silivri"]),
    ("Başakşehir ve Esenyurt ilçelerinde yol yapılacak", ["basaksehir", "esenyurt"]),
    ("Eyüp'teki 5 ada 3 parsel", ["eyupsultan"]),
    # Kurum, hat, kişi ve mahalle adındaki ilçe yer değildir
    ("Kartal Belediyesi'nin bütçesi onaylandı", []),
    ("Yapımı süren Üsküdar-Ümraniye-Çekmeköy Metro hattı", []),
    ("Meclis üyesi Ahmet Kartal'ın istifası", []),
    ("Karar Fatih Sultan Mehmet Köprüsü'nü ilgilendiriyor", []),
])
def test_ozetten(ozet, beklenen):
    assert ilceler(ozet) == beklenen


def test_basliktan():
    assert ilceler(baslik="Kartal, Soğanlık, 139/2 Pafta, 1101 ada 4 parsel") == ["kartal"]
    assert ilceler(baslik="1/5000 ölçekli Üsküdar Gerigörünüm Planı") == ["uskudar"]
    assert ilceler(baslik="Kadıköy Belediyesi 2027 Mali Yılı Bütçesi") == []
    assert ilceler(baslik="Eyüp Sultan Mah. 1799 parsel.") == []   # Sancaktepe'nin mahallesi


def test_baslik_ve_ozet_celisirse_harita_yok():
    assert ilceler("Kadıköy'deki Fikirtepe planı", "Pendik İlçesi, Kurtköy 8881 ada") == []


def test_ilce_belediyesinin_karari_kapsam_disi():
    assert ilceler("Fatih'te yol yapılacak", belediye="istanbul-fatih") == []


def test_butun_ilcelerin_siniri_var():
    s = konum.ilce_sinirlari()
    assert {k for k, b in belediyeler().items() if b.get("ilce")} <= set(s)
    assert all(len(h) >= 4 and h[0] == h[-1] for v in s.values() for h in v["g"])


def test_site_ilce_konumu(tmp_path):
    db = tmp_path / "k.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE karar (id TEXT, veri TEXT)")
    c.execute("CREATE TABLE karar_mahalle (karar_id TEXT, belediye TEXT, mahalle TEXT)")

    def ekle(kid, ozet, baslik="Karar"):
        c.execute("INSERT INTO karar VALUES (?, ?)", (kid, json.dumps(
            {"id": kid, "belediye": "istanbul-ibb", "tarih": "2026-12-17", "baslik": baslik, "metin": "x",
             "halk_ozeti": ozet, "belgeler": []}, ensure_ascii=False)))
    ekle("istanbul-ibb:1", "Fatih ve Silivri'de riskli binalara destek verilecek")
    ekle("istanbul-ibb:2", "Fatih'te bir mahalle kararı")
    c.execute("INSERT INTO karar_mahalle VALUES ('istanbul-ibb:2', 'istanbul-fatih', 'Aksaray')")
    ekle("istanbul-ibb:3", "Fatih'te kullanılacak ödenek", "Bütçe aktarımı")
    c.commit()
    c.close()
    disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "bos")
    v = tmp_path / "site/veri"
    ks = {i: k for f in (v / "karar").glob("*.json.gz") for i, k in json.loads(gzip.decompress(f.read_bytes())).items()}
    assert ks["istanbul-ibb:1"]["konum"] == {"i": ["fatih", "silivri"]}
    assert ks["istanbul-ibb:2"]["konum"] == {"m": ["fatih:Aksaray"]}
    assert "konum" not in ks["istanbul-ibb:3"]
    assert json.loads((v / "konum/ilce-fatih.json").read_text("utf-8"))["ad"] == "Fatih"
    assert not (v / "konum/ilce-tuzla.json").exists()


def _k(ozet, belediye="istanbul-cekmekoy", baslik=""):
    return {"belediye": belediye, "baslik": baslik, "halk_ozeti": ozet}


@pytest.mark.parametrize("ozet, kategori, beklenen", [
    ("256 ada 8 parselde plan değişikliği için yapılan itiraz reddedildi", "Diğer", True),
    ("Cendere Caddesi boyunca bisiklet yolu yapılacak", "Ulaşım", True),
    ("Belediyenin 2019 yılı kesin hesabı kabul edildi", "Bütçe", False),
    ("Belediyeye ait deniz taşıtları işletmeye devredildi", "Taşınmaz", False),
    ("Hilvan Belediyesi'ne park yapımı için yardım yapılacak, Atatürk Parkı yenilenecek", "Park ve yeşil alan", False),
    ("İmar Komisyonu üyeleri seçildi; imar planlarını inceleyecek", "İmar", False),
])
def test_yer_karari(ozet, kategori, beklenen):
    assert yer_karari(_k(ozet), kategori) is beklenen


def test_ozetteki_mahalleler():
    assert ozetteki_mahalleler(_k("Alemdağ Merkez planında 184 ada 6 parsel park olacak")) == ["Alemdağ"]
    assert ozetteki_mahalleler(_k("Alibeyköy'deki plan notu değişti", "istanbul-eyupsultan")) == ["Alibeyköy"]
    assert ozetteki_mahalleler(_k("Yeni, Dumlupınar ve Kaynarca mahallelerinde yol; Kaynarca'da park", "istanbul-pendik")) == []


def test_ozet_uyeleri():
    k = "Meclis, {} üyeli İmar Komisyonu'nu seçti. Kararda adı geçen kişiler: Ali Şirin, Zehra Gökbudak."
    assert _ozet_uyeleri(_k(k.format(2))) == ["Ali Şirin", "Zehra Gökbudak"]
    assert _ozet_uyeleri(_k(k.format(5))) == []                       # liste eksik
    assert _ozet_uyeleri(_k(k.format(2) + " Biri istifa etti.")) == []


def test_ilce_belediyesi_yer_karari_haritasi(tmp_path):
    db = tmp_path / "k.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE karar (id TEXT, veri TEXT)")
    c.execute("CREATE TABLE karar_mahalle (karar_id TEXT, belediye TEXT, mahalle TEXT)")
    for i, ozet in enumerate(["256 ada 8 parselin plan itirazı reddedildi", "Alemdağ'da park yapılacak: 5 ada 3 parsel",
                              "Memur kadrosu açıldı"]):
        c.execute("INSERT INTO karar VALUES (?, ?)", (f"istanbul-cekmekoy:{i}", json.dumps(
            {**_k(ozet), "id": f"istanbul-cekmekoy:{i}", "tarih": "2020-01-01", "metin": "x", "belgeler": []})))
    c.commit()
    c.close()
    disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "bos")
    ks = {i[-1]: k for f in (tmp_path / "site/veri/karar").glob("*.json.gz") for i, k in json.loads(gzip.decompress(f.read_bytes())).items()}
    assert ks["0"]["konum"] == {"i": ["cekmekoy"]}
    assert ks["1"]["konum"] == {"m": ["cekmekoy:Alemdağ"]}
    assert "konum" not in ks["2"]
