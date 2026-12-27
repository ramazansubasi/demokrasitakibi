"""Ana sayfa "Tüm iller"dir; İstanbul dahil her il kendi adresinde (#istanbul) ayrı sayfadır.

Logo, geri tuşu ve adressiz açılış, daha önce bakılan yer ne olursa olsun ana sayfaya götürmeli.
"""
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from demokrasitakibi.depo import Depo  # noqa: E402
from demokrasitakibi.models import Karar  # noqa: E402
from demokrasitakibi.site import disa_aktar  # noqa: E402

KOK = Path(__file__).resolve().parents[1]


class _Sessiz(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture
def kok(tmp_path):
    db = tmp_path / "k.sqlite"
    depo = Depo(db)
    depo.kaydet(Karar(belediye="istanbul-tuzla", kaynak_id="a", tarih="2026-11-05", konu="Tuzla bütçesi"))
    depo.kaydet(Karar(belediye="ankara-cankaya", kaynak_id="b", tarih="2026-11-04", konu="Çankaya bütçesi"))
    depo.db.close()
    out = tmp_path / "site"
    disa_aktar(db, out, konum_onbellegi=tmp_path / "bos", konum_tohumu=tmp_path / "bos")
    for f in (KOK / "site").iterdir():
        if f.is_file():
            (out / f.name).write_bytes(f.read_bytes())
    sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Sessiz, directory=str(out)))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{sunucu.server_address[1]}/"
    sunucu.shutdown()


def test_ana_sayfa_tum_iller(kok):
    with sync_api.sync_playwright() as pw:
        yol = os.environ.get("CHROMIUM_YOLU")
        b = pw.chromium.launch(**({"executable_path": yol} if yol else {}))
        p = b.new_context(**pw.devices["Galaxy S9+"]).new_page()

        def bekle(ad):
            p.wait_for_function("ad => document.querySelector('#ad').textContent===ad", arg=ad)
            # listedeki kararlar da o yerin olmalı
            n = 2 if ad == "Tüm iller" else 1
            p.wait_for_function("n => document.querySelectorAll('#tl article').length===n", arg=n)
            assert p.title().startswith(ad.removesuffix(" ilçesi"))

        # eski sürümün hatırladığı yer ana sayfayı değiştirmez
        p.goto(kok)
        p.evaluate("localStorage.setItem('mahallem','istanbul')")
        p.reload()
        bekle("Tüm iller")
        # İstanbul ana sayfadan bağlantıyla açılan ayrı bir sayfa
        p.click("#side a[href='#istanbul']")
        bekle("İstanbul")
        assert p.url.endswith("#istanbul")
        # geri tuşu ve adressiz yeniden açılış
        p.go_back()
        bekle("Tüm iller")
        p.goto(kok + "#istanbul")
        bekle("İstanbul")
        p.goto("about:blank")
        p.goto(kok)
        bekle("Tüm iller")
        # logo, ilden ve ilçeden
        for yer, ad in (("istanbul", "İstanbul"), ("tuzla", "Tuzla ilçesi")):
            p.goto(kok + "#" + yer)
            bekle(ad)
            p.click("#ana")
            bekle("Tüm iller")
            assert "#" not in p.url
        # tanınmayan adres ve bulunamayan karar da İstanbul'a değil ana sayfaya bağlanır
        p.goto(kok + "#boyle-bir-yer-yok")
        bekle("Tüm iller")
        p.goto(kok + "#karar/istanbul-tuzla:000000000000")
        p.wait_for_function("document.querySelector('#ad').textContent==='Karar bulunamadı'")
        assert p.inner_text("#more") == "Bütün illerdeki kararlar"
        b.close()
