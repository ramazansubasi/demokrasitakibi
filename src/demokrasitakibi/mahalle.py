"""Karar metninden etkilenen mahalleleri bulur.

Önceki Tuzla projesindeki kalıplar genelleştirildi: mahalle listesi artık
sabit değil, belediyeye göre `data/mahalleler.json` dosyasından gelir.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .metin import kucuk

_B = r"(?<![\wçğıöşü])"  # kelime başı
_E = r"(?![\wçğıöşü])"   # kelime sonu
_MAHW = r"(?:mahalle\w*|mah\.?|mh\.?)" + _E
_TESIS = (r"halı\s+saha|çay\s+evi|çay\s+bahçe|düğün\s+salon|polis\s+merkez|sosyal\s+tesis|kültür\s+merkez|"
          r"aile\s+sağlığı|bağlantı\s+yolu|spor\s+salonu|spor\s+tesis|kütüphane|meydan|pazar\s+yeri|sahil|"
          r"yaşam\s+merkez|kreş|cemevi|cem\s+evi")


def _anahtar(s: str) -> str:
    return re.sub(r"[\s\-]+", "", kucuk(s))


@lru_cache(maxsize=None)
def _derle(adlar: tuple[str, ...]):
    ad = "(?:" + "|".join(r"\s*-?\s*".join(re.escape(kucuk(x)) for x in m.split())
                          for m in sorted(adlar, key=len, reverse=True)) + ")"
    ra = re.compile(_B + "(" + ad + r")\s*[)\-–]?\s*(\([^)]{0,40}\)\s*|[-–]\s*[^-–]{1,30}?[-–]\s*)?" + _MAHW)
    rb = re.compile(_B + "((?:" + ad + r"(?:\s+" + _MAHW + r")?\s*(?:,|\s+ve|\s+ile)\s*)+" + ad + r")\s+" + _MAHW)
    rc = re.compile(_B + "(" + ad + r"(?:\s*[-–,]\s*" + ad + r"|\s+ve\s+" + ad + r")*)\s+(?:" + _TESIS + ")")
    rd = re.compile(_B + "(" + ad + r")\s+\d{1,5}\s+\d{1,4}\s+[\d.,]+\s")
    tek = re.compile(_B + ad + _E)
    return ra, rb, rc, rd, tek, {_anahtar(m): m for m in adlar}


def mahalle_bul(metin: str, adlar: list[str]) -> list[str]:
    """`metin` içinde geçen ve `adlar` listesinde bulunan mahalleleri döndürür.

    Yalnızca mahalle olarak anılan yerleri sayar ("Fatih Mahallesi" evet,
    "Fatih Sultan Mehmet" hayır). Kalıplar:
      A) "<ad> mahallesi", "<ad> mh.", "aydınlı (içmeler) mah."
      B) sıralamalar: "akfırat, tepeören ve orhanlı mahalleleri"
      C) mahalle adını taşıyan tesisler: "aydınlı kreşi", "orhanlı sahili"
      D) tapu tabloları: "<ad> <ada> <parsel> <m²>"
    """
    if not adlar or not metin:
        return []
    ra, rb, rc, rd, tek, sozluk = _derle(tuple(adlar))
    L = re.sub(r"\s+", " ", kucuk(metin))
    parcalar: list[str] = []
    for m in ra.finditer(L):
        parcalar += [m.group(1), m.group(2) or ""]
    for rx in (rb, rc, rd):
        parcalar += [m.group(1) for m in rx.finditer(L)]
    bulunan = set()
    for p in parcalar:
        for n in tek.finditer(p):
            k = _anahtar(n.group(0))
            if k in sozluk:
                bulunan.add(sozluk[k])
    return sorted(bulunan)
