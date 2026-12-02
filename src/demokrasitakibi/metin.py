"""PDF'ten metin çıkarma ve Türkçe metin normalleştirme."""
from __future__ import annotations

import logging
import os
import re
import unicodedata


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def kucuk(s: str) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme (I→ı, İ→i)."""
    return norm(s).replace("I", "ı").replace("İ", "i").lower().replace("i̇", "i")


def metin_parmak_izi(s: str) -> str:
    """Metnin kısa özeti; metin değişince Halk Özeti'nin yenilenmesi için."""
    import hashlib

    return hashlib.sha1((s or "").encode("utf-8")).hexdigest()[:16]


def bosluk(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


_OCR_YOK = False  # Tesseract bulunamadıysa her sayfada yeniden denenmez


def _ocr(sayfa) -> str:
    """Taranmış sayfayı Tesseract ile okur (Türkçe dil paketi: tesseract-ocr-tur)."""
    global _OCR_YOK
    if _OCR_YOK or os.environ.get("DT_OCR", "1") == "0":
        return ""
    try:
        tp = sayfa.get_textpage_ocr(language=os.environ.get("DT_OCR_DIL", "tur"), dpi=300, full=True)
        return sayfa.get_text(textpage=tp)
    except Exception as e:  # Tesseract kurulu değil ya da dil paketi eksik
        _OCR_YOK = True
        logging.getLogger(__name__).warning("OCR kullanılamıyor (%s); taranmış belgeler boş kalacak", e)
        return ""


def pdf_metni(veri: bytes) -> str:
    """PDF baytlarından metni çıkarır.

    Metin katmanı olmayan (taranmış) sayfalar, Tesseract kuruluysa OCR ile
    okunur. Kurulu değilse bu sayfalar boş döner ve Halk Özeti "metin_yok"
    olarak işaretlenir. DT_OCR=0 ile kapatılabilir.
    """
    import pymupdf

    with pymupdf.open(stream=veri, filetype="pdf") as doc:
        sayfalar = []
        for p in doc:
            t = p.get_text()
            if len(t.strip()) < 20 and p.get_images():
                t = _ocr(p) or t
            sayfalar.append(t)
        return "\n".join(sayfalar)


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
