"""Kararlarını yayımlamayan belediyeler: gündem okuyucuları, karara bağlama ve sitedeki uyarı."""
import functools
import http.server
import json
import os
import threading
from pathlib import Path

import pytest

from demokrasitakibi.adapters import beykoz, beyoglu
from demokrasitakibi.gundem import dosya_guncelle
from demokrasitakibi.kayit import belediyeler
from demokrasitakibi.site import _gundem_karar_bagla, disa_aktar

KOK = Path(__file__).resolve().parents[1]

BEYKOZ = """BEYKOZ BELEDİYE MECLİSİ GÜNDEMİ
SEÇİM DÖNEMİ    : 9
TOPLANTI TARİH VE GÜNÜ  : 6 NİSAN 2026 – PAZARTESİ
TOPLANTI BAŞLAMA SAATİ  : 10:00
-Açılış ve yoklama.
-6 Mart 2026 Cuma Tarihli Meclis Toplantı Tutanağının oylanması.
SEÇİMLER:
1-Belediye Encümenine 3 Üye Seçimi.
2-KOMİSYON SEÇİMLERİ:
a) İmar Komisyonuna 5 Üye Seçimi.
TEKLİFLER:
1-Beykoz İlçesi, Cumhuriyetköy Mahallesi, 147 ada 1 parsel hakkındaki Plan ve Proje Müdürlüğünün teklifi. (2026-100037)
RAPORLAR:
1- Poyraz Mahallesi, 2218 ada 48 parselin kiralanması hakkındaki Hukuk Komisyonu ve İmar Komisyonu Müşterek Raporu.
"""


def test_beykoz_maddeleri():
    ms = beykoz.maddeler(BEYKOZ, "https://x")
    assert {m.tarih for m in ms} == {"2026-04-06"}
    assert [(m.bolum, beykoz._kayit(m)) for m in ms] == [
        ("SEÇİMLER", {"tur": "seçim", "birim": "", "konu": "Belediye Encümenine 3 Üye Seçimi"}),
        ("KOMİSYON SEÇİMLERİ", {"tur": "seçim", "birim": "", "konu": "İmar Komisyonuna 5 Üye Seçimi"}),
        ("TEKLİFLER", {"tur": "teklif", "birim": "Plan ve Proje Müdürlüğü", "mahalleler": ["Cumhuriyet"],
                       "konu": "Beykoz İlçesi, Cumhuriyetköy Mahallesi, 147 ada 1 parsel"}),
        ("RAPORLAR", {"tur": "rapor", "birim": "Hukuk Komisyonu ve İmar Komisyonu Müşterek", "mahalleler": ["Poyrazköy"],
                      "konu": "Poyraz Mahallesi, 2218 ada 48 parselin kiralanması"}),
    ]
    with pytest.raises(ValueError):
        beykoz.maddeler("GÜNDEM\n1- Tarihi olmayan belge")


def _yazi(i, icerik):
    return {"id": i, "date": f"2026-0{i}-01T00:00:00", "link": f"https://beyoglu.bel.tr/duyurular/{i}/",
            "content": {"rendered": icerik}}


def test_beyoglu_gundemleri():
    bas = "<p>Beyoğlu Belediye Meclisinin 202 6 Yılı Haziran Ayı Toplantısı, 0 1 Haziran 202 6 Pazartesi gününden</p><p>GÜNDEM:</p>"
    liste = _yazi(1, bas + "<ul><li>5393 sayılı Belediye Kanununun 18. maddesi gereğince; Sütlüce Mahallesi, 3201 ada, 4 parselin "
                           "satışı hususunda karar alınmasına dair <strong>Emlak ve İstimlâk Müdürlüğünün teklifi.</strong></li></ul>")
    # Numaralı gündemde madde satır ortasında bölünür
    numarali = _yazi(2, "<p>2022 Yılı Kasım<br>Ayı Toplantısı, 07 Kasım 2022 Pazartesi</p><p>GÜNDEM:</p>"
                        "<p>1\u00ad- Kemankeş Mahallesi, 2234 Ada 4 Parselin<br>devrine dair Fen İşleri Müdürlüğünün teklifi.<br>"
                        "2- Ücret Tarifelerine dair Zabıta Müdürlüğünün teklifi.<br>Meclis Çağrısı Dosyasını İndirmek İçin Tıklayınız.</p>")
    haber = _yazi(3, "<p>Meclis toplandı, komisyonlar belirlendi.</p>")
    d = beyoglu.gundemler(lambda u: [liste, numarali, haber])
    assert [(t["tarih"], t["maddeler"]) for t in d] == [
        ("2026-06-01", [{"tur": "teklif", "birim": "Emlak ve İstimlâk Müdürlüğü", "mahalleler": ["Sütlüce"],
                         "konu": "Sütlüce Mahallesi, 3201 ada, 4 parselin satışı"}]),
        ("2022-11-07", [{"tur": "teklif", "birim": "Fen İşleri Müdürlüğü", "mahalleler": ["Kemankeş Karamustafapaşa"],
                         "konu": "Kemankeş Mahallesi, 2234 Ada 4 Parselin devrine"},
                        {"tur": "teklif", "birim": "Zabıta Müdürlüğü", "konu": "Ücret Tarifeleri"}]),
    ]


