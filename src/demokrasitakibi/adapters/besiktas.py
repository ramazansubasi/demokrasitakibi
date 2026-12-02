"""Beşiktaş Belediyesi: sitenin kullandığı açık JSON API.

Kaynak: https://webbackend.besiktasplus.app/api/councilDecisions/list
(www.besiktas.bel.tr/kurumsal/belediye-meclisi/meclis-kararlari/ sayfası bunu okur).
2 Aralık 2026'da incelendi: 1.145 karar, 2006–2026, her karar için bir PDF.

Kayıt biçimi (alan adındaki yazım hatası kaynağın kendisinde):
    {"data": [{"year": 2026, "months": [{"month": 1, "monthName": "Ocak",
      "decinions": [{"id": 1188, "title": "2026-1", "fileUrl": "https://...pdf"}]}]}]}

Listede gün yok; tarih ve konu PDF metninden çıkarılır (topla.py).
"""
from __future__ import annotations

import re
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor


class BesiktasAdaptor(Adaptor):
    API = "https://webbackend.besiktasplus.app/api/councilDecisions/list"
    SAYFA = "https://www.besiktas.bel.tr/kurumsal/belediye-meclisi/meclis-kararlari/"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        d = self.getir(self.ayarlar.get("api", self.API))
        # Kaynak yılları yeniden eskiye, ayları ve kararları eskiden yeniye veriyor;
        # artımlı toplama için hepsini yeniden eskiye çeviriyoruz.
        for yil in sorted(d.get("data", []), key=lambda y: y.get("year") or 0, reverse=True):
            for ay in sorted(yil.get("months", []), key=lambda a: a.get("month") or 0, reverse=True):
                kararlar = ay.get("decinions") or ay.get("decisions") or []
                for r in sorted(kararlar, key=lambda r: r.get("id") or 0, reverse=True):
                    baslik = (r.get("title") or "").strip()
                    m = re.search(r"-\s*(\d+)\s*$", baslik)
                    url = r.get("fileUrl") or ""
                    yield Karar(
                        belediye=self.belediye,
                        kaynak_id=str(r["id"]),
                        baslik=f"Meclis Kararı {baslik}",
                        karar_no=int(m.group(1)) if m else None,
                        kaynak_url=self.SAYFA,
                        belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])] if url else [],
                        ham={"yil": yil.get("year"), "ay": ay.get("month"), **r},
                    )
