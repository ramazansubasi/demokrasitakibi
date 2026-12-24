"""Birbiriyle ilgili kararlar: aynı parsel, birbirine atıf, aynı yer.

İBB ve ilçe meclisleri aynı taşınmaz ya da konu için ayrı ayrı karar alır (ör. ilçe
meclisinin plan teklifi, ardından İBB'nin onayı). Kararlar şu ipuçlarıyla bağlanır:

    p  aynı ada/parsel
    a  kararın metninde anılan karar ("Tuzla Belediye Meclisinin 06.11.2025 tarih ve 181 sayılı kararı")
    d  bu karara atıf yapan karar (a'nın tersi)
    y  başlığında aynı yer adı geçen karar (ör. aynı park)

Atıf, ancak anılan tarih ve sayı tek bir karara denk geliyorsa ve o karar kararın kendi
belediyesinin, ilin büyükşehir belediyesinin ya da kararda anılan ilçenin kararıysa kabul edilir (başka bir
belediyenin aynı gün aynı sayılı kararıyla karışmasın).
"""
from __future__ import annotations

import re
from collections import defaultdict

from .kayit import belediyenin_ili, buyuksehir_kodu
from .metin import kucuk
from .parsel import _ilce_anmalari

EN_FAZLA = 20
SIRA = {"a": 0, "d": 1, "p": 2, "y": 3}
_ATIF = re.compile(
    r"(\d{1,2})[./](\d{1,2})[./](\d{4})\s*tarih(?:li|inde)?\s*ve\s*(?:\d{4}\s*/\s*)?(\d{1,5})\s*"
    r"(?:sayılı|nolu|no\.?\s*['’]?\s*lu|numaralı)\s*(?:[\wçğıöşü.]+\s+){0,5}?karar")


def _no(x) -> str:
    return str(x).strip().lstrip("0") if x not in (None, "") else ""


def atiflar(k: dict, ilceler: list[str], il: str | None = None) -> list[tuple[str, str, frozenset]]:
    """Kararın metninde anılan kararlar: [(tarih, karar no, olası belediyeler)]."""
    metin = k.get("metin") or ""
    if "sayılı" not in metin and "SAYILI" not in metin and "Sayılı" not in metin:
        return []
    il = il or belediyenin_ili(k["belediye"])
    bb = [kod] if (kod := buyuksehir_kodu(il)) else []
    L = re.sub(r"\s+", " ", kucuk(metin))
    bas = {kod for _, kod in _ilce_anmalari(kucuk(f"{k.get('baslik') or ''} {k.get('konu') or ''}"), il)}
    anma = None
    out = []
    for m in _ATIF.finditer(L):
        g, a, y, no = m.groups()
        try:
            tarih = f"{int(y):04d}-{int(a):02d}-{int(g):02d}"
        except ValueError:
            continue
        if anma is None:
            anma = _ilce_anmalari(L, il)
        yakin = {kod for yer, kod in anma if m.start() - 200 <= yer < m.start()}
        out.append((tarih, _no(no), frozenset({k["belediye"], *bb, *ilceler, *bas, *yakin})))
    return out


def ilgili_kararlar(kayitlar: dict[str, dict], parseller: dict[str, list[tuple[str, str]]],
                    yerler: dict[str, list[tuple[str, str]]],
                    atif: dict[str, list[tuple[str, str, frozenset]]]) -> dict[str, list[tuple[str, str]]]:
    """Karar id → [(ilgili karar id, neden)], önce atıflar, sonra yeniden eskiye; en çok EN_FAZLA.

    `kayitlar`: id → {"belediye", "tarih", "karar_no"}."""
    bag: dict[str, dict[str, str]] = defaultdict(dict)

    def ekle(a, b, neden):
        if a != b and (b not in bag[a] or SIRA[neden] < SIRA[bag[a][b]]):
            bag[a][b] = neden

    for grup_kaynak, neden in ((parseller, "p"), (yerler, "y")):
        gruplar: dict[tuple, list[str]] = defaultdict(list)
        for kid, anahtarlar in grup_kaynak.items():
            for a in set(anahtarlar):
                gruplar[a].append(kid)
        for ids in gruplar.values():
            if 1 < len(ids) <= 200:  # çok kalabalık gruplar (ör. bütün ilçeyi kapsayan plan) bağ sayılmaz
                for a in ids:
                    for b in ids:
                        ekle(a, b, neden)
    dizin: dict[tuple[str, str], list[str]] = defaultdict(list)
    for kid, r in kayitlar.items():
        if r.get("tarih") and _no(r.get("karar_no")):
            dizin[(r["tarih"], _no(r["karar_no"]))].append(kid)
    for kid, liste in atif.items():
        for tarih, no, bels in liste:
            aday = [i for i in dizin.get((tarih, no), []) if i != kid and kayitlar[i]["belediye"] in bels]
            if len(aday) == 1:
                ekle(kid, aday[0], "a")
                ekle(aday[0], kid, "d")
    out = {}
    for kid, d in bag.items():
        if d:
            s = sorted(d.items(), key=lambda x: kayitlar[x[0]].get("tarih") or "", reverse=True)
            s.sort(key=lambda x: SIRA[x[1]])  # önce atıflar; aynı neden içinde yeniden eskiye
            out[kid] = s[:EN_FAZLA]
    return out
