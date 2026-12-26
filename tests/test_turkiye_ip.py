"""Yalnızca Türkiye IP'sinden açılan kaynaklar (Pendik, Zeytinburnu, Esenler) ve arşiv/Word okuma."""
import io
import zipfile

import pytest

from demokrasitakibi import cli
from demokrasitakibi.adapters.esenler import EsenlerAdaptor
from demokrasitakibi.adapters.pendik import PendikAdaptor
from demokrasitakibi.adapters.zeytinburnu import ZeytinburnuAdaptor, dosya_tarihi
from demokrasitakibi.depo import Depo
from demokrasitakibi.kayit import belediyeler
from demokrasitakibi.metin import DOSYA_BASLIGI, pdf_metni, rar_programi
from demokrasitakibi.models import Karar
from demokrasitakibi.topla import topla


def _zip(dosyalar: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for ad, icerik in dosyalar.items():
            z.writestr(ad, icerik)
    return b.getvalue()


def _docx(*paragraflar: str) -> bytes:
    govde = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraflar)
    return _zip({"[Content_Types].xml": "<Types/>",
                 "word/document.xml": f'<w:document xmlns:w="x"><w:body>{govde}</w:body></w:document>'})


def _pdf(metin: str) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), metin)
    return doc.tobytes()


def test_docx_metni():
    t = pdf_metni(_docx("01 NOLU KARAR ÖZETİ:", "KARAR: oybirliği &amp; kabul"), ocr=False)
    assert "01 NOLU KARAR ÖZETİ:\nKARAR: oybirliği & kabul" in t


def test_zip_arsivi_dosya_basliklariyla_okunur():
    veri = _zip({"10 - Park Isimlendirmesi.pdf": _pdf("Karar No 10"), "9 - Devir.pdf": _pdf("Karar No 9"),
                 "notlar.txt": b"atla"})
    t = pdf_metni(veri, ocr=False)
    # doğal sıra: 9, 10; belge olmayan dosya atlanır
    assert t.index(DOSYA_BASLIGI.format("9 - Devir.pdf")) < t.index(DOSYA_BASLIGI.format("10 - Park Isimlendirmesi.pdf"))
    assert "Karar No 10" in t and "atla" not in t


@pytest.mark.skipif(rar_programi() is None, reason="bsdtar yok")
def test_bozuk_rar_hata_verir():
    import subprocess

    # bsdtar RAR yazamadığı için örnek arşiv üretilemiyor; okuma yolu canlı Pendik arşivleriyle denendi
    with pytest.raises(subprocess.CalledProcessError):
        pdf_metni(b"Rar!\x1a\x07\x00bozuk", ocr=False)


PENDIK_SAYFA = """<table><tr><td class="a">2026 Kasım Ayı Meclis Kararları</td><td>Kasım Ayı</td>
<td><a href="https://www.pendik.bel.tr/upload/mecliskararlari/OljpwQ.zip" target="_blank">Dosya</a></td></tr>
<tr><td>Ekim 2025 Meclis Kararları</td><td></td>
<td><a href="https://www.pendik.bel.tr/upload/mecliskararlari/2025-10-ekim.rar">Dosya</a></td></tr></table>"""


def test_pendik_liste_ve_dosya_adindan_bolme():
    a = PendikAdaptor("istanbul-pendik", getir=lambda u: None,
                      getir_metin=lambda u: PENDIK_SAYFA if u.endswith("page=1") else "<table></table>")
    kayitlar = list(a.kararlari_listele())
    assert [k.baslik for k in kayitlar] == ["2026 Kasım Ayı Meclis Kararları", "Ekim 2025 Meclis Kararları"]
    metin = (DOSYA_BASLIGI.format("70 - Pendik Merkez UİP Değişikliği.pdf") + "\nKararın Tarihi 05.11.2026 Karar No 70 metin\n"
             + DOSYA_BASLIGI.format("92 Sayili Meclis Karari.pdf") + "\nKARAR TARİHİ: 06.11.2026 eski biçim")
    p = a.bol(kayitlar[0], metin)
    assert [(x.karar_no, x.konu, x.tarih) for x in p] == [
        (70, "Pendik Merkez UİP Değişikliği", "2026-11-05"), (92, "", "2026-11-06")]
    assert p[0].kaynak_id.endswith("OljpwQ.zip#70") and "metin" in p[0].metin


