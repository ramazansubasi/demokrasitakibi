import pymupdf as fitz

from demokrasitakibi import http
from demokrasitakibi.adapters.base import Adaptor
from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Belge, Karar
from demokrasitakibi.topla import topla


def pdf(metin: str) -> bytes:
    doc = fitz.open()
    doc.new_page().insert_text((50, 72), metin, fontname="helv")
    return doc.tobytes()


class Sahte(Adaptor):
    def kararlari_listele(self):
        yield Karar(belediye=self.belediye, kaynak_id="k1", baslik="Karar 1",
                    belgeler=[Belge(url="https://ornek/k1.pdf")])


def test_uctan_uca(tmp_path, monkeypatch):
    # Yerleşik Helvetica Türkçe harf basamadığı için ASCII metin; normalleştirme ayrıca test ediliyor.
    monkeypatch.setattr(http, "get", lambda url: pdf("Orhanli Mahallesi ve Aydinli Mahallesi sinirinda park"))
    monkeypatch.setattr("demokrasitakibi.topla.mahalleler", lambda b: ["Orhanli", "Aydinli"])
    depo = Depo(tmp_path / "db.sqlite")
    s = topla("istanbul-tuzla", depo, onbellek=tmp_path / "c", adaptor=Sahte("istanbul-tuzla", getir=lambda u: None))
    assert s == {"yeni": 1, "atlandi": 0, "hata": 0}
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="k1").id)
    assert "Orhanli Mahallesi" in k.metin
    assert k.mahalleler == ["Aydinli", "Orhanli"]
    assert [x.kaynak_id for x in depo.mahalle_kararlari("istanbul-tuzla", "Orhanli")] == ["k1"]
    # ikinci çalıştırmada aynı karar atlanır
    s2 = topla("istanbul-tuzla", depo, onbellek=tmp_path / "c", adaptor=Sahte("istanbul-tuzla", getir=lambda u: None))
    assert s2 == {"yeni": 0, "atlandi": 1, "hata": 0}


def test_metinden_konu_tarih_no():
    from demokrasitakibi.metin import karar_no_bul, konu_bul, tarih_bul, tarih_cevir
    t = "T.C. TUZLA BELEDİYE BAŞKANLIĞI MECLİS KARARI KARAR TARİHİ 09.10.2026 KARAR NO 136 KARAR KONUSU “Bütçe Tasarısı (2027-2029)” BELEDİYE MECLİSİ"
    assert (tarih_bul(t), karar_no_bul(t), konu_bul(t)) == ("2026-10-09", 136, "Bütçe Tasarısı (2027-2029)")
    b = "Karar Tarihi 05.01.2026 MECLİS KARARI Karar No 2026 / 1 KONU : Denetim Komisyonunun oluşturulması. TEKLİF : Yazı"
    assert (tarih_bul(b), karar_no_bul(b), konu_bul(b)) == ("2026-01-05", 1, "Denetim Komisyonunun oluşturulması.")
    # Tuzla 2021-2024 biçimi: noktalı boşluklar ve "KARARIN KONUSU"
    e = "TUZLA BELEDİYE BAŞKANLIĞI MECLİS KARARI KARAR TARİHİ ...07.09.2023.... KARAR NO ....084... KARARIN KONUSU “Ek Ödenek” Belediye"
    assert (tarih_bul(e), karar_no_bul(e), konu_bul(e)) == ("2023-09-07", 84, "Ek Ödenek")
    f = "KARAR NO ....84... KARARIN KONUSU 2022 Yılı Performans Programı Belediye meclisini teşkil eden zevat"
    assert konu_bul(f) == "2022 Yılı Performans Programı"
    assert tarih_cevir("5 Kasım 2026") == "2026-11-05"


class Sirali(Adaptor):
    yeniden_eskiye = True

    def __init__(self, *a, n=0, **kw):
        super().__init__(*a, **kw)
        self.n = n
        self.okunan = 0

    def kararlari_listele(self):
        for i in range(self.n, 0, -1):
            self.okunan += 1
            yield Karar(belediye=self.belediye, kaynak_id=f"k{i}", metin=f"karar {i}")


