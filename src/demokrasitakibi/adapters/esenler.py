"""Esenler Belediyesi: oturum ya da karar başına bir sayfa, sayfada gömülü PDF.

Kaynak: https://esenler.bel.tr/e-belediye/meclis-karar-ve-ozetleri/
3 Aralık 2026'da Türkiye IP'sinden incelendi: tek sayfada ~960 bağlantı, 2014–2026, yeniden eskiye.
Bağlantı metni "04.11.2026 - 7. Seçim Yılı … Meclis Karar Özeti" ya da
"06.07.2026 - 73 Nolu Meclis Kararı – 2026 Yılı Ağustos Ayının Tatil Olması".
Karar sayfası PDF'i Google Docs görüntüleyicisiyle gömer:
`<iframe src="https://docs.google.com/viewer?…&url=https%3A%2F%2Fesenler.bel.tr%2Fwp-content%2F…pdf">`.
Oturum özetleri tablo: "04/11/2026  114  Esenler Belediye Meclisinin …". Eski PDF'lerin
bir kısmı taranmış (OCR). Site yalnızca Türkiye'den açılıyor.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Iterator

from ..metin import tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor
from .ortak import SATIR_OZET, baglantilar, bol_kararlar
from ..metin import bosluk

TEK_KARAR = re.compile(r"^(?P<no>\d{1,4})\s*(?:Nolu|No'?lu|Sayılı)\s+Meclis\s+Kararı\s*[–-]?\s*(?P<konu>.*)$", re.I)
BASLIK = re.compile(r"^(?P<tarih>\d{1,2}\.\d{1,2}\.\d{4})\s*-\s*(?P<ad>.*)$")


class EsenlerAdaptor(Adaptor):
    TABAN = "https://esenler.bel.tr"
    LISTE = "https://esenler.bel.tr/e-belediye/meclis-karar-ve-ozetleri/"
    yeniden_eskiye = True
    toplu = True

    def kararlari_listele(self) -> Iterator[Karar]:
        s = self.getir_metin(self.ayarlar.get("liste", self.LISTE))
        for url, metin in baglantilar(s, self.TABAN, r"/kurumsal/meclis-kararlari/[^/]+/?$"):
            m = BASLIK.match(metin)
            tarih = tarih_cevir(m.group("tarih")) if m else None
            ad = m.group("ad") if m else metin
            tek = TEK_KARAR.match(ad)
            yield Karar(
                belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad, tarih=tarih,
                karar_no=int(tek.group("no")) if tek else None,
                konu=bosluk(tek.group("konu")) if tek else "",
                ham={"sayfa": url, "tek_karar": bool(tek)},
            )

    def hazirla(self, karar: Karar) -> None:
        if karar.belgeler:
            return
        s = self.getir_metin(karar.kaynak_url)
        pdfler = [urllib.parse.unquote(u) for u in re.findall(r'docs\.google\.com/viewer\?[^"\']*?url=([^"\'&]+)', s)]
        pdfler += [u for u, _ in baglantilar(s, self.TABAN, r"(?i)/wp-content/uploads/.+\.pdf$")]
        tekil = list(dict.fromkeys(pdfler))
        if not tekil:
            raise RuntimeError("sayfada PDF bulunamadı")
        karar.belgeler = [Belge(url=u, dosya_adi=u.rsplit("/", 1)[-1]) for u in tekil]

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        if karar.ham.get("tek_karar"):
            karar.metin = metin
            return [karar]
        parcalar = bol_kararlar(karar, metin, SATIR_OZET)
        for p in parcalar:
            if p is karar:
                continue
            # Özet satırı: tarih ve numaradan sonrası kararın kendisi
            p.metin = re.sub(SATIR_OZET, "", p.metin, count=1, flags=re.I).strip()
            p.baslik = bosluk(p.metin)[:300]
        return parcalar
