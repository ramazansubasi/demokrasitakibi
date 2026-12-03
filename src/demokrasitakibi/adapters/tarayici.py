"""Sayfası yalnızca gerçek tarayıcıda çalışan kaynaklar için ince Playwright katmanı.

Sarıyer, Kartal ve Çekmeköy kararlarını JavaScript ile çizilen sayfalarda
yayımlıyor. Bu kaynaklar sitenin herkese açık sayfası bir ziyaretçi gibi
açılarak okunur: sayfa kendi isteklerini yapar, adaptör yalnızca sayfanın
gösterdiğini ya da yüklediğini alır. CAPTCHA gibi insan doğrulaması isteyen
kaynaklar bu yolla toplanmaz.

Kurulum: `pip install -e .[tarayici]` ve `python -m playwright install chromium`.
`DT_CHROMIUM` ortam değişkeni hazır kurulu bir Chromium'u gösterebilir.
"""
from __future__ import annotations

import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

# Yanıt başlıklarından tarayıcıya iletilmeyenler (gövde urllib tarafından zaten açılmış olur)
_ATLANAN_BASLIKLAR = {"content-encoding", "transfer-encoding", "content-length", "connection"}


class TarayiciOturumu:
    """Chromium'u açar; `aracili` adreslerle başlayan istekleri Python üzerinden geçirir.

    Bazı belediye sunucuları (ör. Çekmeköy'ün Saysis portalı) sertifika zincirindeki
    ara sertifikayı göndermiyor. Chromium bunu her ortamda tamamlayamıyor; bu
    adreslere giden istekler `http.ssl_baglami` ile (eksik ara sertifika eklenmiş,
    doğrulama açık) Python'dan yapılır ve yanıt tarayıcıya verilir.
    """

    def __init__(self, aracili: tuple[str, ...] = ()):
        from playwright.sync_api import sync_playwright  # isteğe bağlı bağımlılık

        self._pw = sync_playwright().start()
        yol = os.environ.get("DT_CHROMIUM")
        try:
            self._b = self._pw.chromium.launch(executable_path=yol) if yol else self._pw.chromium.launch()
            self.baglam = self._b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
            self.sayfa = self.baglam.new_page()
            for onek in aracili:
                self.baglam.route(onek + "**", self._aracilik)
        except Exception:
            self._pw.stop()
            raise

    def _aracilik(self, route) -> None:
        from ..http import ssl_baglami

        r = route.request
        basliklar = {k: v for k, v in r.headers.items() if not k.startswith(":")}
        istek = urllib.request.Request(r.url, data=r.post_data_buffer, method=r.method, headers=basliklar)
        try:
            try:
                yanit = urllib.request.urlopen(istek, timeout=90, context=ssl_baglami())
                durum, govde, hdr = yanit.status, yanit.read(), yanit.headers
            except urllib.error.HTTPError as e:
                durum, govde, hdr = e.code, e.read(), e.headers
        except Exception as e:
            log.warning("tarayıcı isteği yapılamadı %s: %s", r.url, e)
            try:
                route.abort()
            except Exception:
                pass
            return
        log.debug("aracılık %s %s → %s %s", r.method, r.url, durum, hdr.get("Content-Type"))
        cikti: dict[str, str] = {}
        for k, v in hdr.items():
            if k.lower() in _ATLANAN_BASLIKLAR:
                continue
            cikti[k] = cikti[k] + "\n" + v if k in cikti else v
        try:
            route.fulfill(status=durum, headers=cikti, body=govde)
        except Exception:
            pass  # sayfa bu arada kapandı

    def kapat(self) -> None:
        try:
            self._b.close()
        finally:
            self._pw.stop()
