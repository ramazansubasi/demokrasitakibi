"""Adalar Belediyesi: yıl başına bir WordPress sayfası, kararların tam metni sayfada.

Kaynak: https://adalar.bel.tr/meclis-kararlari (+ /page/2/), 2006–2026.
Her yıl sayfasında kararlar "Karar No : 2026/47  Karar Tarihi : 06.07.2026" başlıklarıyla sıralanır.
"""
from __future__ import annotations

import re
from typing import Iterator

from ..models import Karar
from .base import Adaptor
from .ortak import baglantilar, bol_kararlar, html_metin

BASLIK = r"Karar\s+No\s*:\s*(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})"


class AdalarAdaptor(Adaptor):
    SAYFA = "https://adalar.bel.tr/meclis-kararlari/"
    yeniden_eskiye = True
    toplu = True

    def kararlari_listele(self) -> Iterator[Karar]:
        yillar: dict[int, str] = {}
        for i in range(1, 6):
            url = self.SAYFA if i == 1 else f"{self.SAYFA}page/{i}/"
            try:
                s = self.getir_metin(url)
            except Exception:
                break
            yeni = {int(re.search(r"/(\d{4})-yili", a).group(1)): a
                    for a, _ in baglantilar(s, url, r"meclis-kararlari/\d{4}-yili")}
            if not set(yeni) - set(yillar):
                break
            yillar.update(yeni)
        son_yil = max(yillar) if yillar else 0
        for yil in sorted(yillar, reverse=True):
            yield Karar(belediye=self.belediye, kaynak_id=yillar[yil], baslik=f"{yil} yılı meclis kararları",
                        kaynak_url=yillar[yil],
                        ham={"yil": yil, "degisebilir": yil >= son_yil - 1})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        # Sayfa yalnızca işlenecekse indirilir (işlenmiş eski yıllar atlanır)
        metin = html_metin(self.getir_metin(karar.kaynak_url))
        parcalar = bol_kararlar(karar, metin, BASLIK)
        for p in parcalar:
            if p is not karar:
                p.kaynak_id = f"{karar.ham['yil']}/{p.karar_no}"
                p.baslik = f"Adalar Belediye Meclisi kararı {karar.ham['yil']}/{p.karar_no}"
        return parcalar
