"""İzmir adaptörleri: kaynaktaki gerçek yazım biçimlerinden kısaltılmış örnekler, ağ kullanmadan."""
import json

from demokrasitakibi.adapters import ADAPTORLER
from demokrasitakibi.adapters import izmir_ilceler as I
from demokrasitakibi.adapters.innosa import InnosaAdaptor, karar_no, kayit_karari
from demokrasitakibi.adapters.izmir_bb import IzmirBBAdaptor
from demokrasitakibi.kayit import belediyeler, buyuksehir_kodu, ilceler, mahalleler
from demokrasitakibi.mahalle import mahalle_bul
from demokrasitakibi.models import Karar


def _bol(ad, metin, ay="2026-12-02", baslik="", kimlik="https://ornek.bel.tr/belge.pdf"):
    k = Karar(belediye=f"izmir-{ad.lower()}", kaynak_id=kimlik, baslik=baslik, kaynak_url=kimlik, ham={"ay": ay, "belge": baslik})
    return getattr(I, ad + "Adaptor")(k.belediye, {}).bol(k, metin)


def test_kayit_defteri():
    izm = {k: b for k, b in belediyeler().items() if b["il"] == "İzmir"}
    assert len(izm) == 31 and len(ilceler("İzmir")) == 30 and buyuksehir_kodu("İzmir") == "izmir-bb"
    for k, b in izm.items():
        assert b.get("yayimlamiyor") or b["durum"] == "bekliyor" or b["adaptor"] in ADAPTORLER, k
        assert b["tur"] == "büyükşehir" or mahalleler(k), k


def test_mahallelerin_kararlardaki_yazimlari():
    def bul(ilce, metin):
        return mahalle_bul(metin, mahalleler("izmir-" + ilce))
    assert bul("cigli", "Yeni Mahallesi 3 ada 5 parsel") == ["Yeni Mahalle"]
    assert bul("menemen", "85. Yıl Cumhuriyet Mahallesi") == ["85. Yıl Cumhuriyet"]
    assert bul("kemalpasa", "Yukarı Kızılca Mahallesi ile Sekiz Eylül Mahallesi") == ["8 Eylül", "Yukarıkızılca Merkez"]
    assert bul("bayrakli", "Orgeneral Nafiz Gürman Mahallesi") == ["Org. Nafiz Gürman"]


def test_usul_cumleleri_basliga_girmez():
    k = I.ilk_cumle("18.05.2026 Pazartesi Günü Saat: 17.00’ de yapılan 2026 Yılı Mayıs Ay’ı Toplantısı 1. Birleşiminde, meclisimize "
                    "havale olunan 18.05.2026 tarih, 24 sayılı Hukuk Komisyon Raporunda; \"Yelki Mahallesi 12 ada 3 parselin satışı "
                    "uygun görülmüştür.")
    assert k.startswith("Yelki Mahallesi 12 ada 3 parselin satışı")
    assert I.ilk_cumle("Gündem gereği okundu.") == "Gündem gereği okundu."   # geriye konu kalmıyorsa dokunulmaz


def test_kisa_basliga_konusu_eklenir():
    p, = _bol("Aliaga", "T.C.\nALİAĞA BELEDİYESİ\nMECLİS KARARI\n07.01.2020\nTAHSİS\nEMLAK MÜDÜRLÜĞÜ\nKATILANLAR\nA B\nKARAR\n"
                        "Yalı Mahallesi 478 ada 14 parselin okul yapılmak üzere tahsisine oybirliği ile karar verildi.\nKARAR ÖZETİ\nAynısı.",
              ay="", kimlik="https://www.aliaga.bel.tr/upload/dosyalar/meclis-karari-29.pdf")
    assert (p.karar_no, p.tarih) == (29, "2020-01-07")
    assert p.konu.startswith("TAHSİS: Yalı Mahallesi 478 ada 14 parselin") and "KATILANLAR" not in p.metin


def test_yili_tutmayan_ve_bilinmeyen_tarih():
    metin = "Karar No 5: Fevzipaşa Mahallesi 163 ada 4 parselin satışına oy birliğiyle karar verilmiştir.\n"
    p, = _bol("Foca", metin, ay="2026-03")
    assert p.tarih is None and p.ham["tarih_bilinmiyor"] and p.ham["ay"] == "2026-03"


