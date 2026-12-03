"""Model yanıtının denetimi: uydurma sayı, muğlak ifade, doğrulanamayan mahalle.

Yerel modeller küçük olduğu için yanıt olduğu gibi kabul edilmez. Burada
yakalanan sorunlar modele geri bildirilip özet bir kez daha istenir.
"""
from __future__ import annotations

import re

from ..mahalle import mahalle_bul
from ..metin import kucuk

# Kılavuzdaki "Yazma" örneklerinden türetilmiş muğlak kalıplar
MUGLAK_KALIPLAR = [
    r"\bbir park ya da\b", r"\bya da oyun alanı\b", r"\bçeşitli\b", r"\bbazı (?:yer|alan|sokak|cadde|mahalle)",
    r"\bilgili (?:yer|alan|taşınmaz|parsel)", r"\bdüzenleme yapıldı\b", r"\bdüzenleme yapılacak\b",
    r"\bkullanımı değişti\b", r"\bbelirli bir\b", r"\bçeşitli konularda\b",
]
# Hukuk dili: sade karşılığı olan sözcükler
HUKUK_DILI = ["mezkur", "müdürlüğünce", "tadilen", "istinaden", "binaen", "işbu", "muhtelif"]


def cumleler(s: str) -> list[str]:
    # "2.400", "m²'lik", "Dr." gibi noktalar cümle sonu sayılmaz
    parca = re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9\"“])", s.strip())
    return [p for p in parca if p.strip()]


def _rakam(s: str) -> str:
    return re.sub(r"[.,\s]", "", s)


def sayilar(s: str) -> set[str]:
    """Metindeki sayılar, binlik/ondalık ayıraçları atılmış halde ("2.400" → "2400")."""
    return {_rakam(m) for m in re.findall(r"\d+(?:[.,]\d+)*", s)}


def uydurma_sayilar(ozet: str, kaynak: str) -> list[str]:
    """Özette geçip kaynak metinde geçmeyen sayılar."""
    kaynakta = sayilar(kaynak)
    # "2026/118" gibi bitişik yazımlar ve tarih parçaları için ham rakam dizisi de aranır
    duz = re.sub(r"[.,\s]", "", kaynak)
    sonuc = []
    for m in re.findall(r"\d+(?:[.,]\d+)*", ozet):
        r = _rakam(m)
        if r in kaynakta or (len(r) >= 3 and r in duz):
            continue
        # tarih biçim farkı: "2026-11-05" kaynağında özetteki "05.11.2026"
        if re.fullmatch(r"\d{1,2}[.]\d{1,2}[.]\d{4}", m):
            g, a, y = m.split(".")
            if f"{y}-{int(a):02d}-{int(g):02d}" in kaynak:
                continue
        sonuc.append(m)
    return sonuc


def json_artigi(ozet: str) -> bool:
    """Küçük modeller bazen JSON'u bozup alan adlarını özetin içine taşır."""
    return bool(re.search(r"[\"“”]\s*(ozet|mahalleler|ozet_belirsiz|ilce|mahalle)\s*[\"“”]\s*:", ozet))


def muglak_ifadeler(ozet: str) -> list[str]:
    k = kucuk(ozet)
    bulunan = [re.search(x, k).group(0) for x in MUGLAK_KALIPLAR if re.search(x, k)]
    bulunan += [w for w in HUKUK_DILI if re.search(r"\b" + w + r"\b", k)]
    return bulunan


def mahalle_dogrula(mahalle: str, metin: str, bilinen: list[str]) -> str | None:
    """Mahalle metinde mahalle olarak anılıyorsa (ve biliniyorsa listedeki yazımıyla) döndürür."""
    ad = re.sub(r"\s+(mahallesi|mahalle|mah\.?|mh\.?)$", "", mahalle.strip(), flags=re.I).strip()
    if not ad or len(ad) > 40:
        return None
    if bilinen:
        eslesen = mahalle_bul(metin, bilinen)
        for b in eslesen:
            if kucuk(b) == kucuk(ad):
                return b
        return None
    # Mahalle listesi olmayan belediyeler: adın metinde "Mahallesi" ile geçmesi yeterli
    return ad if mahalle_bul(metin, [ad]) else None


def ilce_dogrula(ilce: str, metin: str, ilceler: dict[str, str]) -> str | None:
    """İlçe adını (ilceler: küçük harfli ad → kod) koda çevirir; ad metinde geçmiyorsa None."""
    k = kucuk(ilce.strip()).removesuffix(" ilçesi").strip()
    if k not in ilceler:
        return None
    return ilceler[k] if k in kucuk(metin) else None
