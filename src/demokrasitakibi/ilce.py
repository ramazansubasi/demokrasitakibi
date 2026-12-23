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

from .kayit import belediyeler, mahalleler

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


# ---------------------------------------------------------------- ilçe belediyesinin mahallesi bulunamayan kararı

# Konusu bir yer olan kategoriler; bunlarda metinde yer sözcüğü de geçiyorsa ilçe sınırı çizilir
YER_KATEGORILERI = {"İmar", "Kentsel dönüşüm", "Park ve yeşil alan", "İsim verme", "Ulaşım", "Altyapı ve temizlik",
                    "Taşınmaz"}
_PARSEL = re.compile(r"\d\s*(?:nolu\s+|numaralı\s+|sayılı\s+)?(?:ada|parsel)(?:de|da|nin|in|ler|lar|\b)")
_YER = re.compile(r"\bparsel|imar plan|mahalle(?:si|leri)|cadde(?:si|leri)|soka[kğ]|meydanı|parkı|bulvarı|mevkii|köyü", re.I)
_YER_DISI = re.compile(r"kardeş (?:şehir|kent|belediye)|yurt\s?dışı|görevlendiril|ihtisas komisyon|komisyon\w* üye|seçildi", re.I)
_BELEDIYE = re.compile(r"([A-ZÇĞİÖŞÜ][\wçğıöşüâîû-]+) Belediye(?:si|lerinin)")


def yer_karari(k: dict, kategori: str) -> bool:
    """Karar ilçedeki bir yer hakkında mı? (kadro, bütçe, yönetmelik, kardeş şehir gibi kararlar değildir)"""
    metin = f"{k.get('baslik') or ''} {k.get('halk_ozeti') or ''}"
    if _YER_DISI.search(metin):
        return False
    kendi = (belediyeler().get(k["belediye"]) or {}).get("ilce")
    if kendi and any(ad not in (kendi, "Büyükşehir") for ad in _BELEDIYE.findall(metin)):
        return False  # başka bir belediyeye yardım, ortak iş: yer bu ilçede olmayabilir
    return bool(_PARSEL.search(metin) or (kategori in YER_KATEGORILERI and _YER.search(metin)))


@lru_cache(maxsize=None)
def _mahalle_derle(kod: str):
    ilce = (belediyeler().get(kod) or {}).get("ilce")
    adlar = [m for m in mahalleler(kod) if m not in ("Merkez", "Yeni", "Nizam", ilce)]
    if not ilce or not adlar:
        return None
    return re.compile(
        r"(?<![\wçğıöşüÇĞİÖŞÜ'’–-])(" + "|".join(sorted(map(re.escape, adlar), key=len, reverse=True)) + ")"
        r"(?:['’][dt][ea](?:ki)?(?![\wçğıöşü])|\s+(?:[Mm]erkez\s+)?(?:\d+\s+(?:pafta|ada|parsel)"
        r"|(?:[Uu]ygulama\s+)?(?:[İi]mar\s+)?[Pp]lan))")


def ozetteki_mahalleler(k: dict) -> list[str]:
    """Başlık ve özette "Mahallesi" denmeden yer olarak geçen mahalleler: "Alibeyköy'deki", "Taşoluk 4144 ada".

    Yalnız harita için; karar o mahallenin listesine eklenmez."""
    if not (rx := _mahalle_derle(k["belediye"])) or "mahalleler" in (k.get("halk_ozeti") or ""):
        return []  # "Yeni, Dumlupınar ve Kaynarca mahallelerinde": bir kısmını çizmek kapsamı yanlış gösterir
    return list(dict.fromkeys(
        m.group(1) for m in rx.finditer(f"{k.get('halk_ozeti') or ''} . {k.get('baslik') or ''}")))
