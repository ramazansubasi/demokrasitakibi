"""Karar kartındaki Harita/Uydu düğmeleri gerçek tarayıcıda (telefon görünümü) doğru katmanı göstermeli.

Ramazan üç kez "Harita'ya basınca uydu, Uydu'ya basınca harita geliyor" diye bildirdi. Telefonda harita
(konum dosyası + Leaflet) yüklenirken basılan düğme yok sayılıyordu; harita sonra varsayılan uyduyla
açılıyor, yani Harita'ya basmak uydu getiriyordu. Bu test hem o durumu hem normal geçişleri dener:
her adımda görünen karo katmanı, seçili (✓) düğme ve haritanın köşesindeki yazı aynı şeyi söylemeli.
"""
import functools
import gzip
import http.server
import json
import os
import threading
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from demokrasitakibi import konum  # noqa: E402
from demokrasitakibi.depo import Depo  # noqa: E402
from demokrasitakibi.models import Karar  # noqa: E402
from demokrasitakibi.site import disa_aktar  # noqa: E402

KOK = Path(__file__).resolve().parents[1]
# 1x1 PNG: karo isteklerine ağ yerine bu döner; hangi katmanın istendiği URL'den anlaşılır
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2"
                    "26059b0000000049454e44ae426082")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    t = tmp_path_factory.mktemp("harita")
    db = t / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="b", tarih="2026-11-05", mahalleler=["Yayla"],
                      konu="Yayla Mahallesi 8092 ada 1 parsel okul alanı tahsisi"))
    depo.db.close()
    kon = t / "konum"
    halka = [[[29.30, 40.83], [29.31, 40.83], [29.31, 40.84], [29.30, 40.84], [29.30, 40.83]]]
    konum.yaz("istanbul-tuzla", {**konum.bos(), "parsel": {"8092/1": {"m": "Yayla", "a": "742,17", "n": "Arsa", "g": halka}}},
              kon)
    out = t / "site"
    disa_aktar(db, out, konum_onbellegi=t / "bos", konum_tohumu=kon)
    for f in (KOK / "site").iterdir():
        if f.is_file():
            (out / f.name).write_bytes(f.read_bytes())
    kid = next(r["id"] for r in json.loads(gzip.decompress((out / "veri/kapsam/tuzla/2026.json.gz").read_bytes())))
    sunucu = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Sessiz, directory=str(out)))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{sunucu.server_address[1]}/#karar/{kid}"
    sunucu.shutdown()


class _Sessiz(http.server.SimpleHTTPRequestHandler):
    gecikme = 0.0  # saniye; konum dosyasını telefondaki gibi geç vermek için

    def log_message(self, *a):
        pass

    def do_GET(self):
        if "/veri/konum/" in self.path and _Sessiz.gecikme:
            time.sleep(_Sessiz.gecikme)
        super().do_GET()


@pytest.fixture(scope="module")
def tarayici():
    with sync_api.sync_playwright() as pw:
        yol = os.environ.get("CHROMIUM_YOLU")
        b = pw.chromium.launch(**({"executable_path": yol} if yol else {}))
        yield pw, b
        b.close()


def _sayfa(tarayici, url, konum_gecikme=0):
    pw, b = tarayici
    c = b.new_context(**pw.devices["Galaxy S9+"])
    p = c.new_page()
    p.route("**/arcgisonline.com/**", lambda r: r.fulfill(body=PNG, content_type="image/png"))
    p.route("**/tile.openstreetmap.org/**", lambda r: r.fulfill(body=PNG, content_type="image/png"))
    _Sessiz.gecikme = konum_gecikme
    p.goto(url)
    p.locator(".hr.md .alt").scroll_into_view_if_needed()
    return c, p


