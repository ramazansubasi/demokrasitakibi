"""Toplu belgeleri (aylık PDF, yıl sayfası, özet tablosu) kararlara bölme."""
import pytest
from demokrasitakibi.adapters.base import Adaptor
from demokrasitakibi.adapters.ortak import BASLIK_KARAR_NO, SATIR_OZET, baglantilar, bol_kararlar, html_metin
from demokrasitakibi.adapters.ozet_pdf import TopluPdfAdaptor, yil_ay
from demokrasitakibi.adapters.son_kararlar import BakirkoyAdaptor
from demokrasitakibi.depo import Depo
from demokrasitakibi.metin import konu_bul, tarih_bul
from demokrasitakibi.models import Karar
from demokrasitakibi.topla import topla


def k(**kw):
    return Karar(belediye="istanbul-sile", kaynak_id="belge.pdf", **kw)


def test_karar_no_basliklarindan_bolme_ve_cok_sayfali_birlestirme():
    metin = ("Karar No : 2026/74 Karar Tarihi : 05/10/2026 TEKLİFİN ÖZÜ: Kadro. TALEP: x\n"
             "Karar No : 2026/75 Karar Tarihi : 05/10/2026 birinci sayfa\n"
             "KARAR NO: 2026/75 SAYFA NO: 2/2 ikinci sayfa\n"
             "Karar No : 2026/76 Karar Tarihi : 06/10/2026 son")
    p = bol_kararlar(k(), metin, BASLIK_KARAR_NO)
    assert [x.karar_no for x in p] == [74, 75, 76]
    assert [x.tarih for x in p] == ["2026-10-05", "2026-10-05", "2026-10-06"]
    assert "ikinci sayfa" in p[1].metin and p[1].kaynak_id == "belge.pdf#75"
    assert konu_bul(p[0].metin) == "Kadro."


def test_ozet_tablosu_ocr_hatali_numaralar():
    metin = ("Karar Tarihi Karar No Karar Konusu\n06.11.2026 2026l6l Sokak ismi verilmesi. "
             "06.11.2026 2026/62 Yol aksı düzenlemesi 23.10.2026 tarihli yazı. 06.11.2026 63 2027 yılı bütçesi.")
    p = bol_kararlar(k(), metin, SATIR_OZET)
    assert [(x.karar_no, x.tarih) for x in p] == [(61, "2026-11-06"), (62, "2026-11-06"), (63, "2026-11-06")]
    assert "23.10.2026 tarihli yazı" in p[1].metin


def test_eslesme_yoksa_tek_karar():
    kayit = k()
    assert bol_kararlar(kayit, "başlıksız metin", BASLIK_KARAR_NO) == [kayit]


def test_yardimcilar():
    assert yil_ay("2026 Yılı Şubat Ayı Karar Özetleri") == (2026, 2)
    assert yil_ay("/upload/files/2025-yili-kasim-ayi.pdf") == (2025, 11)
    assert tarih_bul("Belediye Meclisinin 02.11.2026 tarihinde yapılan") == "2026-11-02"
    s = '<a href="/a/1.pdf">Bir</a> <a href="https://x.tr/a/1.pdf">tekrar</a> <a href="/b">B</a>'
    assert baglantilar(s, "https://x.tr/liste", r"\.pdf$") == [("https://x.tr/a/1.pdf", "Bir")]
    assert html_metin("<p>A&nbsp;B</p><script>x</script><div>C</div>") == "A B\nC"


def test_bakirkoy_dosya_adindan_alanlar():
    s = '<a href="/storage/app/media/MECL%C4%B0S/75-mali-hizmetler-butce-tasarisi-21102026.pdf">GÖRÜNTÜLE</a>'
    x = list(BakirkoyAdaptor("istanbul-bakirkoy", getir_metin=lambda u: s).kararlari_listele())[0]
    assert (x.karar_no, x.tarih, x.baslik) == (75, "2026-10-21", "mali hizmetler butce tasarisi")


class AylikPdf(TopluPdfAdaptor):
    def pdfler(self):
        return [("https://ornek/2026-kasim.pdf", "2026 Kasım")]


