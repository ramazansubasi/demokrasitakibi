"""Karar metninden etkilenen mahalleleri bulur.

Önceki Tuzla projesindeki kalıplar genelleştirildi: mahalle listesi artık
sabit değil, belediyeye göre `data/mahalleler.json` dosyasından gelir.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .kayit import takma_adlar
from .metin import kucuk

_B = r"(?<![\wçğıöşü])"  # kelime başı
_E = r"(?![\wçğıöşü])"   # kelime sonu
_MAHW = r"(?:mahalle\w*|mah\.?|mh\.?)" + _E
_TESIS = (r"halı\s+saha|çay\s+evi|çay\s+bahçe|düğün\s+salon|polis\s+merkez|sosyal\s+tesis|kültür\s+merkez|"
          r"aile\s+sağlığı|bağlantı\s+yolu|spor\s+salonu|spor\s+tesis|kütüphane|meydan|pazar\s+yeri|sahil|"
          r"yaşam\s+merkez|kreş|cemevi|cem\s+evi")


_KUNYE_SOZCUK = {"yeni", "eski", "parseller", "parsel", "ada"}


def _anahtar(s: str) -> str:
    return re.sub(r"[\s\-]+", "", kucuk(s))


@lru_cache(maxsize=None)
def _derle(resmi: tuple[str, ...]):
    # Kararlarda geçen başka yazımlar ("Y.Dudullu", "Nenehatun"): listede resmî adı olan ilçede aranır
    takma = {t: m for t, m in takma_adlar().items() if m in resmi}
    adlar = resmi + tuple(takma)
    ad = "(?:" + "|".join(r"\s*(?:-\s*)?".join(re.escape(kucuk(x)) for x in m.split())
                          for m in sorted(adlar, key=len, reverse=True)) + ")"
    ra = re.compile(_B + "(" + ad + r")\s*[)\-–]?\s*(\([^)]{0,40}\)\s*|[-–]\s*[^-–]{1,30}?[-–]\s*)?" + _MAHW)
    rb = re.compile(_B + "((?:" + ad + r"(?:\s+" + _MAHW + r")?\s*(?:,|\s+ve|\s+ile)\s*)+" + ad + r")\s+" + _MAHW)
    rc = re.compile(_B + "(" + ad + r"(?:\s*[-–,]\s*" + ad + r"|\s+ve\s+" + ad + r")*)\s+(?:" + _TESIS + ")")
    rd = re.compile(_B + "(" + ad + r")\s+\d{1,5}\s+\d{1,4}\s+[\d.,]+\s")
    # "eski 154 yeni 1775 ada", "1 ve 2847 ada, 1 parseller 700" gibi künye sözcükleri mahalle sayılmaz
    ad_e = "(?:" + "|".join(r"\s*(?:-\s*)?".join(re.escape(kucuk(x)) for x in m.split())
                            for m in sorted(adlar, key=len, reverse=True) if kucuk(m) not in _KUNYE_SOZCUK) + ")"
    re_ = re.compile(_B + "(" + ad_e + r")\s+\d{1,5}\s+(?:ada|parsel|pafta)" if ad_e != "(?:)" else r"(?!)")
    tek = re.compile(_B + ad + _E)
    return ra, rb, rc, rd, re_, tek, {**{_anahtar(t): m for t, m in takma.items()}, **{_anahtar(m): m for m in resmi}}


def mahalle_bul(metin: str, adlar: list[str]) -> list[str]:
    """`metin` içinde geçen ve `adlar` listesinde bulunan mahalleleri döndürür.

    Yalnızca mahalle olarak anılan yerleri sayar ("Fatih Mahallesi" evet,
    "Fatih Sultan Mehmet" hayır). Kalıplar:
      A) "<ad> mahallesi", "<ad> mh.", "aydınlı (içmeler) mah."
      B) sıralamalar: "akfırat, tepeören ve orhanlı mahalleleri"
      C) mahalle adını taşıyan tesisler: "aydınlı kreşi", "orhanlı sahili"
      D) tapu tabloları: "<ad> <ada> <parsel> <m²>"
      E) tapu künyeleri: "orhanlı 7747 ada 6 parsel", "aydınlı 181 parseldeki"
    """
    if not adlar or not metin:
        return []
    ra, rb, rc, rd, re_, tek, sozluk = _derle(tuple(adlar))
    L = re.sub(r"\s+", " ", kucuk(metin))
    # "Köyler ve Yeni Mahallelere Hizmet Komisyonu" bir komisyon adıdır, Yeni Mahalle değildir
    L = re.sub(r"yeni mahalleler\w*(?= hizmet)", " ", L)
    parcalar: list[str] = []
    for m in ra.finditer(L):
        parcalar += [m.group(1), m.group(2) or ""]
    for rx in (rb, rc, rd, re_):
        parcalar += [m.group(1) for m in rx.finditer(L)]
    bulunan = set()
    for p in parcalar:
        for n in tek.finditer(p):
            k = _anahtar(n.group(0))
            if k in sozluk:
                bulunan.add(sozluk[k])
    return sorted(bulunan)


# Kararlarda hâlâ geçen eski ilçe adları
ESKI_ILCE_ADLARI = {"Eyüpsultan": ["Eyüp"]}
_ILCE_DEGIL = r"(?!\s*(?:" + _MAHW + r"|sultan\b|caddesi|cad\.|sokağı|sok\.|camii))"


def ilce_mahalle_bul(metin: str, ilceler: dict[str, tuple[list[str], list[str]]]) -> dict[str, list[str]]:
    """Büyükşehir kararlarında ilçe ve mahalleyi birlikte bulur.

    `ilceler`: ilçe belediye kodu → (ilçenin adları, mahalle listesi).
    Önce metinde ilçe olarak anılan yerler bulunur ("Kadıköy İlçesi", "Çekmeköy,
    Merkez Mahallesi"; "Fatih Mahallesi" ilçe sayılmaz). Sonra yalnızca bu
    ilçelerin mahalleleri aranır. Aynı mahalle adı birden çok anılan ilçede
    varsa ("Fatih", "Cumhuriyet"), metinde ona en yakın anılan ilçeye yazılır.
    Dönen değer: ilçe kodu → mahalleler.
    """
    if not metin:
        return {}
    L = re.sub(r"\s+", " ", kucuk(metin))
    anilan: dict[str, list[int]] = {}
    for kod, (adlar, mah) in ilceler.items():
        if not mah:
            continue
        for ad in adlar:
            rx = _B + r"\s*".join(re.escape(kucuk(x)) for x in ad.split()) + _E + _ILCE_DEGIL
            anilan.setdefault(kod, []).extend(m.start() for m in re.finditer(rx, L))
    anilan = {k: v for k, v in anilan.items() if v}
    adaylar: dict[str, list[tuple[str, int]]] = {}  # mahalle anahtarı → [(ilçe, uzaklık)]
    for kod, yerler in anilan.items():
        for m in mahalle_bul(metin, ilceler[kod][1]):
            rx = _B + r"\s*(?:-\s*)?".join(re.escape(kucuk(x)) for x in m.split()) + _E
            konumlar = [x.start() for x in re.finditer(rx, L)] or [0]
            uzaklik = min(abs(a - b) for a in konumlar for b in yerler)
            adaylar.setdefault(_anahtar(m) + "\0" + m, []).append((kod, uzaklik))
    sonuc: dict[str, list[str]] = {}
    for anahtar, liste in adaylar.items():
        en_yakin = min(u for _, u in liste)
        for kod, u in liste:
            if u == en_yakin:
                sonuc.setdefault(kod, []).append(anahtar.split("\0", 1)[1])
    return {k: sorted(v) for k, v in sorted(sonuc.items())}