def test_sondan_basa_belgede_numara_duzeltilir():
    ps = [Karar(belediye="x", kaynak_id=f"a#{n}", karar_no=n, metin="metin") for n in (55, 54, 53, 12, 51)]
    assert [p.karar_no for p in I.IzmirAdaptor._sira_duzelt(ps)] == [55, 54, 53, 52, 51]


def test_komsusuna_uymayan_numara():
    def dene(*nolar):
        return [p.karar_no for p in I._komsu_duzelt([Karar(belediye="x", kaynak_id=f"a#{n}", karar_no=n) for n in nolar])]
    assert dene(16, 96, 18, 19) == [16, 17, 18, 19]
    assert dene(2, 12, 13, 14) == [11, 12, 13, 14]
    assert dene(1, None, 2, 3) == [1, None, 2, 3]
    assert dene(35, 36, 37, 39) == [35, 36, 37, 39]


def test_bayrakli_evrak_tarihi_karar_sayilmaz():
    metin = ("Karar No\n1\n06.01.2025 DENETİM KOMİSYONUNA GİZLİ \nOYLA ÜYE SEÇİLMESİ\nDenetim Komisyonuna üye seçilmesi hk.\n"
             "OY BİRLİĞİ \nİLE KABUL \nEDİLDİ\n1 26.12.2024\n2\n06.01.2025 MÜDÜRLÜK KAPATILMASI VE BÜTÇE AKTARIMI\n"
             "Ulaşım Hizmetleri Müdürlüğünün kapatılması\nOY BİRLİĞİ İLE KABUL EDİLDİ\n2 03.01.2025\nSayfa 1/1")
    ps = _bol("Bayrakli", metin, ay="2025-01-06")
    assert [(p.karar_no, p.tarih, p.konu) for p in ps] == [
        (1, "2025-01-06", "DENETİM KOMİSYONUNA GİZLİ OYLA ÜYE SEÇİLMESİ"), (2, "2025-01-06", "MÜDÜRLÜK KAPATILMASI VE BÜTÇE AKTARIMI")]
    assert ps[0].metin.endswith("EDİLDİ") and ps[1].metin.endswith("EDİLDİ")


def test_dikili_tirnaktaki_konu():
    assert I.dikili_konu("Gündem gereği Temizlik İşleri Müdürlüğü'nün 29/07/2015 tarih 119 sayılı \"araçların kabulü ve "
                         "tescili\" hakkındaki yazısının görüşülmesine geçildi.") == "Araçların kabulü ve tescili"


def test_urla_basligi_okunamayan_belge():
    metin = ("Karar Tarihi : 05.01.2026\nKarar No :1\nKARAR 1: Birinci konunun kabulüne oybirliği ile karar verildi.\n"
             "Karar Tarihi : 05.01.2026\nKarar No :52\nKARAR 52: İkinci konunun kabulüne oybirliği ile karar verildi.\n"
             "Karar Tarihi : 05.01.2026\nKarar No :3\nKARAR 3: Üçüncü konunun kabulüne oybirliği ile karar verildi.")
    assert [(p.karar_no, p.tarih) for p in _bol("Urla", metin, ay="2026-01")] == [(n, "2026-01-05") for n in (1, 2, 3)]


def test_karsiyaka_sayfa_numarasi_karar_numarasi_degil():
    metin = ("02.09.2024 TARİHLİ BİRLEŞİM\n1-(EMLAK MÜDÜRLÜĞÜ-1) Bostanlı Mahallesi 5 parselin satışı hakkında önerge.\n"
             "OY BİRLİĞİ İLE KABUL EDİLDİ :97\n2-(EMLAK MÜDÜRLÜĞÜ-2) Aksoy Mahallesi 6 parselin satışı hakkında önerge.\n"
             "KOMİSYONLARINA HAVALE EDİLDİ:XX\n3\n3-(FEN İŞLERİ-3) Tuna Mahallesinde park yapılması hakkında önerge.\nOY BİRLİĞİ İLE KABUL EDİLDİ :98")
    ps = _bol("Karsiyaka", metin, ay="2024-09-02")
    assert [p.karar_no for p in ps] == [97, 98]
    assert ps[0].konu.startswith("Bostanlı Mahallesi 5 parselin satışı")


