"""Karar başına PDF listeleyen belediyeler.

- Bakırköy: https://www.bakirkoy.bel.tr/meclis-kararlari, sayfa başına 20 karar
  (/meclis-kararlari/2, /3 ... yeniden eskiye, 2013'e kadar ~70 sayfa); dosya adı
  "75-mali-hizmetler-mudurlugu-...-21102026.pdf" (no, konu, tarih).

Silivri'nin ana sayfasındaki "Meclis Kararları" bölümü incelendi: belgeler karar değil,
toplantı gündemi; bu yüzden adaptör yok.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor
from .ortak import baglantilar


class BakirkoyAdaptor(Adaptor):
    SAYFA = "https://www.bakirkoy.bel.tr/meclis-kararlari"
    yeniden_eskiye = True

    EN_COK_SAYFA = 500

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen = set()
        for sayfa in range(1, self.EN_COK_SAYFA):
            adres = self.SAYFA if sayfa == 1 else f"{self.SAYFA}/{sayfa}"
            yeni = [u for u, _ in baglantilar(self.getir_metin(adres), self.SAYFA, r"/storage/app/media/.+\.pdf$")
                    if u not in gorulen]
            if not yeni:
                break  # son sayfadan sonrası boş ya da ilk sayfayı yineliyor
            gorulen.update(yeni)
            yield from self._kararlar(yeni)

    def _kararlar(self, urller: list[str]) -> Iterator[Karar]:
        for url in urller:
            ad = urllib.parse.unquote(url.rsplit("/", 1)[1])[:-4]
            m = re.match(r"(\d{1,4})-(.*?)-?(\d{2})(\d{2})(\d{4})$", ad)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=self.SAYFA,
                        karar_no=int(m.group(1)) if m else None,
                        tarih=f"{m.group(5)}-{m.group(4)}-{m.group(3)}" if m else None,
                        baslik=(m.group(2) if m else ad).replace("-", " "),
                        belgeler=[Belge(url=url, dosya_adi=ad + ".pdf")])