ZB_METIN = """RAPOR VE KARAR:
"Yenidoğan Mahallesi 2248 ada plan değişikliği" kabul edildi.
T.C.
ZEYTİNBURNU BELEDİYE BAŞKANLIĞI
MECLİS KARARI
Karar No: 2026/59
Dairesi: İmar ve Şehircilik Müdürlüğü
Karar Tarih:09/09/2026
Konu: Plan Değişikliği
Evrak No: 1
Özet: Yenidoğan Mahallesi 2248 ada.
Cüneyt TEZCAN
Meclis 1. Başkan Vekili
GÖRÜLDÜ
09/09/2026
Ömer ARISOY
Belediye Başkanı
1
Doğrulama Kodu  : 4428e741
http://dogrulama.zeytinburnu.bel.tr
Bu belge, güvenli elektronik imza ile imzalanmıştır.
RAPOR VE KARAR:
İkinci karar gövdesi.
T.C.
ZEYTİNBURNU BELEDİYE BAŞKANLIĞI
MECLİS KARARI
Karar No: 2026/60
Karar Tarih:09/09/2026
Konu: İhale.
Özet: Çöplerin toplanması.
Murat AYDIN
Belediye Başkanı
1
"""


def test_zeytinburnu_kunyeden_bolme():
    a = ZeytinburnuAdaptor("istanbul-zeytinburnu", getir=lambda u: None, getir_metin=lambda u: "")
    k = Karar(belediye="istanbul-zeytinburnu", kaynak_id="https://z/09.09.2026-tarihli.pdf", tarih="2026-09-09")
    p = a.bol(k, ZB_METIN)
    assert [(x.karar_no, x.tarih, x.konu, x.baslik) for x in p] == [
        (59, "2026-09-09", "Plan Değişikliği", "Yenidoğan Mahallesi 2248 ada."),
        (60, "2026-09-09", "İhale", "Çöplerin toplanması.")]
    assert "2248 ada plan değişikliği" in p[0].metin and "İkinci karar" not in p[0].metin
    assert p[1].metin.startswith("RAPOR VE KARAR:\nİkinci karar")


def test_zeytinburnu_dosya_tarihi():
    assert dosya_tarihi("https://z/2026/10/08-Ekim-2026-tarihli-meclis-kararlari.pdf") == "2026-10-08"
    assert dosya_tarihi("https://z/2021/08/karar-03.12.2014_meclis.pdf") == "2014-12-03"
    assert dosya_tarihi("https://z/2026/11/Kasim-ayi-meclis-kararlari.pdf") is None


ESENLER_LISTE = """
<a href="https://esenler.bel.tr/kurumsal/meclis-kararlari/04-11-2026-ozet/">04.11.2026 - Kasım Ayı 2. Birleşim Meclis Karar Özeti</a>
<a href="https://esenler.bel.tr/kurumsal/meclis-kararlari/73-nolu-tatil/">06.07.2026 - 73 Nolu Meclis Kararı – 2026 Yılı Ağustos Ayının Tatil Olması</a>
<a href="https://esenler.bel.tr/kurumsal/belediye-meclisi/">Belediye Meclisi</a>"""
ESENLER_SAYFA = ('<iframe src="https://docs.google.com/viewer?hl=tr&embedded=true&url=https%3A%2F%2Fesenler.bel.tr'
                 '%2Fwp-content%2Fuploads%2F2026%2F11%2F04.11.2026-OZET.pdf" scrolling="no"></iframe>')


