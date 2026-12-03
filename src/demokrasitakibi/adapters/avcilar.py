"""Avcılar Belediyesi: yıl sayfası → ay başına bir PDF (taranmış).

Kaynak: https://www.avcilar.bel.tr/meclis-kararlari (2020–2026)
Her ayın PDF'i o ayın bütün kararlarının taranmış sayfaları. Her karar
"T.C. AVCILAR BELEDİYESİ MECLİS KARARI" başlığı ve altında
"Karar No | Karar Tarihi | Karar Konusu" tablosuyla başlıyor. Bazı belgelerde
taramadan gelen bozuk bir metin katmanı olduğu için görüntülü sayfalar her
zaman OCR'lanır (zorla). Tablo hücreleri Tesseract'ın sütun kipinde (psm 4)
okunuyor; varsayılan kipte karar numarası düşüyordu.
"""
from __future__ import annotations

import re

from ..metin import bosluk, pdf_metni
from ..models import Karar
from .ortak import baglantilar
from .ozet_pdf import TopluPdfAdaptor, yil_ay

TABAN = "https://www.avcilar.bel.tr"

# "Karar No  Karar Tarihi  Karar Konusu" başlık satırı, ardından "94 02/11/2026 | Konu…"
SATIR = (r"Karar\s*N[o0O][^\n]*\n[ \t|]*(?P<no>[\dlI|O]{1,4})[ \t|]+"
         r"(?P<tarih>\d{1,2}[./]\d{1,2}[./]\d{4})[ \t|]*(?P<konu>[^\n]*)")
# Bir sonraki kararın başlığı önceki parçanın sonuna düşer; kesilir
SONRAKI_BASLIK = re.compile(r"\n[^\n]{0,10}T\.?\s*C\.?[^\n]{0,10}\n[^\n]{0,10}AVCILAR\s+BELED[İI]YES[İI].*$", re.S | re.I)


class AvcilarAdaptor(TopluPdfAdaptor):
    DESEN = SATIR

    def belge_metni(self, veri: bytes) -> str:
        return pdf_metni(veri, zorla=True, psm=4)

    def pdfler(self):
        ana = self.getir_metin(f"{TABAN}/meclis-kararlari")
        yillar = baglantilar(ana, TABAN, r"/meclis-kararlari/\d{4}-meclis-kararlari$")
        sonuc = []
        for yurl, _ in yillar:
            yil = re.search(r"(\d{4})-meclis", yurl).group(1)
            for url, ad in baglantilar(self.getir_metin(yurl), TABAN, r"/upload/files/[^\"']+\.pdf$"):
                ad = re.sub(r"\s*Görüntüle\s*$", "", ad).strip()
                sonuc.append((url, f"{yil} {ad}".strip()))
        return sorted(sonuc, key=lambda x: yil_ay(x[1]), reverse=True)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        parcalar = super().bol(karar, metin)
        for p in parcalar:
            p.metin = SONRAKI_BASLIK.sub("", p.metin)
            if p is karar:
                continue
            m = re.match(SATIR, p.metin, re.I)
            if m:
                # Konu tablonun sonraki satırına taşabiliyor: oturum metni başlayana kadar al
                devam = p.metin[m.end():m.end() + 400].split("\n")
                ek = []
                for satir in devam[1:3]:
                    if re.search(r"BELED[İI]YE\s+MECL[İI]S[İI]|OTURUMA|TEKL[İI]F", satir, re.I):
                        break
                    ek.append(satir)
                konu = bosluk(" ".join([m.group("konu"), *ek]).replace("|", " "))
                if konu:
                    p.konu = konu[:300]
                    p.baslik = p.konu
        return parcalar
