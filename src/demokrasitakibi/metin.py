"""PDF'ten metin çıkarma ve Türkçe metin normalleştirme."""
from __future__ import annotations

import re
import unicodedata


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def kucuk(s: str) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme (I→ı, İ→i)."""
    return norm(s).replace("I", "ı").replace("İ", "i").lower().replace("i̇", "i")


def bosluk(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def pdf_metni(veri: bytes) -> str:
    """PDF baytlarından metni çıkarır. Taranmış (görüntü) PDF'lerde boş döner; OCR 3. adımda."""
    import pymupdf

    with pymupdf.open(stream=veri, filetype="pdf") as doc:
        return "\n".join(p.get_text() for p in doc)


_AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7,
          "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}


def tarih_cevir(s: str | None) -> str | None:
    """'05.11.2026', '05/11/2026', '2026-11-05' ya da '5 Kasım 2026' → '2026-11-05'."""
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{4})", s)
    if m and kucuk(m.group(2)) in _AYLAR:
        return f"{m.group(3)}-{_AYLAR[kucuk(m.group(2))]:02d}-{int(m.group(1)):02d}"
    return None


def tarih_bul(metin: str) -> str | None:
    """Karar metnindeki 'Karar Tarihi: 05.11.2026' ifadesinden tarihi çıkarır."""
    m = re.search(r"KARAR\s+TAR[İI]H[İI]\s*:?\s*(\d{1,2}[./]\d{1,2}[./]\d{4})", metin, re.I)
    return tarih_cevir(m.group(1)) if m else None


def konu_bul(metin: str) -> str:
    """Karar metnindeki 'KARAR KONUSU “...”' ya da 'KONU : ...' ifadesinden konuyu çıkarır."""
    m = re.search(r"KARAR\s+KONUSU\s*:?\s*[“\"]([^”\"]{3,400})[”\"]", metin)
    if not m:
        m = re.search(r"\bKONU(?:SU)?\s*:\s*(.{3,400}?)(?:\s+TEKL[İI]F\b|\s+[İI]LG[İI]\b|$)", metin)
    return bosluk(m.group(1)) if m else ""


def karar_no_bul(metin: str) -> int | None:
    """'Karar No 118', 'KARAR NO : 2026/118' gibi ifadelerden karar numarası."""
    m = re.search(r"KARAR\s+(?:NO|SAYISI)\s*[:.]?\s*(?:\d{4}\s*/\s*)?(\d{1,4})\b", metin, re.I)
    return int(m.group(1)) if m else None
