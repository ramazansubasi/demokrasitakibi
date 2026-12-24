"""Karar metninde geçen ada/parsel künyelerini bulur.

    "Tuzla İlçesi, Mimar Sinan Mahallesi, 8068 Ada 1 Parsele İlişkin ..."  → (istanbul-tuzla, 8068, 1)
    "Orhanlı 7747 ada 6 ve 7 parseller"                                     → 7747/6, 7747/7

İlçe, künyenin hemen önünde anılan ilçeden; o yoksa kararı alan ilçe belediyesinden,
o da yoksa (İBB kararları) kararın eşleştiği mahallelerin ilçesinden bulunur.
Tapu mahallesi adı bugünkü mahalle adından farklı olabildiği için (Mimar Sinan
Mahallesi tapuda "Aydınlı") künyenin önündeki metin `ipucu` olarak saklanır; konum
sorgusu önce ipucunda geçen tapu mahallesini dener.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .kayit import belediyenin_ili, ilceler as _ilceler
from .metin import kucuk

_NO = r"(?:\s*(?:no\.?\s*['’]?\s*lu|nolu|numaralı|sayılı))?"
_SAYI = r"\d{1,5}"
KUNYE = re.compile(
    r"(?<![\d./])(" + _SAYI + r")" + _NO + r"\s*ada(?:da|daki|nın|nin|['’]da)?\s*[,;]?\s*(?:ve\s+)?"
    r"(" + _SAYI + r"(?:\s*(?:,|ve|ile|-|/)\s*" + _SAYI + r")*)" + _NO + r"\s*(?:no['’]?\s*)?parsel")
EN_FAZLA = 12      # bir kararda en çok bu kadar parsel (plan kararlarında yüzlerce künye olabiliyor)
PENCERE = 260      # künyenin önünde ilçe aranan metin
_B = r"(?<![\wçğıöşü])"
_E = r"(?![\wçğıöşü])"


@dataclass(frozen=True)
class Parsel:
    ilce: str     # ilçe belediyesinin kodu, ör. istanbul-tuzla
    ada: str
    parsel: str
    ipucu: str    # künyenin önündeki kısa metin (tapu mahallesi bulmak için)

    @property
    def anahtar(self) -> str:
        return f"{self.ada}/{self.parsel}"


@lru_cache(maxsize=None)
def _ilce_kalibi(il: str):
    """İldeki bütün ilçe adlarını tek geçişte bulan kalıp ve ad → kod sözlüğü."""
    sozluk, parcalar = {}, []
    for kod, (adlar, _) in _ilceler(il).items():
        for ad in adlar:
            sozluk[re.sub(r"\s+", "", kucuk(ad))] = kod
            parcalar.append(r"\s*".join(re.escape(kucuk(x)) for x in ad.split()))
    rx = re.compile(_B + "(" + "|".join(sorted(parcalar, key=len, reverse=True)) + ")" + _E
                    + r"(?!\s*(?:mahalle|mah\.|mh\.|cad|sok|sultan\b|camii))")
    return rx, sozluk


def _ilce_anmalari(metin: str, il: str) -> list[tuple[int, str]]:
    """Metinde ilçe olarak anılan yerler: [(konum, ilçe kodu)], baştan sona."""
    rx, sozluk = _ilce_kalibi(il)
    return [(m.start(), sozluk[re.sub(r"\s+", "", m.group(1))]) for m in rx.finditer(metin)]


def parseller(k: dict, mahalle_ilceleri: list[str] | None = None, il: str | None = None) -> list[Parsel]:
    """Karardaki ada/parseller (başlık, konu ve resmî metin taranır), tekrarsız, en çok EN_FAZLA.

    `mahalle_ilceleri`: kararın eşleştiği mahallelerin ilçe kodları (büyükşehir kararları için yedek)."""
    il = il or belediyenin_ili(k.get("belediye") or "")
    metin = " ".join(x for x in (k.get("baslik"), k.get("konu"), k.get("metin")) if x)
    L = re.sub(r"\s+", " ", kucuk(metin))
    L = re.sub(r"(?<!\w)l(?=\d{1,4}(?!\w))", "1", L)   # taranmış metinde 1 yerine l: "l39 ada" → 139 ada
    if "ada" not in L or "parsel" not in L:
        return []
    ilce_bel = k.get("belediye") if k.get("belediye") in _ilceler(il) else None
    yedek = ilce_bel or (mahalle_ilceleri[0] if mahalle_ilceleri and len(set(mahalle_ilceleri)) == 1 else None)
    sonuc: dict[tuple[str, str, str], Parsel] = {}
    anma = None
    for m in KUNYE.finditer(L):
        once = L[max(0, m.start() - PENCERE):m.start()]
        ilce = ilce_bel
        if not ilce:
            if anma is None:
                anma = _ilce_anmalari(L, il)
            yakin = [kod for yer, kod in anma if m.start() - PENCERE <= yer < m.start()]
            ilce = (yakin[-1] if yakin else None) or yedek or (anma[-1][1] if anma else None)
        if not ilce:
            continue
        ada = m.group(1).lstrip("0") or "0"
        for p in re.findall(r"\d+", m.group(2)):
            p = p.lstrip("0") or "0"
            key = (ilce, ada, p)
            if key not in sonuc:
                sonuc[key] = Parsel(ilce, ada, p, once[-90:].strip())
            if len(sonuc) >= EN_FAZLA:
                return list(sonuc.values())
    return list(sonuc.values())