def test_toplu_belge_bir_kez_islenir(tmp_path, monkeypatch):
    metin = "Karar No : 2026/1 Karar Tarihi : 02.11.2026 a\nKarar No : 2026/2 Karar Tarihi : 02.11.2026 b"
    monkeypatch.setattr("demokrasitakibi.topla.belge_indir", lambda url, d: b"")
    monkeypatch.setattr("demokrasitakibi.topla.pdf_metni", lambda veri: metin)
    depo = Depo(tmp_path / "db.sqlite")
    a = AylikPdf("istanbul-sile", getir=lambda u: None, getir_metin=lambda u: "")
    assert topla("istanbul-sile", depo, adaptor=a)["yeni"] == 2
    assert topla("istanbul-sile", depo, adaptor=a) == {"yeni": 0, "atlandi": 1, "hata": 0}


def test_alinamayan_belge_kaydedilmez(tmp_path, monkeypatch):
    def hata(url, d):
        raise RuntimeError("404")
    monkeypatch.setattr("demokrasitakibi.topla.belge_indir", hata)
    depo = Depo(tmp_path / "db.sqlite")
    a = AylikPdf("istanbul-sile", getir=lambda u: None, getir_metin=lambda u: "")
    assert topla("istanbul-sile", depo, adaptor=a) == {"yeni": 0, "atlandi": 0, "hata": 1}
    assert depo.sayim() == {}


def test_varsayilan_bol_tek_karar():
    class A(Adaptor):
        def kararlari_listele(self):
            return iter(())
    kayit = k()
    assert A("x", getir=lambda u: None, getir_metin=lambda u: "").bol(kayit, "metin") == [kayit]
    assert kayit.metin == "metin"


def test_kararin_ozu_konu():
    from demokrasitakibi.metin import konu_bul
    assert konu_bul("KARARIN ÖZÜ: Emir ve Yasaklar Yönetmeliği . TEKLİF : Zabıta") == "Emir ve Yasaklar Yönetmeliği"


def test_cityplus_satir_satir_okuma(tmp_path, monkeypatch):
    import json
    from demokrasitakibi.adapters import cityplus
    from demokrasitakibi.depo import Depo
    from demokrasitakibi.topla import topla

    class SahteTarayici:
        tiklanan = []

        def __init__(self, adres):
            self.acik = True

        def satirlar(self):
            yield "06.11.2026\t119\t1\t ", "oge119"
            yield "başlık satırı", None
            yield "06.11.2026\t118\t1\t ", "oge118"

        def form(self, anahtar, oge):
            self.tiklanan.append(oge)
            if oge == "oge118":
                return None  # yanıt gelmedi
            govde = json.dumps({"meta": ["KARAR-KARAR_ID", "KARAR-KARAR_NO", "KARAR-KARAR_TARIH", "KARAR-KARAR_METIN"],
                                "item": [["X1", "119", "06.11.2026", "<div><b>KARAR :</b> Kadıköy kararı</div>"]]})
            return cityplus.form_coz(govde)

        def kapat(self):
            self.acik = False

    monkeypatch.setattr(cityplus.CityPlusAdaptor, "tarayici_sinifi", SahteTarayici)
    d = Depo(tmp_path / "k.sqlite")
    a = cityplus.CityPlusAdaptor("istanbul-kadikoy", {"adres": "https://ornek/ebelediye"})
    assert topla("istanbul-kadikoy", d, adaptor=a, onbellek=tmp_path) == {"yeni": 1, "atlandi": 0, "hata": 0}
    k = d.getir(cityplus.Karar(belediye="istanbul-kadikoy", kaynak_id="06.11.2026/119").id)
    assert (k.tarih, k.karar_no, k.metin, k.ham["karar_id"]) == ("2026-11-06", 119, "KARAR : Kadıköy kararı", "X1")
    # yanıtı gelmeyen karar kaydedilmedi; ikinci çalıştırmada yalnızca o yeniden tıklanır
    SahteTarayici.tiklanan.clear()
    topla("istanbul-kadikoy", d, adaptor=a, onbellek=tmp_path)
    assert SahteTarayici.tiklanan == ["oge118"]