def test_selcuk_kase_karisan_baslik():
    metin = ("Sayfa 1\nMECLİS KARARI Muhalif\nKarar No : 2020-0105\nKarar Tarihi : 10/07/2020\nKonusu : İMAR PLANLARI\nKARARA KATILANLAR\n"
             "AD SOYAD\nKARAR\nSelçuk merkezinde imar planı revizyonuna yapılan itirazların reddi oybirliği ile kabul edildi.")
    p, = _bol("Selcuk", metin, ay="2020-07-10")
    assert (p.karar_no, p.tarih) == (105, "2020-07-10") and p.konu.startswith("İMAR PLANLARI: Selçuk merkezinde")


def test_tire_listesindeki_numara_ve_ozet():
    p, = _bol("Tire", "", ay="2024-05-06", baslik="2024/41 Yeni Mahalle 12 ada 3 parselin satışı")
    assert (p.karar_no, p.tarih, p.konu) == (41, "2024-05-06", "Yeni Mahalle 12 ada 3 parselin satışı")


def test_innosa_numara_ve_girilmemis_tarih():
    assert karar_no({"KararNoTumu": "73/2010"}) == (2010, 73)
    assert karar_no({"KararNoTumu": "2004/3-35"}) == (2004, 35)
    k = kayit_karari({"Id": 7.0, "KararNoTumu": "73/2010", "KararTarihi": "0001-01-01T00:00:00", "KonuAdi": "TAHSİS",
                      "TeklifinOzu": "", "KararinOzu": "Alsancak Mahallesi 5 parselin tahsisi"}, "izmir-konak", "https://ornek")
    assert k.tarih is None and k.ham["ay"] == "2010" and k.ham["tarih_bilinmiyor"] and k.konu.startswith("Alsancak")


def test_innosa_gun_ve_ay_sirasi():
    def adaptor(*gunler):
        a = InnosaAdaptor("izmir-konak", {"kaynak": "https://ornek/ebelediye"})
        a.getir = lambda u: {"Data": [{"Tarih": g} for g in gunler]}
        return a.gunler()
    assert adaptor("12/3/2026 12:00:00 AM", "1/25/2026 12:00:00 AM") == ["2026-12-03", "2026-01-25"]
    assert adaptor("3.12.2026 00:00:00") == ["2026-12-03"]


def test_buyuksehir_kaydi():
    a = IzmirBBAdaptor("izmir-bb", {})
    k = a.kayit({"KararId": 279, "KararTarihi": "/Date(946418400000)/", "KararNo": 275,
                 "KararOzet": "Alsancak semtindeki meydana ALTAY MEYDANI isminin verilmesi\r\n", "KararDetay": ""})
    assert (k.karar_no, k.tarih) == (275, "1999-12-29") and "ALTAY MEYDANI" in k.konu


def test_adresteki_bosluk_kodlanir(monkeypatch):
    a = I.FocaAdaptor("izmir-foca", {})
    monkeypatch.setattr(a, "belgeler", lambda: iter([("https://ornek.bel.tr/Meclis Kararları.pdf", "KararÃ\x96zeti", "2026-01")]))
    k, = a.kararlari_listele()
    assert k.kaynak_id == "https://ornek.bel.tr/Meclis%20Kararlar%C4%B1.pdf" and k.baslik == "KararÖzeti"
    json.dumps(k.ham)


def test_cizgi_bir_olarak_okunur():
    from demokrasitakibi.adapters.izmir_ilceler import cizgisiz
    assert cizgisiz("| Seyrek Mahallesi 106 ada | ve 107 ada | parselde |\n| | adet pano, 705 ada, 4 |\n| parsel") == \
        "Seyrek Mahallesi 106 ada 1 ve 107 ada 1 parselde\nadet pano, 705 ada, 4\nparsel"


def test_yanlis_okunan_numara_komsularindan_duzelir():
    from types import SimpleNamespace
    from demokrasitakibi.adapters.izmir_ilceler import _hane_duzelt

    def dene(*nolar):
        ps = [SimpleNamespace(karar_no=n) for n in nolar]
        _hane_duzelt(ps)
        return [p.karar_no for p in ps]
    assert dene(31, 32, 83, 85, 86, 87, 88) == [81, 82, 83, 85, 86, 87, 88]
    assert dene(9, 92, 93, 94, 95) == [91, 92, 93, 94, 95]
    assert dene(37, 38, 39, 40, 41, 42, 43, 74)[:7] == [37, 38, 39, 40, 41, 42, 43]


