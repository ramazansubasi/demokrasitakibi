"""Ankara adaptörleri: kaynaktaki gerçek yazım biçimlerinden kısaltılmış örnekler, ağ kullanmadan."""
import gzip
import json

import pytest

from demokrasitakibi import http
from demokrasitakibi.adapters import ADAPTORLER, kizilcahamam
from demokrasitakibi.adapters import ankara_ilceler as A
from demokrasitakibi.adapters.meclis_cms import AltindagAdaptor, HaymanaAdaptor, KalecikAdaptor, PolatliAdaptor, SincanAdaptor
from demokrasitakibi.adapters.ortak import konu_cikar
from demokrasitakibi.depo import Depo
from demokrasitakibi.kayit import belediyeler, belediyenin_ili, buyuksehir_kodu, ilceler, mahalleler
from demokrasitakibi.metin import bozuk_katman, tarih_cevir
from demokrasitakibi.models import Karar
from demokrasitakibi.tohum import ice_aktar
from demokrasitakibi.topla import mahalleleri_ata


def _karar(ilce, **k):
    return Karar(belediye=f"ankara-{ilce}", kaynak_id="belge.pdf", **k)


def test_kayit_defteri():
    ank = {k: b for k, b in belediyeler().items() if b["il"] == "Ankara"}
    assert len(ank) == 26 and len(ilceler("Ankara")) == 25
    assert buyuksehir_kodu("Ankara") == "ankara-abb" and belediyenin_ili("ankara-bala") == "Ankara"
    for k, b in ank.items():
        assert b.get("yayimlamiyor") or b["adaptor"] in ADAPTORLER, k
        assert b["tur"] == "büyükşehir" or mahalleler(k), k


def test_sirali_sec_fazladan_rakami_ayiklar():
    # "4854, 4805, 487": kutunun kenarı fazladan rakam okutmuş
    assert A.sirali_sec([A._no_adaylari([x]) for x in ("4854", "4805", "487")]) == [484, 485, 487]
    assert A.sirali_sec([{5: 3}, {90: 3}, {6: 3}, {7: 3}]) == [5, None, 6, 7]


def test_yenimahalle_anteti_okunamayan_karar_atlanmaz():
    metin = ("YENİMAHALLE BELEDİYE MECLİSİ\n9001\nKarar No: 381\n-KARAR-\nBirinci kararın 02.12.2026 tarihli birleşimde metni.\n"
             "i YENİMAHALLE BELEDİYE MECL 9001\nKarar No: 382\n-KARAR-\nİkinci kararın 02.12.2026 tarihli birleşimde metni.")
    ps = A.YenimahalleAdaptor("ankara-yenimahalle", {}).bol(_karar("yenimahalle", ham={"ay": "2026-12"}), metin)
    assert [(p.karar_no, p.tarih) for p in ps] == [(381, "2026-12-02"), (382, "2026-12-02")]


def test_pursaklar_numara_yazimlari():
    bas = "PURSAKLAR BELEDİYE MECLİSİ\nBELEDİYESİ\n"
    metin = (f"{bas}Karar No (o: 068\nKarar Tarihi: 03.04.2023\nKararın Özü: Kapalı Pazar Alanı\nKARAR\nMetin bir.\n"
             f"{bas}ikinci sayfa\n"
             "PURSAKLAR BELKRİYE MECLİSİ\nKarar No z\nKarar Tarihi: 03.04.2023\nKararın Özü: Kiralama\nKARAR\nMetin iki.\n"
             f"{bas}Karar No\n: 70\nKarar Tarihi: 04.04.2023\nKararın Özü: Bütçe\nKARAR\nMetin üç.\n"
             f"{bas}Karar No o:71\n© Karar Tarihi: 05.04.2023\nKararın Özü: Park\nKARAR\nMetin dört.")
    ps = A.PursaklarAdaptor("ankara-pursaklar", {}).bol(_karar("pursaklar", ham={"ay": "2023"}), metin)
    assert [(p.karar_no, p.tarih, p.konu) for p in ps] == [
        (68, "2023-04-03", "Kapalı Pazar Alanı"), (69, "2023-04-03", "Kiralama"), (70, "2023-04-04", "Bütçe"),
        (71, "2023-04-05", "Park")]
    assert "ikinci sayfa" in ps[0].metin


def test_etimesgut_metindeki_karar_no_bolmez():
    metin = ("ETİMESGUT BELEDİYE BAŞKANLIĞI MECLİS KARARI\nKarar No : 236\nKarar Tarihi : 06/04/2010\nK A R A R\n"
             "Trafo yeri ayrılması, Etimesgut Belediye Meclisimizin 05/06/2018 tarih, Karar No: 1664 ile okundu.\n"
             "ETİMESGUT BELEDİYE BAŞKANLIĞI MECLİS KARARI\nKarar No : 237\nKarar Tarihi : 07/04/2010\nK A R A R\nİkinci.")
    ps = A.EtimesgutAdaptor("ankara-etimesgut", {}).bol(_karar("etimesgut", ham={"ay": "2010-04"}), metin)
    assert [(p.karar_no, p.tarih) for p in ps] == [(236, "2010-04-06"), (237, "2010-04-07")]