def test_bilinen_kararlarda_erken_durma(tmp_path, monkeypatch):
    monkeypatch.setattr("demokrasitakibi.topla.ARDISIK_BILINEN", 3)
    depo = Depo(tmp_path / "db.sqlite")
    yap = lambda n, **kw: Sirali("istanbul-tuzla", getir=lambda u: None, n=n)
    assert topla("istanbul-tuzla", depo, adaptor=yap(10))["yeni"] == 10
    a = yap(12)
    s = topla("istanbul-tuzla", depo, adaptor=a)
    assert s["yeni"] == 2 and a.okunan == 5       # 2 yeni + 3 bilinen, sonra durur
    a = yap(12)
    s = topla("istanbul-tuzla", depo, adaptor=a, tam=True)
    assert s["yeni"] == 0 and a.okunan == 12      # --tam: sonuna kadar tarar


def test_yarida_kalan_ilk_toplama_devam_eder(tmp_path, monkeypatch):
    monkeypatch.setattr("demokrasitakibi.topla.ARDISIK_BILINEN", 3)
    depo = Depo(tmp_path / "db.sqlite")
    yap = lambda n: Sirali("istanbul-tuzla", getir=lambda u: None, n=n)
    assert topla("istanbul-tuzla", depo, adaptor=yap(10), sinir=6)["yeni"] == 6  # ilk toplama kesildi
    a = yap(10)
    s = topla("istanbul-tuzla", depo, adaptor=a)
    assert s["yeni"] == 4 and a.okunan == 10      # bilinenlerde durmadı, en eskiye kadar gitti
    a = yap(11)
    assert topla("istanbul-tuzla", depo, adaptor=a)["yeni"] == 1 and a.okunan == 4  # artık erken durur


def test_eslestir_eski_kararlari_gunceller(tmp_path):
    import sqlite3
    from demokrasitakibi.topla import eslestir
    yol = tmp_path / "k.sqlite"
    # Eski şema: karar_mahalle birincil anahtarında belediye yoktu
    eski = sqlite3.connect(yol)
    eski.execute("CREATE TABLE karar_mahalle (karar_id TEXT, belediye TEXT, mahalle TEXT, PRIMARY KEY (karar_id, mahalle))")
    eski.commit()
    eski.close()
    d = Depo(yol)
    d.kaydet(Karar(belediye="istanbul-ibb", kaynak_id="1",
                   metin="Kadıköy İlçesi, Caferağa Mahallesi ile Tuzla, Aydınlı Mah. arasında"))
    assert eslestir(d) == 1
    assert eslestir(d) == 0  # liste değişmedi
    k = d.getir(Karar(belediye="istanbul-ibb", kaynak_id="1").id)
    assert k.ilce_mahalleler == {"istanbul-kadikoy": ["Caferağa"], "istanbul-tuzla": ["Aydınlı"]}
    assert len(d.mahalle_kararlari("istanbul-tuzla", "Aydınlı")) == 1


def test_sure_dolunca_durur_ve_sonra_devam_eder(tmp_path, monkeypatch):
    monkeypatch.setattr("demokrasitakibi.topla.ARDISIK_BILINEN", 3)
    saat = iter(range(0, 1000, 10))  # her okumada 10 sn ilerler
    monkeypatch.setattr("demokrasitakibi.topla.time.monotonic", lambda: next(saat))
    depo = Depo(tmp_path / "db.sqlite")
    yap = lambda n: Sirali("istanbul-tuzla", getir=lambda u: None, n=n)
    s = topla("istanbul-tuzla", depo, adaptor=yap(10), sure=35)
    assert s["sure_doldu"] and 0 < s["yeni"] < 10
    assert depo.ayar("sonuna_kadar_tarandi:istanbul-tuzla") is None  # tamamlanmış sayılmaz
    topla("istanbul-tuzla", depo, adaptor=yap(10))  # süre sınırı yok: kalanlar alınır
    assert len(list(depo.kararlar())) == 10