def test_ilgi_satiri_konu_olmaz():
    from demokrasitakibi.adapters.izmir_ilceler import ilk_cumle
    assert ilk_cumle("İlgi: Ali VELİ tarafından verilen 03.12.2021 tarih ve 36374 kayıtlı dilekçe. İlgi dilekçe ile; "
                     "Özdere Mahallesi 1546 ada 12 parseldeki belediye hissesinin satışı istenmektedir.") == \
        "Özdere Mahallesi 1546 ada 12 parseldeki belediye hissesinin satışı istenmektedir."


def test_gun_yalniz_toplanti_tarihinden_alinir():
    """Yalnız ayı bilinen belgede metindeki rastgele bir tarih kararın günü sayılmaz."""
    assert I.ayin_gunu(None, "2023-01", "01.01.2023 tarihinden geçerli olmak üzere tarifenin kabulüne") is None
    assert I.ayin_gunu(None, "2023-01", "Karar Tarihi: 05.01.2023 konu") == "2023-01-05"
    assert I.ayin_gunu(None, "2026-11", "02.11.2026 Pazartesi günü saat 18.00'de toplandı") == "2026-11-02"
    assert I.ayin_gunu(None, "2026-11", "II. Birleşimin 06.11.2026 Cuma günü saat 18.00'de yapılmasına") is None


def test_kinik_taramada_yanlis_okunan_gun():
    for yazi, gun in {"TOCAK 2026": "2026-01-07", "İSEYLUL 2026": "2026-09-15", "5S KASIM 2025": "2025-11-05"}.items():
        ay = gun[:7]
        p, = _bol("Kinik", "KINIK BELEDİYESİ MECLİS KARARI\nKARARIN ÖZÜ : Hibe araç kabulü yapılması\nKARAR NUMARASI : 1 / 12\n"
                  f"KARAR TARİHİ : {yazi}\nMEVCUT ÜYE SAYISI : 12 kişi SAYISI\nHibe edilen aracın kabulüne oybirliği ile karar verildi.", ay)
        assert (p.karar_no, p.tarih) == (12, gun)


def test_innosa_bozuk_isaretler():
    from demokrasitakibi.adapters.innosa import isaret_duzelt
    assert isaret_duzelt("Ba?kanlık önergesi ?A Projesi? 120 m? Meclis?in") == "Başkanlık önergesi \"A Projesi\" 120 m² Meclis'in"
    assert isaret_duzelt("Uygun mudur?") == "Uygun mudur?"


def test_torbali_konusu_onergenin_istegidir():
    I_ = I.TorbaliAdaptor._istem
    assert I_("Önerge 9- Başkanlığın bu husustaki 27.07.2016 tarihli sunuş yazısı orundu. Sunuş\nyazısında;\nPancar Mahallesi 12 ada 3 "
              "parselin satılması hususunda gereğini arz ederim.").startswith("Pancar Mahallesi 12 ada 3 parselin satılması")
    assert I_("Müzekkeresinde;\na)30.03.2021 tarihli ve 4631 numaralı dilekçe.\nTepeköy Mahallesinde bulunan 5 ada 6 parselin "
              "kamulaştırılması talep edilmiştir.").startswith("Tepeköy Mahallesinde bulunan 5 ada")
    assert I_("KOMİSYON RAPORU\nTetkik edilmek üzere Komisyonumuza havale edilen konular; incelenerek, Komisyonumuz görüşü aşağıda maddeler "
              "halinde belirtilerek karar verilmiştir. 14/02/2017 1-Belediyemiz Meclisinin 07.02.2017 tarih ve 27 sayılı kararı ile "
              "Komisyonumuza havale edilen; Pancar Mahallesi imar planı değişikliği uygun bulunmuştur.").startswith("Pancar Mahallesi imar planı")


