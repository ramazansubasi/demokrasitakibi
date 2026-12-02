"""Sultangazi Belediyesi: sayfalı HTML tablo.

Kaynak: https://www.sultangazi.bel.tr/meclis-kararlari?page=N
2 Aralık 2026'da incelendi: 1.077 karar, 2011–2026, sayfa başına 25.
Satırlar: karar no, tarih, konu, karar türü, PDF (/uploads/ebys-council-decisions/N.pdf).
PDF'ler taranmış görüntü (metin katmanı yok); metin için OCR gerekecek,
şimdilik konu ve tür listeden geliyor.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

SATIR = re.compile(
    r'<td data-label="Karar No">\s*(\d*)\s*</td>\s*<td data-label="Tarih">([^<]*)</td>\s*'
    r'<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>', re.S)


class SultangaziAdaptor(Adaptor):
    SAYFA = "https://www.sultangazi.bel.tr/meclis-kararlari"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        taban = self.ayarlar.get("sayfa", self.SAYFA)
        sayfa = 1
        while True:
            s = self.getir_metin(f"{taban}?page={sayfa}")
            satirlar = SATIR.findall(s)
            if not satirlar:
                break
            for no, tarih, konu, tur, belge in satirlar:
                konu = bosluk(html.unescape(re.sub(r"<[^>]+>", " ", konu)))
                tur = bosluk(html.unescape(re.sub(r"<[^>]+>", " ", tur)))
                m = re.search(r'href="([^"]+\.pdf)"', belge)
                url = html.unescape(m.group(1)) if m else ""
                tarih = tarih_cevir(tarih)
                yield Karar(
                    belediye=self.belediye,
                    kaynak_id=url or f"{tarih}-{no}",
                    baslik=konu,
                    konu=konu,
                    tarih=tarih,
                    karar_no=int(no) if no else None,
                    kaynak_url=f"{taban}?page={sayfa}",
                    belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])] if url else [],
                    ham={"tur": tur},
                )
            sayfa += 1