def test_toplu_calistirmada_eksik_kaynaklar_one_alinir(tmp_path):
    from demokrasitakibi.topla import siralama
    depo = Depo(tmp_path / "db.sqlite")
    for i in range(3):
        depo.kaydet(Karar(belediye="istanbul-ibb", kaynak_id=str(i), metin="x"))
    depo.kaydet(Karar(belediye="istanbul-adalar", kaynak_id="1", metin="x"))
    depo.ayarla("sonuna_kadar_tarandi:istanbul-ibb", "2026-12-04")
    assert siralama(["istanbul-ibb", "istanbul-adalar", "istanbul-tuzla"], depo) == \
        ["istanbul-ibb", "istanbul-tuzla", "istanbul-adalar"]


def test_tohum_ice_aktarma(tmp_path):
    import gzip
    import json
    from demokrasitakibi.tohum import ice_aktar
    yol = tmp_path / "istanbul-tuzla.json.gz"
    kayitlar = [{"kaynak_id": "abc", "baslik": "Meclis Kararları 09.10.2026-130", "tarih": "2026-10-09", "karar_no": 130,
                 "konu": "", "metin": "KARAR KONUSU “Park Yapımı” Aydınlı Mahallesi sınırında park yapılması",
                 "belgeler": [{"url": "https://ornek/a.pdf", "dosya_adi": "a.pdf"}]}]
    with gzip.open(yol, "wt", encoding="utf-8") as f:
        json.dump(kayitlar, f)
    depo = Depo(tmp_path / "db.sqlite")
    assert ice_aktar(depo, yol) == {"yeni": 1, "atlandi": 0}
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}
    # adaptörün aynı kayıt için ürettiği kimlikle aynı: sonradan yinelenmez
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="abc").id)
    assert k.konu == "Park Yapımı" and k.karar_no == 130
    assert "Aydınlı" in k.mahalleler


def test_tuzla_tohumu_okunur():
    from pathlib import Path
    from demokrasitakibi.tohum import _oku
    d = _oku(Path(__file__).parent.parent / "tohum" / "istanbul-tuzla.json.gz")
    assert len(d) >= 600 and all(r["kaynak_id"] for r in d)


def test_tohum_duzeltme_havuzdakinin_ustune_yazar(tmp_path):
    import gzip
    import json
    from demokrasitakibi.tohum import ice_aktar
    yol = tmp_path / "istanbul-tuzla.json.gz"
    depo = Depo(tmp_path / "db.sqlite")

    def yaz(kayit):
        with gzip.open(yol, "wt", encoding="utf-8") as f:
            json.dump([kayit], f)

    yaz({"kaynak_id": "x", "tarih": "2025-10-10", "karar_no": 169, "metin": "KARAR NO 169 bütçe"})
    ice_aktar(depo, yol)
    # düzeltme işareti yoksa havuzdaki kayda dokunulmaz
    yaz({"kaynak_id": "x", "tarih": "2025-11-03", "karar_no": 170, "metin": "KARAR NO 170 komisyon adı"})
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}
    yaz({"kaynak_id": "x", "tarih": "2025-11-03", "karar_no": 170, "metin": "KARAR NO 170 komisyon adı",
         "duzeltme": True})
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 0, "duzeltildi": 1}
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="x").id)
    assert k.karar_no == 170 and k.tarih == "2025-11-03" and "komisyon" in k.metin
    # aynı düzeltme ikinci kez uygulanmaz
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}
    # yalnız başlığı ve konusu düzeltilen kayıtta özet kalır
    k.halk_ozeti = "Komisyonun adı değişti."
    depo.kaydet(k)
    yaz({"kaynak_id": "x", "tarih": "2025-11-03", "karar_no": 170, "metin": "KARAR NO 170 komisyon adı",
         "baslik": "Yeni başlık", "konu": "Yeni konu", "duzeltme": True})
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 0, "basligi_duzeltildi": 1}
    k = depo.getir(k.id)
    assert (k.baslik, k.konu, k.halk_ozeti) == ("Yeni başlık", "Yeni konu", "Komisyonun adı değişti.")
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}


