"""Meclis gündemleri (tohum/gundem/): karar listesinde ayrı görünümlü kartlardır, karar sayılarına girmez."""
import functools
import http.server
import json
import os
import re
import threading
from pathlib import Path

import pytest

from demokrasitakibi.depo import Depo
from demokrasitakibi.kayit import mahalleler
from demokrasitakibi.tckn import tc_sil
from demokrasitakibi.models import Karar
from demokrasitakibi.site import disa_aktar

KOK = Path(__file__).resolve().parents[1]
KOD = "istanbul-gaziosmanpasa"


@pytest.fixture(scope="module")
def cikti(tmp_path_factory):
    t = tmp_path_factory.mktemp("gundem")
    depo = Depo(t / "k.sqlite")
    depo.kaydet(Karar(belediye=KOD, kaynak_id="2026/93", tarih="2026-10-08", karar_no="93",
                      konu="Yıldıztabya Mahallesi 6B Bölgesi", mahalleler=["Yıldıztabya"]))
    depo.db.close()
    disa_aktar(t / "k.sqlite", t / "site", gundem_klasoru=KOK / "tohum/gundem")
    for f in (KOK / "site").iterdir():
        if f.is_file():
            (t / "site" / f.name).write_bytes(f.read_bytes())
    return t / "site"


@pytest.mark.parametrize("yol", sorted((KOK / "tohum/gundem").glob("*.json")), ids=lambda y: y.stem)
def test_gundem_dosyasi(yol):
    metin = yol.read_text("utf-8")
    assert tc_sil(metin) == metin
    assert not re.search(r"(?<!\d)\d{11}(?!\d)|T\.?\s?C\.?\s*kimlik|kimlik n", metin, re.I)
    toplantilar = json.loads(metin)
    assert len({t["tarih"] for t in toplantilar}) == len(toplantilar)
    adlar = set(mahalleler(yol.stem))
    for t in toplantilar:
        assert re.fullmatch(r"20\d\d-\d\d-\d\d", t["tarih"]) and t["kaynak_url"].startswith("https://") and t["belge"].startswith("https://")
        siralar = [m["sira"] for m in t["maddeler"] if "sira" in m]
        assert siralar == list(range(1, len(siralar) + 1))
        for m in t["maddeler"]:
            assert m["konu"].strip() and set(m.get("mahalleler", ())) <= adlar


def test_gundem_karar_sayilmaz(cikti):
    idx = json.loads((cikti / "veri/index.json").read_text("utf-8"))
    gop = next(i for i in idx["ilceler"] if i["kod"] == KOD)
    d = json.loads((cikti / "veri/gundem/gaziosmanpasa.json").read_text("utf-8"))
    assert idx["toplam_karar"] == gop["sayi"] == 1
    assert gop["gundem"] == {"toplanti": len(d), "madde": sum(len(t["maddeler"]) for t in d)}
    yt = next(m for m in gop["mahalleler"] if m["ad"] == "Yıldıztabya")
    assert yt["sayi"] == 1 and yt["gundem"] == sum("Yıldıztabya" in m.get("mahalleler", ()) for t in d for m in t["maddeler"])
    # Yalnız havuzdaki karara bağlantı verilir (93 var; 9, 23, 24, 52 bu havuzda yok)
    assert [m["konu"][:11] for t in d for m in t["maddeler"] if "karar" in m] == ["Yıldıztabya"]
    assert "gundem" not in next(i for i in idx["ilceler"] if i["kod"] == "istanbul-tuzla")


class _Sessiz(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def test_gundem_kartlari(cikti):
    sync_api = pytest.importorskip("playwright.sync_api")
    sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Sessiz, directory=str(cikti)))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    kok = f"http://127.0.0.1:{sunucu.server_address[1]}/"
    try:
        with sync_api.sync_playwright() as pw:
            yol = os.environ.get("CHROMIUM_YOLU")
            b = pw.chromium.launch(**({"executable_path": yol} if yol else {}))
            p = b.new_context(**pw.devices["Galaxy S9+"]).new_page()
            p.clock.set_fixed_time("2026-12-01T12:00:00")
            p.goto(kok + "#gaziosmanpasa")
            g = p.locator("article.gm")
            g.first.wait_for()
            assert g.count() == 10 and p.locator("#gnd").count() == 0
            assert "Gündem maddesi" in g.first.inner_text() and "Henüz görüşülmediği için özeti yok" in g.first.inner_text()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            # Karar sayısı değişmez, gündem maddeleri ayrı sayılır
            assert p.locator("#kpis b").first.inner_text() == "1"
            assert "gündem maddesi (karar sayılmaz)" in p.locator("#kpis").inner_text()
            p.click("#mb")
            p.wait_for_function("document.querySelectorAll('#tl article').length===20")
            assert "Belediyenin bu konudaki kararına ulaşamadığımız için özeti yok" in p.locator("#tl").inner_text()
            # Kararı yayımlanan maddeye ikinci kart çıkmaz; kararın kendi kartı görünür
            p.goto(kok + "#gaziosmanpasa/yildiztabya")
            p.wait_for_function("document.querySelector('#ad').textContent.startsWith('Yıldıztabya')&&document.querySelector('article.kart:not(.gm)')")
            assert p.locator("article.kart:not(.gm)").count() == 1
            assert p.locator("article.gm h3", has_text="6B Bölgesi Riskli Alanı (Tescil").count() == 0
            p.goto(kok + "#tuzla")
            p.wait_for_function("document.querySelector('#ad').textContent.startsWith('Tuzla')")
            assert g.count() == 0
            b.close()
    finally:
        sunucu.shutdown()
