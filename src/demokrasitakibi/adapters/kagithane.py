"""Kağıthane Belediyesi: yıllık meclis kararı sayfaları.

Kaynak: https://www.kagithane.istanbul (eski kagithane.bel.tr adresinin
sertifikasının süresi 8 Haziran 2026'da doldu; düz HTTP de buraya yönlendiriyor).
3 Aralık 2026'da incelendi: 2019–2026 için her yılın tek sayfası var, ör.
    /kagithane_belediyesi/meclis-2026/2026-Meclis-Kararlari/672/0/0
Her karar bir kart:
    <div class="item"><a href="/images/meclisler/Meclis-kararlari/2026/Meclis-karari-89.pdf">
      <div class="Mec-En"><span>TARİH </span>08 Ekim 2026</div>
      <div class="Mec-En"><span>KARAR NO </span>89</div>
      <div class="Mec-En"><span>KARAR ÖZET </span>Mali Yılı Bütçesi</div></a>...
Belge çoğunlukla taranmış JPEG'dir (OCR ile okunur), bazen PDF.
Yıl sayfalarının listesi her sayfadaki menüden bulunur; yeni yıl eklenince
adaptör onu kendiliğinden görür.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

YIL_SAYFASI = re.compile(r'href="(?:https?://[^/"]+)?(/kagithane_belediyesi/meclis[^"]*/(\d{4})-Meclis-Kararlari/\d+/0/0)"')
HREF = re.compile(r'href="([^"]+\.(?:pdf|jpe?g|png))"', re.I)


def _alan(kart: str, ad: str) -> str:
    m = re.search(r"<span>\s*" + ad + r"\s*</span>([^<]*)", kart)
    return bosluk(html.unescape(m.group(1))) if m else ""


class KagithaneAdaptor(Adaptor):
    TABAN = "https://www.kagithane.istanbul"
    BASLANGIC = "/kagithane_belediyesi/meclis-2026/2026-Meclis-Kararlari/672/0/0"
    yeniden_eskiye = True

    def yil_sayfalari(self, ilk: str) -> list[tuple[int, str]]:
        yollar = {int(y): yol for yol, y in YIL_SAYFASI.findall(ilk)}
        return sorted(yollar.items(), reverse=True)

    def kararlari_listele(self) -> Iterator[Karar]:
        taban = self.ayarlar.get("taban", self.TABAN)
        ilk = self.getir_metin(taban + self.ayarlar.get("baslangic", self.BASLANGIC))
        for yil, yol in self.yil_sayfalari(ilk):
            sayfa = taban + yol
            for kart in self.getir_metin(sayfa).split('class="item"')[1:]:
                belge = HREF.search(kart)
                no = _alan(kart, "KARAR NO")
                if not belge or not no:
                    continue
                url = belge.group(1)
                url = url if url.startswith("http") else taban + url
                konu = _alan(kart, "KARAR ÖZET")
                yield Karar(
                    belediye=self.belediye,
                    kaynak_id=url,
                    baslik=konu,
                    konu=konu,
                    tarih=tarih_cevir(_alan(kart, "TARİH")),
                    karar_no=int(no) if no.isdigit() else None,
                    ham={"yil": yil},
                    kaynak_url=sayfa,
                    belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
                )
