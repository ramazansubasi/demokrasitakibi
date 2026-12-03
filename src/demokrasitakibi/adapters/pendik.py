"""Pendik Belediyesi: ay başına RAR/ZIP arşivi, içinde karar başına PDF.

Kaynak: https://www.pendik.bel.tr/tr/meclis-kararlari (sayfalı, `?page=N`, sayfa başına 20 satır)
3 Aralık 2026'da Türkiye IP'sinden incelendi: 191 arşiv (178 RAR, 13 ZIP), 2007–2026.
Site yalnızca Türkiye'den açılıyor; toplama Türkiye IP'li bir makinede (self-hosted runner) çalışır.

Her satır: `<td>2026 Kasım Ayı Meclis Kararları</td> … <a href="…/upload/mecliskararlari/X.zip">`.
Arşivdeki dosya adları karar numarası ve çoğu zaman konuyla başlar:
"70 - Pendik Merkez UİP … Değişikliği.pdf", eski arşivlerde "92 Sayili Meclis Karari.pdf".
RAR için libarchive `bsdtar` gerekir (Windows 10+ `tar` zaten budur).
"""
from __future__ import annotations

import html
import re
from dataclasses import replace

from ..metin import DOSYA_DESENI, bosluk, tarih_bul, tarih_cevir
from ..models import Karar
from .ortak import html_metin
from .ozet_pdf import TopluPdfAdaptor, yil_ay

SATIR = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
ARSIV = re.compile(r'href="([^"]+/upload/mecliskararlari/[^"]+\.(?:rar|zip|pdf))"', re.I)
# Karar formu: "Kararın Tarihi 05.11.2026 Karar No 65"
KARAR_TARIHI = re.compile(r"Karar[ıi]n\s+Tarihi\s*:?\s*(\d{1,2}[./]\d{1,2}[./]\d{4})", re.I)
DOSYA_NO = re.compile(r"^\s*(\d{1,4})\b\s*(?:[-–.)_]\s*)?(?:say[ıi]l[ıi]\s+meclis\s+karar[ıi])?\s*(.*)$", re.I)


class PendikAdaptor(TopluPdfAdaptor):
    TABAN = "https://www.pendik.bel.tr"

    def pdfler(self) -> list[tuple[str, str]]:
        sonuc, gorulen = [], set()
        for sayfa in range(1, 100):
            s = self.getir_metin(f"{self.TABAN}/tr/meclis-kararlari?page={sayfa}")
            yeni = 0
            for satir in SATIR.findall(s):
                m = ARSIV.search(satir)
                if not m or m.group(1) in gorulen:
                    continue
                gorulen.add(m.group(1))
                hucreler = [html_metin(h) for h in re.findall(r"<td\b[^>]*>(.*?)</td>", satir, re.S | re.I)]
                ad = next((h for h in hucreler if h), "") or m.group(1).rsplit("/", 1)[-1]
                sonuc.append((html.unescape(m.group(1)), ad))
                yeni += 1
            if not yeni:
                break
        return sorted(sonuc, key=lambda x: yil_ay(x[1] + " " + x[0]), reverse=True)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        """Arşivdeki her dosya bir karar; numara ve konu dosya adından."""
        bolumler = list(re.finditer(DOSYA_DESENI, metin))
        if not bolumler:
            return super().bol(karar, metin)
        parcalar: list[Karar] = []
        for i, m in enumerate(bolumler):
            son = bolumler[i + 1].start() if i + 1 < len(bolumler) else len(metin)
            govde = metin[m.end():son].strip()
            ad = re.sub(r"\.[a-z0-9]{2,4}$", "", m.group("dosya"), flags=re.I)
            d = DOSYA_NO.match(ad)
            no = int(d.group(1)) if d else None
            konu = bosluk(d.group(2).replace("_", " ")) if d else ""
            kid = f"{karar.kaynak_id}#{no if no is not None else ad}"
            if any(p.kaynak_id == kid for p in parcalar):
                kid = f"{kid}-{i}"
            parcalar.append(replace(
                karar, kaynak_id=kid, karar_no=no, metin=govde, konu=konu,
                baslik=konu or f"{karar.baslik} karar {no}",
                tarih=_tarih(govde) or karar.tarih,
                ham={**karar.ham, "toplu_kaynak": karar.kaynak_id, "dosya": m.group("dosya")},
            ))
        return parcalar


def _tarih(metin: str) -> str | None:
    m = KARAR_TARIHI.search(metin)
    return tarih_cevir(m.group(1)) if m else tarih_bul(metin)
