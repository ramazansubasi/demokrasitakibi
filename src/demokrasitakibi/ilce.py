"""Mahalle anmayan il (büyükşehir) kararlarında adıyla sayılan ilçeleri bulur; haritada ilçe sınırları çizilir.

"Fatih, Zeytinburnu ve Silivri'de riskli binalara destek" gibi. Yalnız başlık, konu ve Halk Özeti'ne bakılır:
resmî metinde gerekçe olarak anılan ilçeler, noterlikler ve adresler kararın yerini göstermez.

İlçe adı ancak yer olarak kullanıldığında sayılır ("Kartal'daki", "Kartal ve Tuzla ilçelerinde", başlığın
başındaki "Kartal, 139 pafta..."). Kurum ya da hat adındaki ilçe sayılmaz ("Kartal Belediyesi",
"Üsküdar-Ümraniye-Çekmeköy Metrosu", "Fatih Sultan Mehmet").
"""
from __future__ import annotations

import re
from functools import lru_cache

from .kayit import belediyeler

# İlçenin kararlarda geçen başka adları
TAKMA = {"Eyüpsultan": ("Eyüp Sultan", "Eyüp"), "Kağıthane": ("Kâğıthane",)}

_KURUM = r"(?:Belediye|Kaymakam|Müftü|Emniyet|Mill[iî]\s|Başkan)"
# Başlığın başındaki ilçe adından sonra gelince adın yer olmadığını gösteren sözcükler
_YER_DEGIL = (r"(?:Belediye|Kaymakam|Müftü|Mah|Cadde|Sokak|Meydan|Metro|Üniversite|Sultan|Otogar|Devlet|Spor|"
              r"Göl|[-–])")


@lru_cache(maxsize=None)
def _derle(il: str):
    kod = {b["ilce"]: k for k, b in belediyeler().items() if b.get("ilce") and b.get("il") == il}
    kod |= {t: kod[ad] for ad, ts in TAKMA.items() if ad in kod for t in ts}
    if not kod:
        return None
    ad = "(?:" + "|".join(sorted(map(re.escape, kod), key=len, reverse=True)) + ")"
    ek = r"['’](?:n?[dt][ea](?:ki)?|n[ıiuü]n|[ıiuü]n)(?![\wçğıöşü])"
    # "Fatih, Zeytinburnu ve Silivri'de", "Başakşehir ve Esenyurt ilçelerinde"
    liste = re.compile(
        r"(?<![\wçğıöşüÇĞİÖŞÜ'’–-])(" + ad + r"(?:\s*(?:,|\s[-–]|\sve|\sile)\s*" + ad + r")*)"
        r"\s*(?:(?P<ek>" + ek + r")|\)?\s*,?\s*[İi]lçe(?:si|leri)(?!\w*\s+" + _KURUM + r")\w*)")
    # Başlığın başında: "Kartal, 139/2 pafta...", "1/5000 ölçekli Üsküdar Gerigörünüm..."
    bas = re.compile(
        r"^\W*(?:[\d./]+\s*(?:t\.\s*t\.\s*li|tasdik tarihli|ölçekli)\s+)?(" + ad + r"(?:\s*(?:,|\sve)\s*" + ad + r")*)"
        r"(?=[\s,])(?!\s*(?:,\s*)?" + _YER_DEGIL + ")")
    return kod, re.compile(ad), liste, bas


def _bul(metin: str, il: str) -> list[str]:
    kod, ad, liste, bas = _derle(il)
    out: list[str] = []
    for m in [*liste.finditer(metin), *bas.finditer(metin)]:
        onceki = metin[:m.start()].split()[-1:]
        if (m.groupdict().get("ek") or "").endswith("n") and onceki and onceki[0] != il \
                and re.fullmatch(r"[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]+", onceki[0]):
            continue  # kişi soyadı: "Ahmet Kartal'ın"
        for a in ad.findall(m.group(1)):
            if kod[a] not in out:
                out.append(kod[a])
    return out


def anilan_ilceler(k: dict) -> list[str]:
    """İl belediyesinin kararında yer olarak anılan ilçelerin kodları, geçiş sırasıyla.

    Başlık ile özet bütünüyle başka ilçeleri gösteriyorsa (kaynakta başlığı karışmış kayıtlar)
    hangisinin doğru olduğu bilinemez, boş döner."""
    b = belediyeler().get(k["belediye"]) or {}
    if b.get("ilce") or not b.get("il") or not _derle(b["il"]):
        return []
    baslik = list(dict.fromkeys(_bul(k.get("baslik") or "", b["il"]) + _bul(k.get("konu") or "", b["il"])))
    ozet = _bul(k.get("halk_ozeti") or "", b["il"])
    if baslik and ozet and not set(baslik) & set(ozet):
        return []
    return list(dict.fromkeys(baslik + ozet))