def test_mamak_ve_kalecik_tarihi_belgeden():
    m = A.MamakAdaptor("ankara-mamak", {}).bol(
        _karar("mamak", tarih="2020-09-01", karar_no=437, konu="x"),
        "MECLİS KARARI\nMAMAK BELEDİYE BAŞKANLIĞI\nKARAR: 437\n\n 02.09.2020\nSayfa 1 / 1\n" + "Metin " * 20)
    assert m[0].tarih == "2020-09-02"
    k = KalecikAdaptor("ankara-kalecik", {}).bol(
        _karar("kalecik", tarih="2026-10-05", karar_no=55, konu="x"),
        "KALECİK BELEDİYESİ MECLİS KARARI\nKarar Tarihi : 02.10.2026\nKarar No :55\n" + "Metin " * 20)
    assert k[0].tarih == "2026-10-02"


def test_haymana_yili_tutmayan_tarih_alinmaz():
    bas = "HAYMANA BELEDİYE BAŞKANLIĞI\nMECLİS KARARI\n"
    metin = (f"{bas}05.01.2026\nKarar No 2026/19\nKONU : Birinci konunun görüşülmesi.\nKARAR\nMetin.\n"
             f"{bas}Karar No 2026/20\nKONU : Gençlerin eğitimine destek.\nTEKLİF 05.12.2025 tarih ve 3 sayılı yazı\nKARAR\nMetin.\n"
             f"{bas}05.01.2026\nKarar No 2026/21\nKONU : Üçüncü konunun görüşülmesi.\nKARAR\nMetin.")
    ps = HaymanaAdaptor("ankara-haymana", {}).bol(_karar("haymana", ham={}), metin)
    assert [(p.karar_no, p.tarih) for p in ps] == [(19, "2026-01-05"), (20, "2026-01-05"), (21, "2026-01-05")]


def test_sincan_hata_sayfasi_metin_sayilmaz():
    p = SincanAdaptor("ankara-sincan", {}).bol(
        _karar("sincan", konu="Ruhsat harcı"), "An Error Was Encountered The URI you submitted has disallowed characters.")
    assert p[0].metin == "Ruhsat harcı"


def test_altindag_kopyalanan_sayi_ve_yazim_hatasi():
    assert AltindagAdaptor._sirala([634, 634, 634, 637, 638]) == [634, 635, 636, 637, 638]
    assert AltindagAdaptor._sirala([71, 82, 73]) == [71, 72, 73]


def test_bozuk_katman_ve_gecersiz_tarih():
    assert bozuk_katman("T.C. PURSAKLAR BELEDiYESi BELEDiYE MECLiSi")
    assert bozuk_katman("MECLIS KARARI Belediyc Meclisimizin Aralik ddnemi tarihli birlesiminde " * 8)
    assert not bozuk_katman("Belediye Meclisimizin Aralık dönemi 01.12.2025 tarihli birleşiminde okundu. " * 8)
    assert tarih_cevir("48.04.2024") is None and tarih_cevir("29.02.2024") == "2024-02-29"


def test_konu_cikar():
    assert konu_cikar("K A R A R\nGündemin beşinci maddesinde bulunan Karşıyaka Mahallesi 12 ada 3 parselin satışına "
                      "ilişkin konunun görüşülmesine geçildi.") == "Karşıyaka Mahallesi 12 ada 3 parselin satışına ilişkin"


def test_mahalle_baslikta():
    k = _karar("beypazari", konu="AYVAŞIK MAHALLESİ AKYAZI MEVKİİ İMAR PLANI", metin="Komisyona havale edildi.")
    mahalleleri_ata(k, mahalleler("ankara-beypazari"))
    assert k.mahalleler == ["Ayvaşık"]


def test_bos_yanit_hatadir(monkeypatch):
    class Yanit:
        status, headers = 200, {}

        def __enter__(self): return self

        def __exit__(self, *a): return False

        def read(self, *a): return b""
    monkeypatch.setattr(http.urllib.request, "urlopen", lambda *a, **k: Yanit())
    monkeypatch.setattr(http.time, "sleep", lambda *_: None)
    with pytest.raises(Exception):
        http.get("https://ornek.bel.tr/bos.pdf")