def test_sonradan_yayimlanan_karar_maddeye_baglanir():
    konu = "Beyoğlu Belediyesi ile Moldova Cumhuriyeti’nin Cahul Belediyesi arasında Kardeş Belediye ilişkisi kurulması"
    t = [{"tarih": "2026-07-06", "maddeler": [{"konu": konu}, {"konu": "Huzur Hakkı"}, {"konu": konu.replace("Cahul", "Balti")}]},
         {"tarih": "2025-07-07", "maddeler": [{"konu": konu}]}]
    k = [{"id": "a", "tarih": "2026-07-09", "konu": f"5393 sayılı Kanunun 18. maddesi gereğince; {konu} hususunda", "baslik": ""},
         {"id": "b", "tarih": "2026-07-09", "konu": "Huzur Hakkı", "baslik": ""}]
    _gundem_karar_bagla(t, k)
    assert [m.get("karar") for x in t for m in x["maddeler"]] == ["a", None, None, None]


def test_kayit_defteri():
    y = {k: b["yayimlamiyor"] for k, b in belediyeler().items() if b.get("yayimlamiyor")}
    assert set(y) == {"istanbul-beykoz", "istanbul-gaziosmanpasa", "istanbul-beyoglu", "istanbul-esenyurt",
                      "ankara-evren", "ankara-sereflikochisar", "ankara-kizilcahamam", "ankara-gudul",
                      "izmir-beydag", "izmir-balcova"}
    for k, v in y.items():
        assert v["denetim"]
        # Bunlar gündem de yayımlamıyor (Güdül'ün sitesi hiç açılmıyor)
        assert (KOK / f"tohum/gundem/{k}.json").exists() == (k not in (
            "istanbul-esenyurt", "ankara-evren", "ankara-sereflikochisar", "ankara-gudul", "izmir-beydag"))


def test_guncelleme_elle_eklenen_sonucu_korur(tmp_path, monkeypatch):
    t = {"tarih": "2026-02-02", "kaynak_url": "https://x", "belge": "https://x"}
    sonuc = {"metin": "2 numaralı karar alındı", "kaynak": "https://y"}
    yol = tmp_path / "istanbul-beyoglu.json"
    yol.write_text(json.dumps([{**t, "maddeler": [{"konu": "A", "sonuc": sonuc}, {"konu": "B"}]}]), "utf-8")
    monkeypatch.setattr(beyoglu, "gundemler", lambda: [{**t, "maddeler": [{"konu": "A"}, {"konu": "C"}]}])
    assert dosya_guncelle("istanbul-beyoglu", tmp_path) == (0, 1)
    assert json.loads(yol.read_text("utf-8"))[0]["maddeler"] == [{"konu": "A", "sonuc": sonuc}, {"konu": "C"}]


class _Sessiz(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def test_uyari_sitede(tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    disa_aktar(tmp_path / "yok.sqlite", tmp_path / "site", gundem_klasoru=KOK / "tohum/gundem")
    for f in (KOK / "site").iterdir():
        if f.is_file():
            (tmp_path / "site" / f.name).write_bytes(f.read_bytes())
    sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Sessiz, directory=str(tmp_path / "site")))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    kok = f"http://127.0.0.1:{sunucu.server_address[1]}/"
    try:
        with sync_api.sync_playwright() as pw:
            yol = os.environ.get("CHROMIUM_YOLU")
            b = pw.chromium.launch(**({"executable_path": yol} if yol else {}))
            p = b.new_context(**pw.devices["Galaxy S9+"]).new_page()
            u = p.locator("#yayin .yayin")
            p.goto(kok + "#istanbul")
            p.wait_for_function("document.querySelector('#ad').textContent==='İstanbul'")
            assert u.count() == 0  # ana sayfada uyarı yok
            p.click("#yerb")
            assert p.locator("#yerl small.yok").count() == 4
            p.goto(kok + "#beykoz")
            p.wait_for_function("document.querySelector('#yayin').textContent.includes('nin meclis kararlarına ulaşamadık')")
            p.locator("article.gm").first.wait_for()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.goto(kok + "#beyoglu/sutluce")
            p.wait_for_function("document.querySelector('#yayin').textContent.includes('kararlarının çoğuna ulaşamadık')")
            p.goto(kok + "#esenyurt")
            p.wait_for_function("document.querySelector('#yayin').textContent.includes('eski meclis kararlarının çoğuna ulaşamadık')")
            p.goto(kok + "#tuzla")
            p.wait_for_function("document.querySelector('#ad').textContent.startsWith('Tuzla')")
            assert u.count() == 0
            b.close()
    finally:
        sunucu.shutdown()
