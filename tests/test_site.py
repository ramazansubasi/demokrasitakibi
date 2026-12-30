import gzip
import json
from pathlib import Path

from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Belge, Karar
from demokrasitakibi.site import disa_aktar, karar_parcasi, kategori, oylama, slug


def test_slug():
    assert slug("Evliya Çelebi") == "evliya-celebi"
    assert slug("İçmeler") == "icmeler"
    assert slug("Şifa") == "sifa"


def test_kategori_ve_oylama():
    assert kategori({"baslik": "Parka isim verilmesi"}) == "İsim verme"
    assert kategori({"konu": "1/1000 ölçekli uygulama imar planı değişikliği"}) == "İmar"
    assert kategori({"konu": "Otopark ücret tarifesi"}) == "Ulaşım"
    assert kategori({"konu": "Meclis tatili"}) == "Kurumsal işleyiş"
    assert kategori({"konu": "Çeltik ekimi"}) == "Diğer"
    assert kategori({"konu": "Aydınlı Mah. 6070 Ada 2 Parsel - Tahsis"}) == "Taşınmaz"
    assert kategori({"konu": "2026 Mali Yılı Ücret Tarife Tekliflerinin Hazırlanması"}) == "Ücret tarifesi"
    assert kategori({"konu": "Kardeş Şehir (Zonguldak Kilimli Muslu Belediyesi)"}) == "Protokol ve işbirliği"
    assert kategori({"konu": "Halkla İlişkiler Müdürlüğü Görev ve Çalışma Yönetmeliği"}) == "Kurumsal işleyiş"
    # Yeni kurallar: kısaltmalı plan adları, şirketler, ruhsat, isim verme kalıpları
    assert kategori({"konu": "Kartal E-5 Kuzeyi 1/5000 Ölçekli NİP Değişikliği Hk."}) == "İmar"
    assert kategori({"konu": "Sultanbeyli İlçesi, Çatı Alanlarına Yönelik Plan Notu Değişikliği"}) == "İmar"
    assert kategori({"konu": "İSFALT Sermaye Artırımından Doğan Rüçhan Hakkı"}) == "Şirket ve iştirak"
    assert kategori({"konu": "İçkili Yer Bölge Krokisi/Büyükada"}) == "Ruhsat ve denetim"
    assert kategori({"konu": "Müslüm Şahin Adının Parka Verilmesi"}) == "İsim verme"
    assert kategori({"konu": "Gayrimenkul Kiraları"}) == "Taşınmaz"
    assert kategori({"konu": "Belediye Başkan Vekili Seçimi"}) == "Kurumsal işleyiş"
    # Komisyon adı konuyu yanıltmaz ("Plan ve Bütçe Komisyonu" → Bütçe değil)
    assert kategori({"konu": "Plan ve Bütçe Komisyonunun, Sokak Aydınlatma raporu"}) == "Ulaşım"
    # Başlık bilgi taşımıyorsa metindeki konu satırı kullanılır
    assert kategori({"baslik": "Adalar Belediye Meclisi kararı 2026/3",
                     "metin": "Karar No : 2026/03 ADALAR BELEDİYESİ MECLİS KARARI TEKLİF ÖZÜ_____ : Dolu -Boş Kadro Değişikliği "
                              "TEKLİF_____: Belediyemiz, imar ..."}) == "Kurumsal işleyiş"
    assert kategori({"baslik": "Meclis Kararı Alınması.",
                     "metin": "... yazısında; BAŞKANLIK MAKAMINA İstanbul Barosu ile Belediyemiz arasında protokol ..."}) == "Protokol ve işbirliği"
    assert kategori({"konu": "2025 MALİ YILI KESİN HESABI-08.05.2026-(58)"}) == "Bütçe"
    assert kategori({"konu": "Yangın tatbikatı", "metin": "oybirliği ile kabul edildi"}) == "Diğer"
    assert oylama("... teklifin kabulüne oybirliği ile karar verildi.") == "Oybirliği"
    assert oylama("OY ÇOKLUĞU ile kabul edildi") == "Oy çokluğu"
    assert oylama("") is None


