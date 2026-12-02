"""Eyüpsultan Belediyesi: yıl → ay → karar sayfası, kararın tam metni HTML.

Kaynak: https://eyupsultan.bel.tr/tr/main/pages/meclis-kararlari/28 (2014–2026).
Karar sayfası: /tr/main/pages/2026-124/2907, başlık "2026/124".
"""
from __future__ import annotations

import re
from typing import Iterator

from ..models import Karar
from .base import Adaptor
from .ortak import baglantilar, html_metin

TABAN = "https://eyupsultan.bel.tr"


class EyupsultanAdaptor(Adaptor):
    SAYFA = TABAN + "/tr/main/pages/meclis-kararlari/28"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        kok = self.getir_metin(self.SAYFA)
        yillar = baglantilar(kok, TABAN, r"/tr/main/pages/\d{4}-yili-meclis-kararlari/\d+")
        yillar.sort(key=lambda x: re.search(r"/(\d{4})-yili", x[0]).group(1), reverse=True)
        for yil_url, _ in yillar:
            aylar = baglantilar(self.getir_metin(yil_url), TABAN,
                                r"/tr/main/pages/\d{4}-[a-z0-9-]*meclis-kararlari/\d+")
            aylar = [a for a in aylar if "-yili-meclis-kararlari" not in a[0] or "olaganustu" in a[0]]
            # sayfa kimliği yayın sırasını verir: yeniden eskiye
            aylar.sort(key=lambda x: int(x[0].rsplit("/", 1)[1]), reverse=True)
            for ay_url, _ in aylar:
                ay_sayfa = self.getir_metin(ay_url)
                # Ay sayfasında her kararın başlığı: "2026/123 Eyüpsultan Belediyesi 2027 yılı ... Paylaş"
                basliklar = dict(re.findall(r"(\d{4}/\d+)\s+(.+?)\s+Paylaş", html_metin(ay_sayfa).replace("\n", " ")))
                kararlar = baglantilar(ay_sayfa, TABAN, r"/tr/main/pages/\d{4}-\d+/\d+$")
                kararlar.sort(key=lambda x: int(x[0].rsplit("/", 1)[1]), reverse=True)
                for url, ad in kararlar:
                    m = re.search(r"(\d{4})\s*/\s*(\d+)", ad) or re.search(r"/(\d{4})-(\d+)/", url)
                    konu = basliklar.get(f"{m.group(1)}/{m.group(2)}", "")[:300]
                    yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, konu=konu,
                                baslik=konu or f"Eyüpsultan Belediye Meclisi kararı {m.group(1)}/{m.group(2)}",
                                karar_no=int(m.group(2)), ham={"yil": int(m.group(1))})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        s = self.getir_metin(karar.kaynak_url)
        i = s.find("page-content sub-content")
        j = s.find("<!-- /End Page Content", i)
        karar.metin = html_metin(s[s.find(">", i) + 1: j if j > 0 else None]) if i >= 0 else ""
        return [karar]