def _durum(p):
    """Kartta görünen karo katmanı, ✓ olan düğmeler ve köşedeki yazı."""
    return p.evaluate("""() => {
      const k = document.querySelector('.hr.md');
      const t = [...k.querySelectorAll('.leaflet-tile-pane img')].map(i =>
        i.src.includes('arcgisonline') ? 'uydu' : i.src.includes('openstreetmap') ? 'harita' : '?');
      return {katman: [...new Set(t)], katmanSayisi: k.querySelectorAll('.leaflet-tile-pane > .leaflet-layer').length,
              secili: [...k.querySelectorAll('.seg button[aria-pressed=true]')].map(b => b.textContent),
              yazi: k.querySelector('.ket').textContent};
    }""")


def _bekle_katman(p, ad):
    p.wait_for_function(
        """ad => { const k = document.querySelector('.hr.md'); const i = [...k.querySelectorAll('.leaflet-tile-pane img')];
                  return i.length && i.every(x => x.src.includes(ad === 'uydu' ? 'arcgisonline' : 'openstreetmap')) }""",
        arg=ad, timeout=15000)


def _dogru(p, katman, olcek):
    _bekle_katman(p, katman)
    d = _durum(p)
    assert d["katman"] == [katman], d
    assert d["katmanSayisi"] == 1, d
    assert d["secili"] == [("Harita" if katman == "harita" else "Uydu"), olcek], d
    assert d["yazi"] == ("Harita" if katman == "harita" else "Uydu görüntüsü"), d


def test_dugmeler_gosterilen_katmanla_ayni(site, tarayici):
    c, p = _sayfa(tarayici, site)
    kart = p.locator(".hr.md")
    # açılış: Harita + Yakın (Ramazan, 21.12.2026); düğmeler sayfa ilk geldiğinde de böyle
    assert kart.locator("button[aria-pressed=true]").all_text_contents() == ["Harita", "Yakın"]
    _dogru(p, "harita", "Yakın")
    kart.locator("button[data-v=uydu]").tap()
    _dogru(p, "uydu", "Yakın")
    kart.locator("button[data-v=osm]").tap()
    _dogru(p, "harita", "Yakın")
    kart.locator("button[data-v=c]").tap()
    _dogru(p, "harita", "Çevre")
    kart.locator("button[data-z='1']").tap()
    p.wait_for_timeout(300)
    _dogru(p, "harita", "Çevre")
    kart.locator("button[data-v=uydu]").tap()
    kart.locator("button[data-v=y]").tap()
    _dogru(p, "uydu", "Yakın")
    # Büyük harita: aynı düğmeler, kapatınca seçim karta geçer
    kart.locator("button[data-z=b]").tap()
    d = p.locator("#hd")
    p.wait_for_function("() => { const i = [...document.querySelectorAll('#hdm .leaflet-tile-pane img')]; return i.length && i.every(x => x.src.includes('arcgisonline')) }")
    assert d.locator("button[aria-pressed=true]").all_text_contents() == ["Uydu", "Yakın"]  # karttaki seçimle açılır
    d.locator("button[data-v=osm]").tap()
    p.wait_for_function("() => { const i = [...document.querySelectorAll('#hdm .leaflet-tile-pane img')]; return i.length && i.every(x => x.src.includes('openstreetmap')) }")
    assert d.locator("button[aria-pressed=true]").all_text_contents() == ["Harita", "Yakın"]
    assert d.locator(".ket").text_content() == "Harita"
    d.locator(".kapat").tap()
    _dogru(p, "harita", "Yakın")
    c.close()


def test_harita_yuklenirken_basilan_dugme_kaybolmaz(site, tarayici):
    """Telefonda harita geç yüklenir. O sırada basılan düğme yok sayılmamalı: harita o seçimle açılmalı."""
    c, p = _sayfa(tarayici, site, konum_gecikme=3)
    kart = p.locator(".hr.md")
    assert kart.locator(".leaflet-container").count() == 0  # henüz kurulmadı
    kart.locator("button[data-v=uydu]").tap()
    assert kart.locator("button[aria-pressed=true]").all_text_contents() == ["Uydu", "Yakın"]
    assert kart.locator(".ket").text_content() == "Uydu görüntüsü"
    _dogru(p, "uydu", "Yakın")
    kart.locator("button[data-v=osm]").tap()
    _dogru(p, "harita", "Yakın")
    c.close()
