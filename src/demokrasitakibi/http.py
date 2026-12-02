"""Belediye sitelerine nazik HTTP istekleri (yeniden deneme + kimlik bildiren User-Agent)."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

USER_AGENT = "demokrasitakibi/0.1 (+https://github.com/ramazansubasi/demokrasitakibi)"


def _quote_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    # Zaten kodlanmış (%C4%B0) yolları ikinci kez kodlama
    return urllib.parse.urlunsplit(p._replace(path=urllib.parse.quote(p.path, safe="/%")))


def get(url: str, *, tries: int = 3, timeout: int = 60, wait: float = 2.0) -> bytes:
    url = _quote_url(url)
    err: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:  # ağ hataları tek tip ele alınır
            err = e
            time.sleep(wait * (i + 1))
    raise RuntimeError(f"{url} alınamadı: {err}")


def get_text(url: str, **kw) -> str:
    return get(url, **kw).decode("utf-8", errors="replace")


def get_json(url: str, **kw):
    return json.loads(get(url, **kw))
