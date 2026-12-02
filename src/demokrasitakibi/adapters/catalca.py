"""Çatalca Belediyesi: tek HTML sayfasında tüm kararlar.

Kaynak: https://catalca.bel.tr/belgeler/meclis-kararlari
2 Aralık 2026'da incelendi: 886 karar, 2014–2026. Her karar bir kart:
    <div class="aski-content-frame" onclick="return openPdfViewer("PDF", "KONU", ...)">
      <div class="aski-date">... 27.11.2026 - 10:33</div>
      <div class="aski-date-content">KONU</div>
Silivri aynı site altyapısını kullanıyor ama orada yalnızca son kararlar var.

Karttaki tarih çoğunlukla yükleme zamanı; gerçek karar tarihi PDF'teki
"Karar Tarihi" alanından alınır, bulunamazsa karttaki tarih kullanılır.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

KART = re.compile(
    r'openPdfViewer\("([^"]+)",\s*"([^"]*)".*?calendar_today\s*</span>([^<]+)</div>'
    r'\s*<div class="aski-date-content">([^<]*)', re.S)


class CatalcaAdaptor(Adaptor):
    SAYFA = "https://catalca.bel.tr/belgeler/meclis-kararlari"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = self.ayarlar.get("sayfa", self.SAYFA)
        taban = re.match(r"https?://[^/]+", sayfa).group(0)
        s = html.unescape(self.getir_metin(sayfa))
        for pdf, _, tarih, konu in KART.findall(s):
            pdf = pdf.split("#", 1)[0]
            url = pdf if pdf.startswith("http") else taban + pdf
            konu = bosluk(konu)
            yield Karar(
                belediye=self.belediye,
                kaynak_id=pdf,
                baslik=konu,
                konu=konu,
                ham={"yayin_tarihi": tarih_cevir(tarih), "pdf": url},
                kaynak_url=sayfa,
                belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
            )
