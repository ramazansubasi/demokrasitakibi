from demokrasitakibi.ozet.usul import usul_temizle


def test_usul_adlari_atilir():
    ozet = "Gül Sokağı'na 2. Etap parkı yapılacak (oy çokluğuyla)."
    for ek in ("Toplantıyı Ayşe Kara yönetti.", "Kararda divan kâtibi olarak Can Er'in imzası var.",
               "Kararı Meclis Başkanı Ayşe Kara ile kâtipler Can Er ve Ali Ak imzaladı.",
               "Ret oyu verenler: Can Er, Ali Ak ve Ayşe Kara.", "Karar, Ayşe Kara başkanlığındaki toplantıda alındı."):
        assert usul_temizle(f"{ozet} {ek}") == ozet
    assert usul_temizle("Belediye Başkanı Ayşe Kara başkanlığındaki mecliste, çöp ücreti 5 TL oldu.") == "Çöp ücreti 5 TL oldu."
    assert usul_temizle("Öneri, Ayşe Kara başkanlığındaki toplantıda komisyona gönderildi.") == "Öneri komisyona gönderildi."


def test_kararin_kendi_adlari_kalir():
    for ozet in ("Katip üyeliklere Can Er ve Ali Ak seçildi. Öneriyi Ayşe Kara verdi.",
                 "Protokol yapılacak. Protokolü Belediye Başkanı Ayşe Kara imzalayacak.",
                 "Meclisin 2 komisyonu kuruldu. İmar Komisyonu'na Can Er ve Ali Ak seçildi."):
        assert usul_temizle(ozet) == ozet