def test_tohum_tarih_duzeltme_yalniz_tarihi_yazar(tmp_path):
    import gzip
    import json
    from demokrasitakibi.tohum import ice_aktar
    yol = tmp_path / "istanbul-tuzla.json.gz"
    depo = Depo(tmp_path / "db.sqlite")
    kayit = {"kaynak_id": "x", "baslik": "Karar 1.07.2018-66", "tarih": "2018-07-01", "karar_no": 66, "metin": "bütçe"}

    def yaz(**ek):
        with gzip.open(yol, "wt", encoding="utf-8") as f:
            json.dump([{**kayit, **ek}], f)

    yaz()
    ice_aktar(depo, yol)
    k = depo.getir(Karar(belediye="istanbul-tuzla", kaynak_id="x").id)
    k.halk_ozeti = "Bütçe kabul edildi."
    depo.kaydet(k)
    yaz(baslik="Karar 6.07.2018-66", tarih="2018-07-06", tarih_duzeltme=True)
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 0, "tarihi_duzeltildi": 1}
    k = depo.getir(k.id)
    assert (k.tarih, k.baslik, k.halk_ozeti) == ("2018-07-06", "Karar 6.07.2018-66", "Bütçe kabul edildi.")
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}


def test_arnavutkoy_tohumunda_tarih_metinle_ayni():
    """Belediyenin listesi tarihi bir gün erken veriyor: tohumdaki tarih karar metnindekiyle aynı olmalı."""
    import re
    from datetime import date
    from pathlib import Path
    from demokrasitakibi.metin import kucuk, tarih_bul
    from demokrasitakibi.tohum import _oku
    aylar = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()
    gunler = "pazartesi salı çarşamba perşembe cuma cumartesi pazar".split()

    def oturum_tarihi(metin):
        # "… 06 Temmuz 2018 Cuma 4 / 4 günü yapılan 2. Birleşimi": gün adı tutmuyorsa yazım hatasıdır
        metin = re.sub(r"\s+", " ", re.sub(r"(?<=\s)\d{1,2} ?/ ?\d{1,2}(?=\s)", "", metin))
        bulunan = re.findall(r"(\d\d?) (\w+) (20\d\d) (\w+) g[üu]n[üu] ?yap[ıi]lan", metin)
        if not bulunan or kucuk(bulunan[-1][1]) not in aylar:
            return None
        gun, ay, yil, ad = bulunan[-1]
        t = date(int(yil), aylar.index(kucuk(ay)) + 1, int(gun))
        return t.isoformat() if gunler[t.weekday()] == kucuk(ad) else None

    kayitlar = _oku(Path(__file__).parent.parent / "tohum" / "istanbul-arnavutkoy.json.gz")
    yanlis, tarihsiz = [], 0
    for r in kayitlar:
        beklenen = oturum_tarihi(r["metin"]) or tarih_bul(r["metin"])
        tarihsiz += beklenen is None
        if beklenen and beklenen != r["tarih"]:
            yanlis.append((r["kaynak_id"], r["tarih"], beklenen))
    assert not yanlis
    assert tarihsiz <= 27  # belgesi belediyenin sitesinde boş olan kararlar


def test_tohum_kaldir_kaydi_siler(tmp_path):
    import gzip
    import json
    from demokrasitakibi.tohum import ice_aktar
    yol = tmp_path / "istanbul-zeytinburnu.json.gz"
    depo = Depo(tmp_path / "db.sqlite")

    def yaz(kayitlar):
        with gzip.open(yol, "wt", encoding="utf-8") as f:
            json.dump(kayitlar, f)

    yaz([{"kaynak_id": "toplu.pdf", "metin": ""}])
    ice_aktar(depo, yol)
    kid = Karar(belediye="istanbul-zeytinburnu", kaynak_id="toplu.pdf").id
    assert depo.var_mi(kid)
    yaz([{"kaynak_id": "toplu.pdf", "kaldir": True},
         {"kaynak_id": "toplu.pdf#2025/67", "karar_no": 67, "metin": "Karar No: 2025/67 ihale"}])
    assert ice_aktar(depo, yol) == {"yeni": 1, "atlandi": 0, "kaldirildi": 1}
    assert not depo.var_mi(kid)
    assert depo.islendi_mi("istanbul-zeytinburnu", "toplu.pdf")  # topla yeniden indirmez
    # ikinci kez: silinecek kayıt yok, bölünmüş karar zaten var
    assert ice_aktar(depo, yol) == {"yeni": 0, "atlandi": 1}


