"""Balçova: e-belediye servisinde tek karar var; sitesinde yalnız meclis gündemleri yayımlanıyor (Nisan 2016'dan bugüne).

"Meclis Gündemi" sayfası gündemleri `/api/meclis-gundem` adresinden JSON olarak alır. Gündem, Romen rakamlı bölümler
("V- BAŞKANLIKTAN GELEN ÖNERGELERİN GÖRÜŞÜLMESİ") ve her bölümde yeniden 1'den başlayan maddelerden oluşur; sonuç yazmaz.
"""
from __future__ import annotations

import json
import re
from typing import Callable

from ..kayit import mahalleler
from ..mahalle import mahalle_bul
from ..metin import bosluk, norm
from .ortak import html_metin

KAYNAK = "https://www.balcova.bel.tr/api/meclis-gundem"
SAYFA = "https://www.balcova.bel.tr/kurumsal/meclis/gundem"

_BOLUM = re.compile(r"^\s*(?:[IVX]{1,5}\s*[-–.)]+\s*(?=[A-ZÇĞİÖŞÜ])|[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ –-]{7,}$)")
_MADDE = re.compile(r"^\s*(\d{1,2})\s*(?:[-–.)]+\s*(?=\D)|[-–.)]+\s+(?=\d)|[-–](?=\d))(?!\d{1,2}[-.]?\s?20\d\d\s+Tarih)(?!20\d\d\s+Tarih)")
_ATLA = re.compile(r"(?i)^(?:tarih\s*:|saat\s*:|\([IVX]+\.\s*birleşim|(?:saygı duruşu|istiklal marşı)\W*$)")
_SONU = re.compile(r"(?i)\s+(?:(?:ilişkin|ait|ilgili|dair|yönelik)\s+)?(?:önerge(?:si|nin|sinin)|yazı(?:sı|sının|nın)|talebinin|konusunun|hususunun)"
                   r"\s+(?:görüşülmesi|görüşülerek karara bağlanması)\s*[.,;]*$")


def _madde(metin: str, bolum: str) -> dict:
    """tohum/gundem/ biçimindeki madde: tür, birim, konu, mahalleler."""
    rapor = "KOMİSYONLARDAN GELEN RAPOR" in bolum or re.search(r"(?i)komisyon\w*\s+rapor", metin)
    birim = re.search(r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşü-]+[\s,]+(?:ve\s+)?){1,5}Komisyonu)", metin) if rapor else re.match(
        r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşü]+\s+(?:ve\s+)?){1,5}Müdürlüğü)['’`]?n[üu]n\s+", metin)
    konu = metin[birim.end():] if birim and not rapor and len(metin) - birim.end() > 25 else metin
    mah = mahalle_bul(metin, mahalleler("izmir-balcova"))
    return {"tur": "rapor" if rapor else "teklif", "birim": bosluk(birim.group(1)) if birim else "",
            "konu": re.sub(r"(?<=m[ae]s)([ıi])n[ae]$|(?<=Bütçe)ye$|(?<=Hesabı)na$", r"\1", _SONU.sub("", konu).strip(" ,.;")), **({"mahalleler": mah} if mah else {})}


def maddeler(icerik: str) -> list[dict]:
    """Gündemin HTML içeriğindeki maddeler. Numaralı bölümde numarasız satır önceki maddenin devamıdır; kimi gündemde
    numara yerine HTML listesi kullanılmış, orada her satır bir madde."""
    bolumler: list[tuple[str, list[str]]] = []
    for satir in filter(None, map(bosluk, norm(html_metin(icerik)).splitlines())):
        if _BOLUM.match(satir):
            bolumler.append((satir, []))
        elif bolumler and not _ATLA.match(satir):
            bolumler[-1][1].append(satir)
    sonuc: list[tuple[str, str]] = []
    for ad, satirlar in bolumler:
        if "TOPLANTI GÜNDEMİ" in ad or "BALÇOVA BELEDİYE" in ad:   # başlık: altında tarih ve saat var
            continue
        numarali, sira = any(map(_MADDE.match, satirlar)), 1
        for satir in satirlar:
            m = _MADDE.match(satir)
            n = int(m.group(1)) if m else 0
            if m and (n == 1 or sira <= n <= sira + 2):   # "5393 sayılı", "05.196 sayılı" madde başı değil
                sonuc.append((ad, satir[m.end():]))
                sira = n + 1
            elif not numarali:
                sonuc.append((ad, satir))
            elif sira > 1:
                sonuc[-1] = (ad, f"{sonuc[-1][1]} {satir}")
    return [_madde(m, b) for b, m in sonuc if len(m) > 12]


def gundemler(getir_metin: Callable[[str], str] | None = None) -> list[dict]:
    """Sitedeki bütün toplantı gündemleri, tohum/gundem/ biçiminde (yeniden eskiye). Aynı günün ek gündemi birleşir."""
    from .. import http
    toplantilar: dict[str, dict] = {}
    for g in json.loads((getir_metin or http.get_text)(KAYNAK))["data"]:
        tarih, ms = (g.get("date") or "")[:10], maddeler(g.get("content") or "")
        if not tarih or not ms:
            continue
        t = toplantilar.setdefault(tarih, {"tarih": tarih, "kaynak_url": SAYFA, "belge": SAYFA, "maddeler": []})
        t["maddeler"] += [m for m in ms if m not in t["maddeler"]]
    return sorted(toplantilar.values(), key=lambda t: t["tarih"], reverse=True)
