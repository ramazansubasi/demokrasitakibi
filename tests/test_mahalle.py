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


def test_mahalle_olarak_anilmayan_ad_sayilmaz():
    assert mahalle_bul("Fatih Sultan Mehmet Bulvarı ile Orta Doğu konferansı", TUZLA) == []


def test_bos_liste():
    assert mahalle_bul("Aydınlı Mahallesi", []) == []