def _bornova(kutu_no, baslik, dosya):
    metin = (f"T.C.\nİZMİR\nBORNOVA BELEDİYESİ\nKARARIN NOSU TARİHİ\n{kutu_no} 01.10.2026\nMECLİS KARARI\n"
             "TEKLİF KONUSU: Erzene Mahallesi 477 ada 391 parselin satışı.\nKomisyon raporu oybirliği ile kabul edildi.")
    p, = _bol("Bornova", metin, ay="2026-10-01", baslik=baslik, kimlik=f"https://api.bornova.bel.tr/{dosya}")
    return p


def test_bornova_kutudan_numara_tarih_ve_konu():
    p = _bornova(345, "345.10.26", "345.10.262105631071.pdf")
    assert (p.karar_no, p.tarih, p.konu) == (345, "2026-10-01", "Erzene Mahallesi 477 ada 391 parselin satışı")
    assert _bornova(845, "345.10.26", "345.10.26.pdf").karar_no == 345   # kutudaki numara yanlış okunmuş


def test_bornova_baska_kararin_belgesi_baglanmis():
    assert _bornova(345, "343.10.26", "345.10.2635214123.pdf").karar_no == 345


def test_torbali_yanlis_baglanan_dosya_alinmaz(monkeypatch):
    a = I.TorbaliAdaptor("izmir-torbali", {})
    monkeypatch.setattr(a, "_liste", lambda *_: [(f"https://x/assets/upload/{d}.pdf", "Nisan 2019 Kararları") for d in ("06_937-434_7190-434", "b")])
    assert [b[0] for b in a.belgeler()] == ["https://x/assets/upload/b.pdf"]


def test_bayrakli_tutanakta_toplu_oylama():
    metin = """IV. İHTİSAS KOMİSYON RAPORLARININ GÖRÜŞÜLMESİ
1- (EMLAK MÜDÜRLÜĞÜ-1) Ada Mahallesi, 10 ada, 1 parselin satışı hk.
PLAN VE BÜTÇE - HUKUK - KOMİSYONLARI ORTAK RAPORU
10 ada 1 parselin satışı uygundur.
2- (EMLAK MÜDÜRLÜĞÜ-2) Ova Mahallesi, 20 ada, 2 parselin tahsisi hk.
Ali Veli YILMAZ- Birlikte oylayalım.
BAŞKAN- 1 ve 2'yi komisyonlardan geldiği haliyle oylarınıza sunuyorum. Kabul edenler? Etmeyenler? Oy çokluğu ile kabul edilmiştir.
3- (EMLAK MÜDÜRLÜĞÜ-3) Kıyı Mahallesi, 30 ada, 3 parselin kiralanması hk.
BAŞKAN- 3 no’lu önergenin ilgili komisyonlara havalesini oylarınıza sunuyorum. Kabul edenler? Etmeyenler? Oy birliği ile kabul edilmiştir.
BAŞKAN- Oturuma yeniden başlıyoruz.
İMAR - HUKUK KOMİSYONLARI ORTAK RAPORU
Önerge İmar Komisyonunun 01.12.2026 tarihli toplantısında incelendi.
Kıyı Mahallesi, 30 ada, 3 parselin kiralanması uygundur.
BAŞKAN- Oylarınıza sunuyorum. Kabul edenler? Etmeyenler? Oy birliği ile kabul edilmiştir.
V. MAZERETLERİN GÖRÜŞÜLMESİ
BAŞKAN- Mazeretleri oylarınıza sunuyorum. Kabul edenler? Etmeyenler? Oy birliği ile kabul edilmiştir."""
    ps = _bol("Bayrakli", metin)
    assert [p.konu[:6] for p in ps] == ["Ada Ma", "Ova Ma", "Kıyı M"]
    assert "satışı uygundur" in ps[0].metin and "YILMAZ" not in ps[1].metin
    assert [p.metin.rsplit("\n", 1)[-1][:8] for p in ps] == ["Oy çoklu", "Oy çoklu", "Oy birli"]


def test_garip_harfler_duzelir():
    from demokrasitakibi.adapters.izmir_ilceler import garip_harf
    assert garip_harf("Beled\u0d74ye Mecl\u0d74s\u0d74") == "Belediye Meclisi"
    assert garip_harf("madde\u200bs\u09fb") == "maddesi"
    assert garip_harf("O\u0308ztu\u0308rk, Derneg\u0306ı\u0307, \u0422.C.") == "Öztürk, Derneği, T.C."
    assert garip_harf("Ğmar Komisyonu; BAĞ, dağ") == "İmar Komisyonu; BAĞ, dağ"