def test_sultanbeyli_karar_ozeti_maddeleri():
    from demokrasitakibi.adapters.ozet_pdf import SultanbeyliAdaptor
    a = SultanbeyliAdaptor.__new__(SultanbeyliAdaptor)
    k = Karar(belediye="istanbul-sultanbeyli", kaynak_id="u.docx")
    metin = ("SULTANBEYLİ BELEDİYE MECLİSİNİN\n04/11/2026 TARİHLİ TOPLANTI KARAR ÖZETİ\n"
             "SIRA NO: 1\nYazı İşleri Müdürlüğü’nün 28/10/2026 tarih ve 2990 sayılı “Komisyonlara Üye Seçimi.” "
             "Konulu teklifi üzerine OYÇOKLUĞU ile seçilmelerine karar verildi. (K:101)\n"
             "SIRA NO: 2\nMali Hizmetler Müdürlüğü’nün “2027 Yılı Ücret Tarifesi” konulu teklifi Plan ve Bütçe "
             "Komisyonuna havalesine OYBİRLİĞİ ile karar verildi.\n")
    p = a.bol(k, metin)
    assert len(p) == 1  # yalnız havale edilen madde alınmaz
    assert (p[0].karar_no, p[0].tarih, p[0].baslik) == (101, "2026-11-04", "Komisyonlara Üye Seçimi")
    assert p[0].kaynak_id == "u.docx#sira1"


def test_sultanbeyli_ozetli_birlesimin_tam_pdfi_atlanir(monkeypatch):
    from demokrasitakibi.adapters.ozet_pdf import SultanbeyliAdaptor
    a = SultanbeyliAdaptor.__new__(SultanbeyliAdaptor)
    t = "https://www.sultanbeyli.bel.tr/wp-content/uploads/"
    sayfa = (f'<a href="{t}2026/01/07-ocak-2026.pdf">x</a><a href="{t}2026/01/07-ocak-karar-ozeti.docx">x</a>'
             f'<a href="&quot;{t}2026/05/4_Mayis_2026_Karar_Ozeti_1.pdf&lt;/a">x</a>'
             f'<a href="{t}2026/02/Mart_Meclis_Gundemi.pdf">x</a><a href="{t}2026/01/09-ocak-2026.pdf">x</a>')
    monkeypatch.setattr(a, "getir_metin", lambda url: sayfa, raising=False)
    adlar = [u.rsplit("/", 1)[1] for u, _ in a.pdfler()]
    assert adlar == ["4_Mayis_2026_Karar_Ozeti_1.pdf", "07-ocak-karar-ozeti.docx", "09-ocak-2026.pdf"]


@pytest.mark.skipif(not (__import__("shutil").which("soffice")), reason="LibreOffice yok")
def test_eski_word_tablosu_okunur(tmp_path):
    import subprocess

    from demokrasitakibi.metin import word97_metni
    html = tmp_path / "b.html"
    html.write_text("<table><tr><td>05/11/2015</td><td>82</td><td>Takas ile ilgili rapor kabul edildi.</td></tr></table>",
                    encoding="utf-8")
    subprocess.run(["soffice", "--headless", "--convert-to", "doc:MS Word 97", "--outdir", str(tmp_path), str(html)],
                   capture_output=True, timeout=120, check=True)
    metin = word97_metni((tmp_path / "b.doc").read_bytes())
    assert "82" in metin and "Takas ile ilgili" in metin


def test_bozuk_tarihli_satir_onceki_karara_karismaz():
    class Ozet(TopluPdfAdaptor):
        DESEN = SATIR_OZET
        OZET = True
    metin = ("11.12.2026 111 Dükkanın derneğe verilmesi, 11312 parsel, kabul edildi.\n"
             "11.12.226 112 Resmi kurumlara araç verilmesi, kabul edildi.\n"
             "11.12.2026 113 18.11.2025 tasdik tarihli plan 246 ve 507 parsel, kabul edildi.\n"
             "11-.12.2026 o 114 Ücretler, 87 sayılı yazı, kabul edildi.\n"
             "12.12.2026 115 Bütçe, kabul edildi.")
    p = Ozet("istanbul-kucukcekmece", getir=None, getir_metin=None).bol(k(), metin)
    assert [(x.karar_no, x.tarih) for x in p] == [
        (111, "2026-12-11"), (112, "2026-12-11"), (113, "2026-12-11"), (114, "2026-12-11"), (115, "2026-12-12")]
    assert p[1].metin == p[1].konu == "Resmi kurumlara araç verilmesi, kabul edildi."
    assert p[0].metin.endswith("kabul edildi.") and p[1].kaynak_id == "belge.pdf#112"
    assert p[2].metin.startswith("18.11.2025 tasdik") and "87 sayılı yazı" in p[3].metin
