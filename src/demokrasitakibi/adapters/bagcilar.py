"""Bağcılar Belediyesi: birleşim başına "Meclis Karar Özetleri" sayfaları.

Liste: https://www.bagcilar.bel.tr/Parliament/GetList?type=2&page=N (sayfa başına 10, ~40 sayfa, 2007–2026)
Ayrıntı: /Parliament/detail/{id}?type=2 → "KARAR NO 163 <özet>" bölümleri.
"""
from __future__ import annotations

import re
from typing import Iterator

from ..metin import tarih_cevir
from ..models import Karar
from .base import Adaptor
from .ortak import baglantilar, bol_kararlar, html_metin

TABAN = "https://www.bagcilar.bel.tr"


class BagcilarAdaptor(Adaptor):
    yeniden_eskiye = True
    toplu = True

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = 1
        while True:
            s = self.getir_metin(f"{TABAN}/Parliament/GetList?type=2&page={sayfa}")
            linkler = baglantilar(s, TABAN, r"/Parliament/detail/\d+")
            if not linkler:
                break
            for url, ad in linkler:
                yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad,
                            tarih=tarih_cevir(ad),
                            ham={"oturum": ad, "ozet_mi": True})
            m = re.search(r'id="totalpage"[^>]*value="(\d+)"', s)
            if not m or sayfa >= int(m.group(1)):
                break
            sayfa += 1

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        metin = html_metin(self.getir_metin(karar.kaynak_url))
        i = metin.find("KARAR ÖZETLERİ")
        if i >= 0:
            metin = metin[i:]
        metin = re.split(r"\n\s*(?:​)?Bağcıları Cebinize", metin)[0]
        parcalar = bol_kararlar(karar, metin, r"KARAR\s+NO\s*:?\s*(?P<no>\d{1,4})\b")
        for p in parcalar:
            if p is not karar:
                p.tarih = karar.tarih  # özetlerin içindeki tarihler başka işlemlere ait olabilir
                p.kaynak_id = f"{karar.tarih}/{p.karar_no}"
                p.metin = re.sub(r"^KARAR\s+NO\s*:?\s*\d+\s*", "", p.metin)
                p.baslik = p.konu = p.metin[:300]
        return parcalar
