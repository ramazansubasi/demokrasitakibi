"""Başakşehir Belediyesi: tek sayfada tüm meclis karar özetleri.

Kaynak: https://www.basaksehir.bel.tr/meclis-karar-ozetleri (~2016–2026).
Her özet "05.11.2026 2026/52 <özet ve oylama sonucu>" biçiminde.
Tam metin değil, belediyenin yayımladığı özettir (ham.ozet_mi = True).
"""
from __future__ import annotations

from typing import Iterator

from ..models import Karar
from .base import Adaptor
from .ortak import bol_kararlar, html_metin

OZET = r"(?P<tarih>\d{2}\.\d{2}\.\d{4})\s+(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})\b"


class BasaksehirAdaptor(Adaptor):
    SAYFA = "https://www.basaksehir.bel.tr/meclis-karar-ozetleri"
    toplu = True

    def kararlari_listele(self) -> Iterator[Karar]:
        metin = html_metin(self.getir_metin(self.SAYFA))
        i = metin.find("MECLİS KARAR ÖZETLERİ", metin.find("MECLİS KARAR ÖZETLERİ") + 1)
        yield Karar(belediye=self.belediye, kaynak_id=self.SAYFA, kaynak_url=self.SAYFA,
                    metin=metin[max(i, 0):], ham={"degisebilir": True, "ozet_mi": True})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        import re
        parcalar = bol_kararlar(karar, metin, OZET)
        for p in parcalar:
            if p is karar:
                continue
            yil = re.match(OZET, p.metin).group("yil")
            p.kaynak_id = f"{yil}/{p.karar_no}"
            # Özetten sonraki yıl/ay başlıklarını at
            p.metin = re.split(r"\n\s*\d{4} YILI ", p.metin)[0]
            p.baslik = p.konu = re.sub(OZET, "", p.metin, count=1).strip()[:300]
        return parcalar
