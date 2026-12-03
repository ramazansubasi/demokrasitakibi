"""Büyükçekmece Belediyesi: tek HTML tablosunda tüm meclis kararları.

Kaynak: https://www.bcekmece.bel.tr/kurumsal/liste/meclis-kararlari
Alan adı bcekmece.bel.tr'dir (buyukcekmece.bel.tr diye bir alan adı yok).
3 Aralık 2026'da incelendi: yılsız sayfa 1.828 kararın hepsini (2009–2026)
yeniden eskiye listeliyor; ?yil=2026 gibi süzgeçler aynı verinin parçası.
Her satır:
    <tr><td><p>04 Kasım, 2026</p><h5>BAHÇE DÜZENLEME PROJELERİ-04.11.2026-(112)</h5></td>
        <td><a href="/upload/files/....pdf">İndir</a></td></tr>
Başlığın sonundaki parantezli sayı karar numarasıdır, başlıktaki tarih karar
tarihidir (ikisi de her başlıkta yok). Satırdaki tarih yayın tarihi olarak saklanır;
karar tarihi yoksa toplayıcı önce PDF'teki "Karar Tarihi"ne, sonra ona bakar.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

SATIR = re.compile(r"<tr>(.*?)</tr>", re.S)
TARIH = re.compile(r"<p>([^<]+)</p>")
BASLIK = re.compile(r"<h5>(.*?)</h5>", re.S)
PDF = re.compile(r'href="([^"]+\.pdf)"', re.I)
NO = re.compile(r"\((\d{1,4})\)\s*$")


class BuyukcekmeceAdaptor(Adaptor):
    SAYFA = "https://www.bcekmece.bel.tr/kurumsal/liste/meclis-kararlari"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = self.ayarlar.get("sayfa", self.SAYFA)
        taban = re.match(r"https?://[^/]+", sayfa).group(0)
        for satir in SATIR.findall(self.getir_metin(sayfa)):
            pdf = PDF.search(satir)
            baslik = BASLIK.search(satir)
            if not pdf or not baslik:
                continue
            url = pdf.group(1)
            url = url if url.startswith("http") else taban + url
            konu = bosluk(html.unescape(re.sub(r"<[^>]+>", " ", baslik.group(1))))
            t = TARIH.search(satir)
            no = NO.search(konu)
            yield Karar(
                belediye=self.belediye,
                kaynak_id=url,
                baslik=konu,
                konu=konu,
                tarih=tarih_cevir(konu),
                karar_no=int(no.group(1)) if no else None,
                ham={"yayin_tarihi": tarih_cevir(html.unescape(t.group(1))) if t else None,
                     "pdf": url},
                kaynak_url=sayfa,
                belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
            )
