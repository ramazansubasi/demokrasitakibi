"""Fatih Belediyesi: yıl/ay listesi → karar sayfası → PDF.

Kaynak: https://www.fatih.bel.tr/tr/main/meclis_kararlar?yil=2026&ay=10 (2010–2026).
Karar sayfası /tr/main/meclis_kararlar/2026156/1266 (başlık "2026/156"), PDF'i bir
Google Docs görüntüleyici iframe'i içinde: /webfiles/fotograf/kararlar/1266-2026156-....pdf
"""
from __future__ import annotations

import datetime
import re
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor
from .ortak import baglantilar

TABAN = "https://www.fatih.bel.tr"


class FatihAdaptor(Adaptor):
    ILK_YIL = 2010
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        bugun = datetime.date.today()
        for yil in range(bugun.year, self.ILK_YIL - 1, -1):
            for ay in range(12, 0, -1):
                if (yil, ay) > (bugun.year, bugun.month):
                    continue
                s = self.getir_metin(f"{TABAN}/tr/main/meclis_kararlar?yil={yil}&ay={ay}")
                kararlar = baglantilar(s, TABAN, r"/tr/main/meclis_kararlar/\d+/\d+$")
                kararlar.sort(key=lambda x: int(x[0].rsplit("/", 1)[1]), reverse=True)
                for url, ad in kararlar:
                    m = re.search(r"(\d{4})\s*/\s*(\d+)", ad)
                    yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url,
                                baslik=f"Fatih Belediye Meclisi kararı {ad}",
                                karar_no=int(m.group(2)) if m else None,
                                ham={"yil": yil, "ay": ay})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        # PDF adresi yalnızca karar sayfasında; işlenecek kararlar için indirilir
        s = self.getir_metin(karar.kaynak_url)
        m = re.search(r"(https?://[^\"'&]*?/webfiles/fotograf/kararlar/[^\"'&]+?\.pdf)", s, re.I)
        if m:
            from ..topla import belge_metni
            karar.belgeler = [Belge(url=m.group(1), dosya_adi=m.group(1).rsplit("/", 1)[-1])]
            metin = belge_metni(m.group(1), self.belediye)
        karar.metin = metin
        return [karar]
