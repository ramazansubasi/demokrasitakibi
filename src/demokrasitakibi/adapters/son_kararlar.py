"""Yalnızca son kararlarını listeleyen belediyeler.

Bu sitelerde arşiv sayfası yok ya da bulunamadı; günlük toplama yeni kararları
yakaladıkça havuzda geçmiş birikir.

- Bakırköy: https://www.bakirkoy.bel.tr/meclis-kararlari, karar başına PDF; dosya adı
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

    def kararlari_listele(self) -> Iterator[Karar]:
        s = self.getir_metin(self.SAYFA)
        for url, _ in baglantilar(s, self.SAYFA, r"/storage/app/media/.+\.pdf$"):
            ad = urllib.parse.unquote(url.rsplit("/", 1)[1])[:-4]
            m = re.match(r"(\d{1,4})-(.*?)-?(\d{2})(\d{2})(\d{4})$", ad)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=self.SAYFA,
                        karar_no=int(m.group(1)) if m else None,
                        tarih=f"{m.group(5)}-{m.group(4)}-{m.group(3)}" if m else None,
                        baslik=(m.group(2) if m else ad).replace("-", " "),
                        belgeler=[Belge(url=url, dosya_adi=ad + ".pdf")])
