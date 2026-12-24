"""Belediye sitelerine nazik HTTP istekleri (yeniden deneme + kimlik bildiren User-Agent)."""
from __future__ import annotations

import json
import ssl
import time
from functools import lru_cache
from importlib import resources
import urllib.parse
import urllib.request

USER_AGENT = "demokrasitakibi/0.1 (+https://github.com/ramazansubasi/demokrasitakibi)"


def _quote_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    # Zaten kodlanmış (%C4%B0) yolları ikinci kez kodlama
    return urllib.parse.urlunsplit(p._replace(path=urllib.parse.quote(p.path, safe="/%")))


@lru_cache(maxsize=1)
def ssl_baglami() -> ssl.SSLContext:
    """Sistem kökleri + bazı belediye sunucularının göndermediği ara sertifikalar.

    Esenyurt ve Çekmeköy (webportal) sunucuları zincirdeki Sectigo ara sertifikasını
    göndermiyor. Tarayıcılar bunu sertifikadaki AIA adresinden kendisi tamamlar,
    urllib tamamlamaz ve "unable to get local issuer certificate" hatası verir.
    Ara sertifikayı yanımızda taşıyoruz. Doğrulama yine güvenilir köke kadar
    yapılır, yani denetim gevşetilmiyor.
    """
    ctx = ssl.create_default_context()
    pem = resources.files("demokrasitakibi").joinpath("data/ara_sertifikalar.pem")
    ctx.load_verify_locations(cadata=pem.read_text(encoding="ascii"))
    return ctx


def get(url: str, *, tries: int = 3, timeout: int = 60, wait: float = 2.0) -> bytes:
    url = _quote_url(url)
    err: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            govde = urllib.request.urlopen(req, timeout=timeout, context=ssl_baglami()).read()
            if not govde:   # yoğun anda 200 koduyla boş sayfa dönen siteler var; boş sayfa "karar yok" sanılmasın
                raise ValueError("boş yanıt")
            return govde
        except Exception as e:  # ağ hataları tek tip ele alınır
            err = e
            time.sleep(wait * (i + 1))
    raise RuntimeError(f"{url} alınamadı: {err}")


def post(url: str, veri: bytes, *, headers: dict | None = None, tries: int = 3, timeout: int = 60,
         wait: float = 2.0) -> bytes:
    err: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=veri, method="POST",
                                         headers={"User-Agent": USER_AGENT, **(headers or {})})
            return urllib.request.urlopen(req, timeout=timeout, context=ssl_baglami()).read()
        except Exception as e:
            err = e
            time.sleep(wait * (i + 1))
    raise RuntimeError(f"{url} alınamadı: {err}")


def post_json(url: str, govde) -> object:
    """JSON gövdeli POST; JSON yanıt döndürür (GraphQL ve e-belediye API'leri için)."""
    return json.loads(post(url, json.dumps(govde).encode(), headers={"Content-Type": "application/json"}))


def get_text(url: str, **kw) -> str:
    return get(url, **kw).decode("utf-8", errors="replace")


def get_json(url: str, **kw):
    return json.loads(get(url, **kw))