def test_mukerrer_kayit(tmp_path):
    from demokrasitakibi.depo import Depo
    from demokrasitakibi.models import Karar
    d = Depo(tmp_path / "k.sqlite")
    konu = "2027 YILININ GÜVENLİ KENT VE DAYANIŞMA YILI İLANI-10.12.2026-(114)"
    d.kaydet(Karar(belediye="istanbul-buyukcekmece", kaynak_id="a.pdf", tarih="2026-12-10", karar_no=114, konu=konu,
                   metin="uzun metin"))
    # Kaynakta ikinci kez yayımlanan aynı karar eklenmez
    d.kaydet(Karar(belediye="istanbul-buyukcekmece", kaynak_id="b.pdf", tarih="2026-12-10", karar_no=114, konu=konu))
    # Aynı gün ve sayıda farklı konulu karar (kaynaktaki numara hatası) eklenir
    d.kaydet(Karar(belediye="istanbul-buyukcekmece", kaynak_id="c.pdf", tarih="2026-12-10", karar_no=114,
                   konu="Başka bir konu"))
    assert d.db.execute("SELECT count(*) FROM karar").fetchone()[0] == 2
    # Önceden girmiş mükerrerler temizlenir: metni olan kalır
    d.db.execute("INSERT INTO karar (id, belediye, kaynak_id, tarih, karar_no, konu, veri) VALUES "
                 "('istanbul-buyukcekmece:x', 'istanbul-buyukcekmece', 'x', '2026-12-10', 114, ?, '{}')", (konu,))
    d.db.commit()
    assert d.mukerrerleri_temizle() == ["istanbul-buyukcekmece:x"]
    assert d.db.execute("SELECT count(*) FROM karar").fetchone()[0] == 2


def test_ozet_satiri_ve_tam_metin(tmp_path):
    from demokrasitakibi.depo import Depo
    from demokrasitakibi.models import Karar
    d = Depo(tmp_path / "k.sqlite")
    oz = "https://esenler.bel.tr/kurumsal/meclis-kararlari/karar-ozeti/"
    d.kaydet(Karar(belediye="istanbul-esenler", kaynak_id=oz + "#114", tarih="2026-11-04", karar_no=114,
                   baslik="Esenler Belediye Meclisinin ...", halk_ozeti="Kardeş belediye olundu."))
    tam = Karar(belediye="istanbul-esenler", kaynak_id="https://esenler.bel.tr/.../114-nolu-meclis-karari/",
                tarih="2026-11-04", karar_no=114, konu="Kardeş Belediye Olma Talebi", metin="tam metin")
    d.kaydet(tam)  # kendi sayfası gelince özet satırı kalkar, Halk Özeti taşınır
    assert [r[0] for r in d.db.execute("SELECT id FROM karar")] == [tam.id]
    assert d.getir(tam.id).halk_ozeti == "Kardeş belediye olundu."
    # Sonra yeniden gelen özet satırı eklenmez
    d.kaydet(Karar(belediye="istanbul-esenler", kaynak_id=oz + "#114", tarih="2026-11-04", karar_no=114, baslik="x"))
    assert d.db.execute("SELECT count(*) FROM karar").fetchone()[0] == 1
    # Havuzda önceden ikisi birden varsa temizlik özet satırını siler
    d.db.execute("INSERT INTO karar (id, belediye, kaynak_id, tarih, karar_no, veri) VALUES "
                 "('istanbul-esenler:o', 'istanbul-esenler', ?, '2026-11-04', 114, '{}')", (oz + "#114",))
    d.db.commit()
    assert d.mukerrerleri_temizle() == ["istanbul-esenler:o"]
