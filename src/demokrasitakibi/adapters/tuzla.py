"""Tuzla Belediyesi: sayfalı JSON API.

Önceki demokrasitakip (yalnızca Tuzla) projesindeki fetch.py'den taşındı.
Aynı API altyapısını kullanan başka belediyeler için `taban_url` ve
`yol` ayarlarıyla yeniden kullanılabilir.
"""
from __future__ import annotations

import re
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor


def _tarih(s: str | None) -> str | None:
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


class TuzlaAdaptor(Adaptor):
    VARSAYILAN_TABAN = "https://www.tuzla.bel.tr"
    VARSAYILAN_YOL = "/api/public/kurumsal/meclis-encumen/meclis-kararlari"
    yeniden_eskiye = True  # API en yeni kararları ilk sayfada veriyor (02.12.2026'da doğrulandı)

    def kararlari_listele(self) -> Iterator[Karar]:
        taban = self.ayarlar.get("taban_url", self.VARSAYILAN_TABAN).rstrip("/")
        yol = self.ayarlar.get("yol", self.VARSAYILAN_YOL)
        sayfa = 1
        while True:
            d = self.getir(f"{taban}{yol}?limit=100&page={sayfa}")
            for r in d.get("data", []):
                belgeler = []
                for doc in r.get("documents") or []:
                    url = doc["url"] if isinstance(doc, dict) else doc
                    if url.startswith("/"):
                        url = taban + url
                    ad = doc.get("filename", "") if isinstance(doc, dict) else url.rsplit("/", 1)[-1]
                    belgeler.append(Belge(url=url, dosya_adi=ad))
                baslik = r.get("title", "")
                m = re.search(r"-\s*(\d{1,4})\s*$", baslik)
                yield Karar(
                    belediye=self.belediye,
                    kaynak_id=str(r["id"]),
                    baslik=baslik,
                    tarih=_tarih(r.get("meetingDate")) or _tarih(baslik),
                    karar_no=int(m.group(1)) if m else None,
                    kaynak_url=f"{taban}/{r['slug']}" if r.get("slug") else "",
                    belgeler=belgeler,
                    ham=r,
                )
            if not d.get("pagination", {}).get("hasMore"):
                break
            sayfa += 1