def test_disa_aktar(tmp_path):
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2024-05-02", karar_no=12,
                      konu="Aydınlı Mahallesi park yapımı", metin="Aydınlı Mahallesi ... oybirliği ile",
                      mahalleler=["Aydınlı"], belgeler=[Belge(url="https://x/a.pdf")]))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="b", tarih="2026-01-10", konu="Bütçe",
                      mahalleler=["Aydınlı", "Şifa"]))
    depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="c", tarih="2025-01-01", mahalleler=["Bilinmez"]))
    depo.db.close()

    i = disa_aktar(db, tmp_path / "site")
    assert i["toplam_karar"] == 3 and i["mahalleli_karar"] == 2
    tuzla = next(x for x in i["ilceler"] if x["kod"] == "istanbul-tuzla")
    aydinli = next(m for m in tuzla["mahalleler"] if m["ad"] == "Aydınlı")
    assert (aydinli["sayi"], aydinli["ibb"], aydinli["ilk"], aydinli["son"]) == (2, 0, 2024, 2026)
    assert [x["slug"] for x in i["iller"]] == ["ankara", "istanbul", "izmir"]
    ist_ = next(x for x in i["iller"] if x["slug"] == "istanbul")
    assert sum(x["il"] == "istanbul" for x in i["ilceler"]) == 39 and sum(x["il"] == "ankara" for x in i["ilceler"]) == 25
    assert sum(x["il"] == "izmir" for x in i["ilceler"]) == 30
    ks = json.loads(gzip.decompress((tmp_path / "site/veri/mahalle/tuzla/aydinli.json.gz").read_bytes()))
    assert [k["tarih"] for k in ks] == ["2026-01-10", "2024-05-02"]
    assert ks[1]["kategori"] == "Park ve yeşil alan" and ks[1]["oylama"] == "Oybirliği"
    assert ks[1]["belgeler"] == ["https://x/a.pdf"]
    assert {m["ad"] for m in ks[0]["mahalleler"]} == {"Aydınlı", "Şifa"}
    assert ist_["en_cok"][0]["ad"] == "Aydınlı"
    # Mahalle grafiği yalnız eşleşenleri, tüm-havuz grafiği İBB kararı dahil hepsini sayar.
    assert sum(ist_["konular"].values()) == ist_["mahalleli"] == 2
    assert ist_["konular_tum"] == {"Park ve yeşil alan": 1, "Bütçe": 1, "Diğer": 1}
    # "Tüm ilçeler" ve "Tüm mahalleler" görünümleri için yıl yıl dosyalar
    assert ist_["sayi"] == 3 and list(ist_["yillar"]) == ["2026", "2025", "2024"]
    assert ist_["yillar"]["2024"] == {"Park ve yeşil alan": 1}
    # İl / İlçe meclisi süzgeci için yalnız il (İBB) kararlarının yıllık sayıları
    assert ist_["yillar_il"] == {"2025": {"Diğer": 1}}
    assert (tuzla["sayi"], list(tuzla["yillar"])) == (2, ["2026", "2024"])
    ist = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/istanbul/2025.json.gz").read_bytes()))
    assert [k["belediye"] for k in ist] == ["istanbul-ibb"]
    tz = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/tuzla/2024.json.gz").read_bytes()))
    assert tz[0]["mahalleler"] == [{"ilce": "Tuzla", "ad": "Aydınlı"}]
    assert tz[0]["ilce_geneli"] is False
    # Sağ sütundaki ilçe kutusu için: kaynak sayfası, ilçe geneli / İBB / özetli sayıları
    assert tuzla["kaynak"].startswith("http") and "api" not in tuzla["kaynak"]
    assert (tuzla["ilce_geneli"], tuzla["ibb"], tuzla["ozetli"]) == (0, 0, 0)
    assert ist_["bb"] == {"kod": "istanbul-ibb", "ad": "İstanbul Büyükşehir Belediyesi", "kisa": "İBB",
                          "kaynak": "https://www.ibb.istanbul"}


