"""Ataşehir Belediyesi: sayfalı liste → karar sayfası → PDF.

Liste: https://www.atasehir.bel.tr/kurumsal/liste/meclis-kararlari?page=N (15/sayfa, 2017–2026)
Bağlantı metni "05.11.2026 tarihli ve 2026/107 sayılı karar"; PDF karar sayfasında (/upload/files/...pdf).
Maltepe'nin ana sitesi aynı yazılımı kullanıyor (ayarlar.taban ile).
"""
from __future__ import annotations

import re
from typing import Iterator

from ..metin import tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor
from .ortak import baglantilar


class AtasehirAdaptor(Adaptor):
    TABAN = "https://www.atasehir.bel.tr"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        taban = self.ayarlar.get("taban", self.TABAN)
        sayfa = 1
        while True:
            s = self.getir_metin(f"{taban}/kurumsal/liste/meclis-kararlari?page={sayfa}")
            kararlar = baglantilar(s, taban, r"/kurumsal/meclis-kararlari/[^?#]+$")
            if not kararlar:
                break
            for url, ad in kararlar:
                m = re.search(r"(\d{4})\s*/\s*0*(\d+)", ad)
                yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad,
                            tarih=tarih_cevir(ad), karar_no=int(m.group(2)) if m else None)
            sayfa += 1

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        s = self.getir_metin(karar.kaynak_url)
        m = re.search(r'href="([^"]*/upload/files/[^"]+\.pdf)"', s, re.I)
        if m:
            from ..topla import belge_metni
            taban = self.ayarlar.get("taban", self.TABAN)
            url = m.group(1) if m.group(1).startswith("http") else taban + m.group(1)
            karar.belgeler = [Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])]
            metin = belge_metni(url, self.belediye)
        karar.metin = metin
        return [karar]