def test_esenler_liste_hazirla_ve_bol():
    a = EsenlerAdaptor("istanbul-esenler", getir=lambda u: None,
                       getir_metin=lambda u: ESENLER_LISTE if "e-belediye" in u else ESENLER_SAYFA)
    ozet, tek = list(a.kararlari_listele())
    assert (ozet.tarih, ozet.karar_no, ozet.belgeler) == ("2026-11-04", None, [])
    assert (tek.karar_no, tek.konu) == (73, "2026 Yılı Ağustos Ayının Tatil Olması")
    a.hazirla(ozet)
    assert ozet.belgeler[0].url == "https://esenler.bel.tr/wp-content/uploads/2026/11/04.11.2026-OZET.pdf"
    p = a.bol(ozet, "MECLİS KARAR ÖZETİDİR. KARAR TARİHİ KARAR NO KARAR ÖZETİ\n04/11/2026\n114\nBirinci rapor kabul.\n"
                    "04/11/2026\n115\nİkinci rapor kabul.")
    assert [(x.karar_no, x.tarih, x.metin) for x in p] == [
        (114, "2026-11-04", "Birinci rapor kabul."), (115, "2026-11-04", "İkinci rapor kabul.")]
    assert a.bol(tek, "tam metin") == [tek]


def test_hazirlanamayan_karar_atlanir(tmp_path):
    a = EsenlerAdaptor("istanbul-esenler", getir=lambda u: None,
                       getir_metin=lambda u: ESENLER_LISTE if "e-belediye" in u else "<p>PDF yok</p>")
    depo = Depo(tmp_path / "db.sqlite")
    assert topla("istanbul-esenler", depo, adaptor=a) == {"yeni": 0, "atlandi": 0, "hata": 2}


def test_hepsi_turkiye_kaynaklarini_dislar(monkeypatch, tmp_path):
    secilen = []
    monkeypatch.setattr(cli, "topla", lambda kod, depo, **kw: secilen.append(kod) or {})
    monkeypatch.setattr(cli, "eslestir", lambda depo: 0)
    db = str(tmp_path / "db.sqlite")
    turkiye = {k for k, b in belediyeler().items() if b.get("erisim") == "türkiye" and b.get("adaptor")}
    assert turkiye == {"istanbul-pendik", "istanbul-zeytinburnu", "istanbul-esenler", "istanbul-bayrampasa", "istanbul-beyoglu",
                       "istanbul-sancaktepe", "istanbul-sisli", "izmir-konak", "izmir-karabaglar", "izmir-gaziemir", "izmir-tire"}
    cli.main(["--veritabani", db, "topla", "--hepsi"])
    assert secilen and not turkiye & set(secilen)
    secilen.clear()
    cli.main(["--veritabani", db, "topla", "--turkiye"])
    assert set(secilen) == turkiye


def test_denetle_turkiye_yalniz_turkiye_kaynaklari(monkeypatch, tmp_path):
    import demokrasitakibi.denetle as dn
    secilen = []
    monkeypatch.setattr(dn, "rapor", lambda kodlar, depo, sure=None: secilen.extend(kodlar) or "")
    db = str(tmp_path / "db.sqlite")
    turkiye = {k for k, b in belediyeler().items() if b.get("erisim") == "türkiye" and b.get("adaptor")}
    cli.main(["--veritabani", db, "denetle", "--turkiye"])
    assert set(secilen) == turkiye
    secilen.clear()
    cli.main(["--veritabani", db, "denetle", "--hepsi"])
    assert secilen and not turkiye & set(secilen)


def test_rar_bsdtar_acamazsa_7zip_denenir(monkeypatch, tmp_path):
    import shutil
    import stat

    from demokrasitakibi import metin
    sahte7z = tmp_path / "7z"
    sahte7z.write_text('#!/bin/sh\nfor a in "$@"; do case "$a" in -o*) d="${a#-o}";; esac; done\n'
                       'echo icerik > "$d/12 - Park Yapimi.txt"\n')
    sahte7z.chmod(sahte7z.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(metin, "rar_programi", lambda: shutil.which("false"))
    monkeypatch.setattr(metin, "yedek_rar_programi", lambda: str(sahte7z))
    monkeypatch.setattr(metin, "_arsiv_dosyalari", lambda dosyalar, ocr: [a for a, _ in dosyalar])
    assert metin.rar_metni(b"Rar!", ocr=False) == ["12 - Park Yapimi.txt"]