def test_ilce_geneli(tmp_path):
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2024-05-02", konu="Encümen üye seçimi"))
    depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="b", tarih="2024-06-01", konu="İBB bütçesi"))
    depo.db.close()
    disa_aktar(db, tmp_path / "site")
    tz = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/tuzla/2024.json.gz").read_bytes()))
    assert [k["ilce_geneli"] for k in tz] == [True]
    ist = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/istanbul/2024.json.gz").read_bytes()))
    assert "ilce_geneli" not in next(k for k in ist if k["belediye"] == "istanbul-ibb")


def test_kapsam_ibb_ve_uzun_metin(tmp_path):
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="c", tarih="2025-03-01", konu="Park",
                      metin="x" * 5000, mahalleler=[]))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="d", konu="Tarihsiz karar"))
    depo.db.close()
    db2 = __import__("sqlite3").connect(db)  # İBB kararını Tuzla'nın mahallesine bağla
    kid = db2.execute("SELECT id FROM karar WHERE belediye='istanbul-ibb'").fetchone()[0]
    db2.execute("INSERT INTO karar_mahalle VALUES (?, 'istanbul-tuzla', 'Aydınlı')", (kid,))
    db2.commit()
    db2.close()
    i = disa_aktar(db, tmp_path / "site")
    tuzla = next(x for x in i["ilceler"] if x["kod"] == "istanbul-tuzla")
    assert tuzla["sayi"] == 2 and set(tuzla["yillar"]) == {"2025", "tarihsiz"}
    assert tuzla["yillar_il"] == {"2025": {"Park ve yeşil alan": 1}}
    # Listelerde resmî metin yok; karar bir kez, metniyle veri/karar/<parça>.json'da
    ks = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/tuzla/2025.json.gz").read_bytes()))
    m = json.loads(gzip.decompress((tmp_path / "site/veri/mahalle/tuzla/aydinli.json.gz").read_bytes()))
    assert "metin" not in ks[0] and "metin" not in m[0] and m[0]["id"] == kid
    p = json.loads(gzip.decompress((tmp_path / f"site/veri/karar/{karar_parcasi(kid)}.json.gz").read_bytes()))
    assert len(p[kid]["metin"]) == 5000 and not p[kid]["metin_kisaltildi"]
    assert p[kid]["mahalleler"] == [{"ilce": "Tuzla", "ad": "Aydınlı"}]
    # Her karar tam bir parçada
    hepsi = {}
    for f in (tmp_path / "site/veri/karar").glob("*.json.gz"):
        hepsi.update(json.loads(gzip.decompress(f.read_bytes())))
    assert len(hepsi) == 2


def test_karar_parcasi():
    assert karar_parcasi("istanbul-tuzla:deb01cb278ee") == "deb"
    assert karar_parcasi("garip-kimlik") == "_"


def test_bos_havuz(tmp_path):
    i = disa_aktar(tmp_path / "yok.sqlite", tmp_path / "site")
    assert i["toplam_karar"] == 0 and (tmp_path / "site/veri/index.json").exists()
    assert all(x["sayi"] == 0 and x["konular_tum"] == {} for x in i["iller"])


