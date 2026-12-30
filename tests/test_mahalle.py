from demokrasitakibi.kayit import mahalleler
from demokrasitakibi.mahalle import mahalle_bul

TUZLA = mahalleler("istanbul-tuzla")


def test_tekil_mahalle():
    assert mahalle_bul("İlçemiz Aydınlı Mahallesi 181 parsel", TUZLA) == ["Aydınlı"]


def test_kisaltma_ve_parantez():
    assert mahalle_bul("Aydınlı (İçmeler) Mah. 6068 ada", TUZLA) == ["Aydınlı", "İçmeler"]


def test_siralama():
    m = mahalle_bul("Akfırat, Tepeören ve Orhanlı mahallelerinde", TUZLA)
    assert m == ["Akfırat", "Orhanlı", "Tepeören"]


def test_tesis_adi():
    assert mahalle_bul("Orhanlı sahili düzenlemesi", TUZLA) == ["Orhanlı"]


def test_tapu_kunyesi():
    assert mahalle_bul("Orhanlı 7747 Ada 6 Parselin Arsa Satışı", TUZLA) == ["Orhanlı"]
    assert mahalle_bul("Aydınlı 181 Parseldeki 9125 m2 hisse", TUZLA) == ["Aydınlı"]
    # "eski 154 yeni 1775 ada" künyesindeki "yeni" mahalle değildir
    assert mahalle_bul("Mirgün Mahallesi eski 154 yeni 1775 ada 74 parsel", ["Mirgün", "Yeni"]) == ["Mirgün"]


def test_mahalle_olarak_anilmayan_ad_sayilmaz():
    assert mahalle_bul("Fatih Sultan Mehmet Bulvarı ile Orta Doğu konferansı", TUZLA) == []


def test_bos_liste():
    assert mahalle_bul("Aydınlı Mahallesi", []) == []


ILCELER = {
    "istanbul-tuzla": (["Tuzla"], ["Aydınlı", "Fatih", "Cami"]),
    "istanbul-kadikoy": (["Kadıköy"], ["Caferağa", "Fikirtepe"]),
    "istanbul-eyupsultan": (["Eyüpsultan", "Eyüp"], ["Yeşilpınar", "Fatih"]),
    "istanbul-fatih": (["Fatih"], ["Balat"]),
}


def test_ilce_ve_mahalle():
    from demokrasitakibi.mahalle import ilce_mahalle_bul
    m = "Kadıköy İlçesi, Caferağa Mahallesi, 12 ada 3 parsel ile Tuzla, Aydınlı Mah. 5 parsel"
    assert ilce_mahalle_bul(m, ILCELER) == {"istanbul-kadikoy": ["Caferağa"], "istanbul-tuzla": ["Aydınlı"]}


def test_eski_ilce_adi_ve_mahalle_adi_ilce_sayilmaz():
    from demokrasitakibi.mahalle import ilce_mahalle_bul
    # "Fatih Mahallesi" Fatih ilçesini anmaz; Eyüp eski adıyla geçiyor
    m = "Eyüp İlçesi, Fatih Mahallesi ile Yeşilpınar Mahallesi sınırında"
    assert ilce_mahalle_bul(m, ILCELER) == {"istanbul-eyupsultan": ["Fatih", "Yeşilpınar"]}


def test_ayni_adli_mahalle_en_yakin_ilceye():
    from demokrasitakibi.mahalle import ilce_mahalle_bul
    m = ("Tuzla İlçesi, Cami Mahallesi, 1 parsel. " + "x " * 200 +
         "Eyüp İlçesi, Fatih Mahallesi, 2 parsel.")
    assert ilce_mahalle_bul(m, ILCELER) == {"istanbul-eyupsultan": ["Fatih"], "istanbul-tuzla": ["Cami"]}


def test_buyuksehir_karari_ilce_koduyla_yazilir(tmp_path):
    from demokrasitakibi.depo import Depo
    from demokrasitakibi.models import Karar
    d = Depo(tmp_path / "k.sqlite")
    k = Karar(belediye="istanbul-ibb", kaynak_id="1", mahalleler=["Caferağa"],
              ilce_mahalleler={"istanbul-kadikoy": ["Caferağa"]})
    d.kaydet(k)
    assert [x.id for x in d.mahalle_kararlari("istanbul-kadikoy", "Caferağa")] == [k.id]
    assert d.getir(k.id).ilce_mahalleler == {"istanbul-kadikoy": ["Caferağa"]}


def test_istanbul_mahalle_listeleri_dolu():
    from demokrasitakibi.kayit import ilceler
    il = ilceler("İstanbul")
    assert len(il) == 39 and all(len(m) >= 5 for _, m in il.values())
    assert "Eyüp" in il["istanbul-eyupsultan"][0]


def test_baska_yazimlar():
    assert mahalle_bul("Ümraniye İlçesi Y.Dudullu Mah. 18 pafta", mahalleler("istanbul-umraniye")) == ["Yukarı Dudullu"]
    assert mahalle_bul("A. Dudullu Mahallesi, 9 pafta", mahalleler("istanbul-umraniye")) == ["Aşağı Dudullu"]
    assert mahalle_bul("Esenler İlçesi, Nenehatun Mahallesi, 77 ada", mahalleler("istanbul-esenler")) == ["Nine Hatun"]
    assert mahalle_bul("F.Çakmak Mah. ve Oruç Reis Mahallesi", mahalleler("istanbul-esenler")) == ["Fevzi Çakmak", "Oruçreis"]
    assert mahalle_bul("Büyükçekmece İlçesi, Muratçeşme Mahallesi", mahalleler("istanbul-buyukcekmece")) == ["Murat Çeşme"]
    # Başka yazım yalnız resmî adı listede olan ilçede aranır
    assert mahalle_bul("Y.Dudullu Mahallesi", mahalleler("istanbul-tuzla")) == []


def test_komisyon_adi_mahalle_sayilmaz():
    assert mahalle_bul("Köyler ve Yeni Mahallelere Hizmet Komisyonu Raporu", ["Yeni"]) == []
    assert mahalle_bul("Cumhuriyet ve Yeni Mahallelerinde yol yapımı", ["Yeni", "Cumhuriyet"]) == ["Cumhuriyet", "Yeni"]


def test_uzun_mahalle_listesi_hizli_taranir():
    """İki sözcüklü adların uzun sıralaması eskiden taramayı saatlerce kilitliyordu."""
    import time
    adlar = [f"{a} {b}" for a in ("Ali", "Kemal", "Hasan", "Namık", "Mimar", "Emir") for b in ("Reis", "Paşa", "Kemal", "Sinan", "Sultan", "Bey")]
    bas = time.monotonic()
    assert mahalle_bul("sınırı olmayan mahallemiz (" + ", ".join(adlar) + ") onaylandı", adlar) == []
    assert len(mahalle_bul(", ".join(adlar[:10]) + " mahalleleri", adlar)) == 10
    assert mahalle_bul("Ali-Reis Mahallesi", ["Ali Reis"]) == mahalle_bul("Ali - Reis Mahallesi", ["Ali Reis"]) == ["Ali Reis"]
    assert time.monotonic() - bas < 5
