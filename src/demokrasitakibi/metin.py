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