def test_konum_ve_diger_kararlar(tmp_path):
    from demokrasitakibi import konum
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="a", tarih="2026-04-16", mahalleler=[],
                      konu="Tuzla İlçesi, Mimar Sinan Mahallesi, 8068 Ada 1 Parsele İlişkin UİP Değişikliği"))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="b", tarih="2025-11-06",
                      konu="Mimar Sinan Mahallesi 8068 ada 1 parsel plan teklifi", mahalleler=["Mimar Sinan"]))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="c", tarih="2024-01-01",
                      konu="Kömürcü Sokak Parkı'nın isminin değiştirilmesi", mahalleler=["Aydınlı"]))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="d", tarih="2024-02-01", konu="49 isimsiz yola isim",
                      mahalleler=["Aydınlı"]))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="e", tarih="2024-03-01", konu="9999 ada 5 parsel satışı"))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="f", tarih="2026-11-02", konu="Hukuk Komisyonu üye seçimi",
                      metin="K A R A R : Üyeliklerine; 1- Duygu KESKİN, 2- Eski ÜYE’nin seçilmeleri, 8’inci seçim dönemi"))
    depo.db.close()
    kon = tmp_path / "konum"
    konum.yaz("istanbul-tuzla", {**konum.bos(),
                                 "parsel": {"8068/1": {"m": "Aydınlı", "a": "118,00", "n": "Arsa", "g": [[[29.36, 40.83]]]},
                                            "9999/5": {"yok": "2026-12-16"}},
                                 "yer": {"Kömürcü Sokak Parkı": {"g": [[[29.3, 40.8]]], "c": [29.3, 40.8]}},
                                 "mahalle": {"Aydınlı": {"g": [[[29.1, 40.1]]]}}}, kon)
    (kon / "tkgm-mahalle.json").write_text('{"ilceler": {"istanbul-tuzla": {"Aydınlı": 166661}}}', "utf-8")
    i = disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "bos", konum_tohumu=kon)
    k = json.loads((tmp_path / "site/veri/konum/tuzla.json").read_text("utf-8"))
    p = k["p"]["8068/1"]
    assert p["m"] == "Aydınlı" and p["g"] and "k" not in p
    assert "9999/5" not in k["p"]  # geometrisi yok
    assert list(k["y"]) == ["Kömürcü Sokak Parkı"] and list(k["m"]) == ["Aydınlı"]
    ks = {r["konu"][:12]: r for r in json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/tuzla/2024.json.gz").read_bytes()))}
    assert ks["Kömürcü Soka"]["konum"] == {"y": "tuzla:Kömürcü Sokak Parkı"}
    assert ks["49 isimsiz y"]["konum"] == {"m": ["tuzla:Aydınlı"]}
    assert "konum" not in ks["9999 ada 5 p"]
    assert ks["9999 ada 5 p"]["parsel"] == ["9999/5"]  # geometrisi yok ama TKGM sorgu bağlantısında yazılır
    assert "parsel" not in ks["Kömürcü Soka"]
    assert "tkgm" not in ks["9999 ada 5 p"]
    ibb = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/istanbul/2026.json.gz").read_bytes()))
    r = next(r for r in ibb if r["belediye"] == "istanbul-ibb")
    assert r["konum"] == {"p": ["tuzla:8068/1"]}
    # Karar "Mimar Sinan" diyor; parselin bilinen tapu mahallesi Aydınlı'nın numarası kullanılır
    assert (r["parsel"], r["tkgm"]) == (["8068/1"], [166661])
    # İlgili kararlar: aynı parseldeki ilçe kararı
    assert [x[1] for x in r["ilgili"]] == ["p"]
    tam = json.loads(gzip.decompress((tmp_path / f"site/veri/karar/{karar_parcasi(r['id'])}.json.gz").read_bytes()))[r["id"]]
    assert tam["ilgili"][0][2] == "2025-11-06"
    # Üye seçimi: listedeki ad (evlilikle eklenen soyadıyla), listede olmayan üye adıyla
    secim = next(r for r in ibb if r["konu"].startswith("Hukuk"))
    assert secim["uyeler"] == ["Duygu Keskin Sabu", "Eski Üye"]
    assert list(i["uyeler"]["istanbul-tuzla"]["foto"]) == ["Duygu Keskin Sabu"]


def test_ilgili_kararlar_atif(tmp_path):
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2025-11-06", karar_no=181,
                      konu="Plan teklifi"))
    depo.kaydet(Karar(belediye="istanbul-catalca", kaynak_id="b", tarih="2025-10-09", karar_no=100, konu="Bütçe"))
    depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="c", tarih="2026-04-16", karar_no=417, konu="UİP onayı",
                      metin="Tuzla Belediye Meclisinin 06.11.2025 tarih ve 181 sayılı kararı ile uygun görülen ... "
                            "Sultanbeyli Belediye Meclisinin 09/10/2025 tarih ve 2025/100 sayılı kararı ..."))
    depo.db.close()
    disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "x", konum_tohumu=tmp_path / "y")
    ks = {r["belediye"]: r for f in ("2025", "2026")
          for r in json.loads(gzip.decompress((tmp_path / f"site/veri/kapsam/istanbul/{f}.json.gz").read_bytes()))}
    assert [x[:2] for x in ks["istanbul-ibb"]["ilgili"]] == [[ks["istanbul-tuzla"]["id"], "a"]]
    assert [x[:2] for x in ks["istanbul-tuzla"]["ilgili"]] == [[ks["istanbul-ibb"]["id"], "d"]]
    # Sultanbeyli'nin kararı havuzda yok: aynı gün aynı sayılı Çatalca kararı bağlanmaz
    assert "ilgili" not in ks["istanbul-catalca"]


