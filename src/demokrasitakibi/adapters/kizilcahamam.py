"""Kızılcahamam: belediye meclis kararlarını yayımlamıyor, yalnız gündemleri haber olarak yayımlıyor.

"Meclis Gündemleri" sayfası (Nisan 2019'dan bugüne) toplantı başına bir habere bağlanır: "2026 Yılı Aralık Ayı
Meclis Gündemi" ya da "... Meclis Toplantısı Yapıldı". Haberin gövdesi, başlığı ne olursa olsun, numaralı gündem
maddeleridir; sonuç (kabul/ret) yazmaz. Listede meclisle ilgisiz bir parti haberi de var, maddesi olmadığı için alınmaz.
"""
from __future__ import annotations

import re
import time
from typing import Callable

from ..kayit import mahalleler
from ..mahalle import mahalle_bul
from ..metin import bosluk, norm, tarih_cevir
from .ortak import baglantilar, html_metin

KAYNAK = "https://www.kizilcahamam.bel.tr/Meclis-Gundemleri"

_GOVDE = re.compile(r"(?s)\nTarih\s*:\s*(\d{1,2}\.\d{1,2}\.\d{4})\s*\n(.*?)\n(?:Paylaş\s*:|DİĞER HABERLER)")
_MADDE = re.compile(r"(?m)^\s*(\d{1,2})\s*[-–.)]+\s*(?=\S)")
_ACILIS = re.compile(r"(?i)^(?:yoklama|açılış|saygı duruşu|dilek|önceki .{0,60}tutana|bir önceki .{0,80}(?:tutana|özet)|kapanış)")
_SONU = re.compile(r"\s*(?:hususu(?:nun)?|konusu(?:nun)?|talebinin)?\s*(?:görüşülmesi(?:\s+(?:hususu|konusu))?|görüşülerek karara bağlanması)\s*[.,;]*$", re.I)


def _madde(metin: str) -> dict:
    """tohum/gundem/ biçimindeki madde: tür, birim, konu, mahalleler."""
    rapor = re.search(r"(?i)komisyon\w*\W{0,3}\s*rapor", metin)
    birim = re.search(r"[\"“']?\s*((?:[A-ZÇĞİÖŞÜ][\wçğıöşü]+\s+(?:ve\s+)?){1,4}Komisyonu)", metin) if rapor else None
    mah = mahalle_bul(metin, mahalleler("ankara-kizilcahamam"))
    return {"tur": "rapor" if rapor else "teklif", "birim": bosluk(birim.group(1)) if birim else "",
            "konu": _SONU.sub("", metin).strip(" ,."), **({"mahalleler": mah} if mah else {})}


def maddeler(sayfa: str) -> tuple[str | None, list[dict]]:
    """Haber sayfasındaki toplantı tarihi ve gündem maddeleri (yoklama, açılış, dilek ve temenniler dışında)."""
    m = _GOVDE.search(norm(html_metin(sayfa)))
    if not m:
        return None, []
    baslar, sira = [], 1   # numarayı izleyen "2464 Sayılı ..." ya da metindeki "10-30 yaş" madde başı sayılmasın
    for b in _MADDE.finditer(m.group(2)):
        if sira <= (n := int(b.group(1))) <= sira + 2:   # kimi gündemde bir numara atlanmış
            baslar.append(b)
            sira = n + 1
    parcalar = [m.group(2)[b.end():s.start() if s else None] for b, s in zip(baslar, [*baslar[1:], None])]
    if not parcalar:   # 2024'ün bazı gündemleri numarasız: "GÜNDEM :" satırından sonra her satır bir madde
        parcalar = re.split(r"(?i)\nGÜNDEM\s*:?\s*\n", "\n" + m.group(2), maxsplit=1)[1:]
        parcalar = parcalar[0].splitlines() if parcalar else []
    metinler = [bosluk(re.sub(r"(?<=[a-zçğıöşü])-\s+(?=[a-zçğıöşü])", "", x)) for x in parcalar]
    return tarih_cevir(m.group(1)), [_madde(x) for x in metinler if len(x) > 12 and not _ACILIS.match(x)]


def gundemler(getir_metin: Callable[[str], str] | None = None, kaynak: str = KAYNAK, bekleme: float = 0.5) -> list[dict]:
    """Sayfadaki bütün toplantı gündemleri, tohum/gundem/ biçiminde (yeniden eskiye)."""
    from .. import http
    getir_metin = getir_metin or http.get_text
    toplantilar: dict[str, dict] = {}
    for adres, ad in baglantilar(getir_metin(kaynak), kaynak, r"IcerikDetayi/"):
        if not re.search(r"(?i)mecl[iİ]s", ad):
            continue
        tarih, ms = maddeler(getir_metin(adres))
        if tarih and ms and tarih not in toplantilar:
            toplantilar[tarih] = {"tarih": tarih, "kaynak_url": kaynak, "belge": adres, "maddeler": ms}
        time.sleep(bekleme)
    return sorted(toplantilar.values(), key=lambda t: t["tarih"], reverse=True)