def test_metin_sonundaki_imza_karalamasi_atilir():
    karar = "Teklifin kabulüne oy birliği ile karar verildi."
    assert I.imza_at(karar + "\nAhmet ÖRNEK\nMeclis Başkanı\n~ kk J\\ Ali DENEME\nKâtip").strip() == karar
    liste = karar + "\nPlan ve Bütçe Komisyonu üyeleri:\n1- Ahmet ÖRNEK\n2- Ali DENEME"
    assert I.imza_at(liste) == liste


def test_atilan_ilk_sayi_basliga_geri_konur():
    metin = "On Üç İlde Büyükşehir Belediyesi Kurulması Hakkında Kanun kapsamında Kayadibi Mahallesinin imar planı"
    assert I.basi_tamamla(metin[6:], metin) == metin
    assert I.basi_tamamla("Sayılı Kanunun 25. maddesi gereğince", "Müzekkeresinde; 5393 Sayılı Kanunun 25. maddesi gereğince") \
        == "5393 sayılı Kanunun 25. maddesi gereğince"
    assert I.basi_tamamla("Park yapılması", "12 Park yapılması") == "Park yapılması"


def test_bornova_eski_yazinin_ve_ihtisas_komisyonunun_konusu():
    konu = I.BornovaAdaptor._konu
    assert konu("Özel Kalem Müdürlüğü'nün 28.11.2016 tarih ve 6531 sayılı yazıları Meclise hitaben okundu. Evka 3 Mahallesindeki "
                "merkeze Yağmur adının verilmesi hususunu arz ederim.").startswith("Evka 3 Mahallesindeki merkeze")
    assert konu("TEKLİF KONUSU: KOMİSYONLARIN GÜNDEMİNDE KALMASI İSTENEN DOSYALAR: 1- Kızılay Mahallesi 1 ada 2 parselin plan "
                "değişikliği talebi.\n").startswith("Komisyon gündeminde kalan dosyalar: Kızılay Mahallesi")


def test_balcova_gundemi():
    from demokrasitakibi.adapters import balcova
    numarali = ("<p>MAYIS AYI TOPLANTI GÜNDEMİ</p><p>Tarih : 05/05/2025</p><p>I- AÇILIŞ</p><p>VI- MÜDÜRLÜKLERDEN GELEN ÖNERGELERİN GÖRÜŞÜLMESİ</p>"
                "<p>1- Korutürk Mahallesi 1552 ada 1 parselin kiralanmasına ilişkin önergenin görüşülmesi.</p><p>2- 4688 sayılı Kanuna göre</p>"
                "<p>05.196 sayılı kararın görüşülmesi.</p><p>VII- KOMİSYONLARDAN GELEN RAPORLARIN GÖRÜŞÜLMESİ</p><p>1- İmar Komisyonundan gelen raporun görüşülmesi.</p>")
    liste = ("<p>AÇILIŞ</p><p>BAŞKANLIKTAN GELEN ÖNERGELERİN GÖRÜŞÜLMESİ</p><ol><li>2025 yılı Ek Bütçeye ilişkin önergenin görüşülmesi.</li>"
             "<li>Mahalle muhtarları ile imzalanacak protokol</li></ol><p>DİLEK VE TEMENNİLER</p>")
    veri = json.dumps({"data": [{"date": "2025-05-05T00:00:00.000Z", "content": numarali}, {"date": "2026-03-02T00:00:00.000Z", "content": liste}]})
    d = balcova.gundemler(lambda u: veri)
    assert [t["tarih"] for t in d] == ["2026-03-02", "2025-05-05"]
    assert [m["konu"] for m in d[0]["maddeler"]] == ["2025 yılı Ek Bütçe", "Mahalle muhtarları ile imzalanacak protokol"]
    a, b, c = d[1]["maddeler"]
    assert (a["konu"], a["mahalleler"]) == ("Korutürk Mahallesi 1552 ada 1 parselin kiralanması", ["Korutürk"])
    assert b["konu"] == "4688 sayılı Kanuna göre 05.196 sayılı kararın görüşülmesi"
    assert (c["tur"], c["birim"]) == ("rapor", "İmar Komisyonu")