def test_tohum_tam_belgeyi_islenmis_sayar(tmp_path):
    y = tmp_path / "ankara-bala.json.gz"
    y.write_bytes(gzip.compress(json.dumps([
        {"kaynak_id": "https://x/2023-subat.pdf#1", "konu": "Araç alımı", "metin": "Araç alımı 05.03.2021 tarihli karar",
         "ham": {"toplu_kaynak": "https://x/2023-subat.pdf", "ay": "2023-02", "tarih_bilinmiyor": True}}]).encode()))
    d = Depo(tmp_path / "k.sqlite")
    ice_aktar(d, y)
    assert d.islendi_mi("ankara-bala", "https://x/2023-subat.pdf")
    assert d.ayar("sonuna_kadar_tarandi:ankara-bala")
    k = next(iter(d.db.execute("SELECT tarih FROM karar")))
    assert k[0] is None   # metinde anılan başka tarih kararın tarihi sayılmaz


def test_kizilcahamam_gundemi():
    sayfa = ("<div>Tüm Haberler</div><div>Tarih : 01.12.2026</div><div>GÜNDEM:</div><div>1 - Yoklama ve Açılış,</div>"
             "<div>2 - Saygı Duruşu ve İstiklal Marşı,</div>"
             "<div>3 - 2464 Sayılı Kanun'un 96. Maddesi dışındaki 2027 yılı ücret tarifelerinin görüşülmesi hususu,</div>"
             "<div>4 - İlçemiz Akçay Mahallesi 798 ada ile ilgili \"İmar ve Bayındırlık Komisyonu\"raporunun görüşülmesi,</div>"
             "<div>5- Dilek, Temenniler ve Kapanış.</div><div>Paylaş:</div>")
    tarih, ms = kizilcahamam.maddeler(sayfa)
    assert tarih == "2026-12-01"
    assert [(m["tur"], m.get("mahalleler")) for m in ms] == [("teklif", None), ("rapor", ["Akçay"])]
    assert ms[0]["konu"].startswith("2464 Sayılı") and ms[1]["birim"] == "İmar ve Bayındırlık Komisyonu"


def test_cubuk_sinif_konusu_govdeden_tamamlanir():
    a = ADAPTORLER["cubuk_api"]("ankara-cubuk", {})
    k = Karar(belediye="ankara-cubuk", kaynak_id="1", tarih="2019-09-04", karar_no=167,
              konu="BAYINDIRLIK ve İMAR KOMİSYONU RAPORU", baslik="BAYINDIRLIK ve İMAR KOMİSYONU RAPORU")
    metin = ("KARAR TARIHI : 04/09/2019 KARAR NOSU : 2019/167\nKARARIN KONUSU : BAYINDIRLIK ve İMAR KOMİSYONU RAPORU\n"
             "-KARAR-\nGündemin 5.maddesi\nBelediye Meclisi’nde okunan ve 02.08.2019 tarih ve 2019/137 sayılı karar ile "
             "Komisyonumuza havale edilen, İlçemiz Sünlü Mahallesi 5298 ada 1 numaralı parselde plan değişikliği yapılması "
             "hususu Komisyonumuzca incelenmiştir. Oy birliği ile kabul edildi.")
    (p,) = a.bol(k, metin)
    assert p.konu == ("BAYINDIRLIK ve İMAR KOMİSYONU RAPORU: İlçemiz Sünlü Mahallesi 5298 ada 1 numaralı parselde plan "
                      "değişikliği yapılması hususu")


def test_polatli_tarihi_belgeden():
    sec = PolatliAdaptor._tarih_sec
    assert sec("2021-04-05", "2022-04-05", "KARAR NO : 2022/50") == "2022-04-05"   # kayda başka yılın belgesi bağlanmış
    assert sec("2018-05-02", "2018-05-04", "KARAR NO : 149") == "2018-05-04"       # ayın ikinci birleşimi
    assert sec("2019-08-01", "2019-03-05", "KARAR NO : 2019/79") == "2019-08-01"   # belgede yazım hatası
    assert sec(None, "2019-03-05", "") == "2019-03-05"


def test_etimesgut_konusu_kisaltmada_kesilmez():
    from demokrasitakibi.adapters.ankara_ilceler import EtimesgutAdaptor

    m = 'K A R A R\nİstasyon Mahallesi içinde bulunan "Or Sokak” isminin “Dr. Cemalettin OR Sokak” olarak değiştirilmesi Belediye Meclisinin 01/12/2026 tarihli toplantısında okundu.'
    assert EtimesgutAdaptor._konu(m).endswith("olarak değiştirilmesi")


def test_kecioren_sayfa_alti_karara_karismaz():
    from demokrasitakibi.adapters.ankara_ilceler import KeciorenAdaptor

    m = "oy birliği ile karar verildi. İş bu tutanak askıya çıkarıldı. Adres: Cumhuriyet Cad. No:1"
    assert KeciorenAdaptor._SON.sub("", m) == "oy birliği ile karar verildi."