def test_adres_yaz(tmp_path):
    from datetime import date

    from demokrasitakibi.adres import adres_yaz, adresi_duzelt

    assert adresi_duzelt("nekarar.com") == "https://nekarar.com/"
    assert adresi_duzelt("https://ramazansubasi.github.io/demokrasitakibi") == \
        "https://ramazansubasi.github.io/demokrasitakibi/"
    kaynak = Path(__file__).resolve().parents[1] / "site" / "index.html"
    (tmp_path / "index.html").write_text(kaynak.read_text(encoding="utf-8"), encoding="utf-8")
    for _ in range(2):  # iki kez çalışınca etiketler çoğalmamalı
        adres_yaz(tmp_path, "ornek.com", bugun=date(2026, 12, 16))
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert '<meta property="og:image" content="https://ornek.com/apple-touch-icon.png">' in html
    assert html.count('property="og:url"') == 1 and 'content="https://ornek.com/"' in html
    assert html.count('rel="canonical"') == 1
    assert "github.io" not in html
    assert "Sitemap: https://ornek.com/sitemap.xml" in (tmp_path / "robots.txt").read_text()
    assert "<loc>https://ornek.com/</loc>" in (tmp_path / "sitemap.xml").read_text()


def test_tapu_mahallesi_parselin_konumundan(tmp_path):
    """Tuzla 2026/153: "Merkez Mahallesi 9308 Ada 1 Parsel" — Merkez tapu mahallesi, bugün Postane."""
    from demokrasitakibi import konum
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2026-11-05", konu="Protokol Yapma Yetkisi",
                      metin="İlçemiz Merkez Mahallesi 9308 Ada 1 Parsel üzerinde kapalı pazar yeri yapılması"))
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="b", tarih="2026-11-06", konu="7777 ada 1 parsel satışı"))
    depo.db.close()
    kare = lambda x, y, d: [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]
    kon = tmp_path / "konum"
    konum.yaz("istanbul-tuzla", {**konum.bos(),
                                 "parsel": {"9308/1": {"m": "Merkez", "g": kare(29.301, 40.811, .001)},
                                            "7777/1": {"m": "Merkez", "g": kare(29.9, 40.9, .001)}},
                                 "mahalle": {"Postane": {"g": kare(29.3, 40.8, .02)},
                                             "Cami": {"g": kare(29.4, 40.8, .02)}}}, kon)
    disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "bos", konum_tohumu=kon)
    ks = {r["konu"][:8]: r for r in json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/tuzla/2026.json.gz").read_bytes()))}
    assert ks["Protokol"]["ilce_geneli"] is False
    assert ks["Protokol"]["mahalleler"] == [{"ilce": "Tuzla", "ad": "Postane"}]
    assert (tmp_path / "site/veri/mahalle/tuzla/postane.json.gz").exists()
    assert ks["7777 ada"]["ilce_geneli"] is True  # parsel hiçbir mahalle sınırına düşmüyor


def test_konum_ihtiyaci_eslesmeyen_parselli_karar_ilcenin_mahalleleri():
    from demokrasitakibi import konum
    from demokrasitakibi.kayit import mahalleler
    k = {"id": "x", "belediye": "istanbul-tuzla", "tarih": "2026-11-05", "konu": "Merkez Mahallesi 9308 ada 1 parsel"}
    ih = konum.ihtiyaclar([k], {})["istanbul-tuzla"]
    assert set(ih["mahalle"]) == set(mahalleler("istanbul-tuzla"))


def test_cok_mahalleli_karar_butun_sinirlari_gosterir(tmp_path):
    from demokrasitakibi import konum
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    for kid, ms, konu in (("a", ["Ağaçlı", "Odayeri"], "Kırsal yerleşik alan"), ("b", ["Ağaçlı", "Akpınar"], "Yol çalışması"),
                          ("c", ["Odayeri"], "Odayeri Mahallesi 5 ada 1 parsel satışı")):
        depo.kaydet(Karar(belediye="istanbul-eyupsultan", kaynak_id=kid, tarih="2026-12-17", konu=konu, mahalleler=ms))
    depo.db.close()
    kare = {"g": [[[28.8, 41.2], [28.9, 41.2], [28.9, 41.3], [28.8, 41.2]]]}
    kon = tmp_path / "konum"
    konum.yaz("istanbul-eyupsultan", {**konum.bos(), "mahalle": {"Ağaçlı": kare, "Odayeri": kare, "Akpınar": {"yok": "2026-12-23"}}}, kon)
    disa_aktar(db, tmp_path / "site", konum_onbellegi=tmp_path / "bos", konum_tohumu=kon)
    ks = {r["konu"]: r for r in json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/eyupsultan/2026.json.gz").read_bytes()))}
    assert ks["Kırsal yerleşik alan"]["konum"] == {"m": ["eyupsultan:Ağaçlı", "eyupsultan:Odayeri"]}
    assert "konum" not in ks["Yol çalışması"]          # sınırlardan biri bilinmiyor: eksik harita gösterilmez
    assert ks["Odayeri Mahallesi 5 ada 1 parsel satışı"]["konum"] == {"m": ["eyupsultan:Odayeri"]}  # parsel bulunamadı


def test_ankara_ayri_il(tmp_path):
    """Her ilin kararları, büyükşehri ve konuları kendi kapsamında; günü bilinmeyen karar ayıyla gösterilir."""
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2024-05-02", konu="Bütçe", mahalleler=["Aydınlı"]))
    depo.kaydet(Karar(belediye="ankara-abb", kaynak_id="b", tarih="2024-06-01", konu="Park yapımı",
                      ilce_mahalleler={"ankara-cankaya": ["Kızılay"]}))
    depo.kaydet(Karar(belediye="ankara-bala", kaynak_id="c", konu="Araç alımı", ham={"ay": "2023-02", "tarih_bilinmiyor": True}))
    depo.db.close()
    i = disa_aktar(db, tmp_path / "site")
    ank, ist, izm = i["iller"]
    assert izm["bb"]["kod"] == "izmir-bb" and izm["sayi"] == 0
    assert (ank["sayi"], ank["mahalleli"], ist["sayi"]) == (2, 1, 1)
    assert ank["bb"]["kod"] == "ankara-abb" and ank["bb"]["kisa"] == "ABB"
    assert ank["yillar_il"] == {"2024": {"Park ve yeşil alan": 1}} and list(ank["yillar"]) == ["2024", "2023"]
    bala = json.loads(gzip.decompress((tmp_path / "site/veri/kapsam/bala/2023.json.gz").read_bytes()))
    assert (bala[0]["tarih"], bala[0]["donem"]) == (None, "2023-02")
    cankaya = next(x for x in i["ilceler"] if x["slug"] == "cankaya")
    assert (cankaya["il"], cankaya["sayi"], cankaya["ibb"]) == ("ankara", 1, 1)
