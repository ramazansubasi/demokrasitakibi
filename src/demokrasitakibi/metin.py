"""PDF'ten metin çıkarma ve Türkçe metin normalleştirme."""
from __future__ import annotations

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


def ocr_var() -> bool:
    import shutil
    return shutil.which("tesseract") is not None


def goruntu_ocr(goruntu: bytes, psm: int = 6) -> str:
    """PNG/JPEG baytlarını Tesseract (Türkçe) ile okur.

    psm 6: tek metin bloğu (varsayılan). psm 4: değişken boyutlu sütunlar; tablolu
    sayfalarda (ör. Avcılar'ın karar başlığı tablosu) hücreleri daha iyi okur.
    """
    import subprocess

    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "tur", "--psm", str(psm)],
                       input=goruntu, capture_output=True, timeout=300)
    return r.stdout.decode("utf-8", errors="replace")


def sayfa_ocr(sayfa, dpi: int = 300, psm: int = 6) -> str:
    """Bir PDF sayfasını görüntüye çevirip OCR ile okur."""
    return goruntu_ocr(sayfa.get_pixmap(dpi=dpi, colorspace="gray").tobytes("png"), psm=psm)


def pdf_metni(veri: bytes, ocr: bool | None = None, zorla: bool = False, psm: int = 6) -> str:
    """PDF (ya da taranmış JPEG/PNG) baytlarından metni çıkarır.

    Metin katmanı olmayan (taranmış) sayfalar, Tesseract kuruluysa OCR ile okunur
    (`apt install tesseract-ocr tesseract-ocr-tur`). ocr=False ile kapatılabilir.
    zorla=True: görüntülü her sayfa, metin katmanı olsa da OCR'lanır (bozuk OCR
    katmanı olan taranmış belgeler için).
    """
    import pymupdf

    if ocr is None:
        ocr = ocr_var()
    # Bazı belediyeler (ör. Kağıthane) kararı PDF yerine taranmış JPEG/PNG olarak koyar.
    if veri[:3] == b"\xff\xd8\xff" or veri[:8] == b"\x89PNG\r\n\x1a\n":
        return goruntu_ocr(veri, psm=psm) if ocr else ""
    parcalar = []
    with pymupdf.open(stream=veri, filetype="pdf") as doc:
        for sayfa in doc:
            t = sayfa.get_text()
            if ocr and (zorla or len(t.strip()) < 30) and sayfa.get_images():
                t = sayfa_ocr(sayfa, psm=psm)
            parcalar.append(t)
    return "\n".join(parcalar)


_AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7,
          "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}


def tarih_cevir(s: str | None) -> str | None:
    """'05.11.2026', '05/11/2026', '2026-11-05' ya da '5 Kasım 2026' / '05 Kasım, 2026' → '2026-11-05'."""
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+),?\s+(\d{4})", s)
    if m and kucuk(m.group(2)) in _AYLAR:
        return f"{m.group(3)}-{_AYLAR[kucuk(m.group(2))]:02d}-{int(m.group(1)):02d}"
    return None


def tarih_bul(metin: str) -> str | None:
    """Karar metnindeki 'Karar Tarihi: 05.11.2026' ya da 'Meclisinin 02.11.2026 tarihinde yapılan'
    ifadesinden tarihi çıkarır."""
    m = (re.search(r"KARAR\s+TAR[İI]H[İI]\s*[:.…]*\s*(\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4})", metin, re.I)
         or re.search(r"Meclis[İIi]n[İIi]n\s+(\d{1,2}[./]\d{1,2}[./]\d{4})\s+tarih", metin, re.I))
    return tarih_cevir(re.sub(r"\s+", "", m.group(1))) if m else None


def konu_bul(metin: str) -> str:
    """Karar metnindeki 'KARAR(IN) KONUSU “...”' ya da 'KONU : ...' ifadesinden konuyu çıkarır."""
    m = re.search(r"KARAR(?:IN)?\s+KONUSU\s*:?\s*[“\"]([^”\"]{3,400})[”\"]", metin)
    if not m:  # Tuzla 2021-2024: tırnaksız "KARARIN KONUSU ... Belediye meclisini teşkil eden"
        m = re.search(r"KARAR(?:IN)?\s+KONUSU\s*:?\s*(.{3,400}?)\s+(?:Belediye\s+meclisini|BELEDİYE\s+MECLİSİNİ)", metin)
    if not m:
        m = re.search(r"\bKONU(?:SU)?\s*:\s*(.{3,400}?)(?:\s+TEKL[İI]F\b|\s+[İI]LG[İI]\b|$)", metin)
    if not m:
        m = re.search(r"TEKL[İIi]F[İIi]?N?\s+(?:ÖZÜ|Özü)[\s_:]*(.{3,400}?)\s*(?:TEKL[İI]F|Teklif|TALEP|RAPOR|GEREĞİ|Gereği)\b", metin)
    if not m:  # Maltepe (CityPlus): "KARARIN ÖZÜ : ... . TEKLİF :"
        m = re.search(r"KARARIN\s+ÖZÜ\s*:\s*(.{3,400}?)\s*\.?\s*(?:TEKL[İI]F|TALEP|İLGİ|$)", metin)
        return bosluk(m.group(1)).rstrip(" .") if m else ""
    return bosluk(m.group(1))


def karar_no_bul(metin: str) -> int | None:
    """'Karar No 118', 'KARAR NO : 2026/118', 'KARAR NO ....084...' gibi ifadelerden karar numarası."""
    m = re.search(r"KARAR\s+(?:NO|SAYISI)\s*[:.…]*\s*(?:\d{4}\s*/\s*)?(\d{1,4})\b", metin, re.I)
    return int(m.group(1)) if m else None


_RTF_ATLA = {"fonttbl", "colortbl", "stylesheet", "info", "listtable", "listoverridetable", "header",
             "headerr", "headerl", "headerf", "footer", "footerr", "footerl", "footerf", "pict", "object",
             "themedata", "datastore", "latentstyles", "rsidtbl", "generator", "xmlnstbl"}
_RTF_PARCA = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\(.)|([{}])|([^\\{}]+)", re.S)


def rtf_metin(rtf: str, kodlama: str = "cp1254") -> str:
    """RTF belgesini düz metne çevirir (Üsküdar e-belediye karar metinleri RTF olarak geliyor).

    Biçim gruplarını (yazı tipi, renk, üst/alt bilgi) atlar; \\par satır sonu,
    \\'xx Windows-1254 baytı, \\uN Unicode karakteri olarak okunur.
    """
    yigin: list[tuple[bool, int]] = []
    atla, uc, atlanacak = False, 1, 0
    cikti: list[str] = []
    bayt = bytearray()

    def bosalt():
        if bayt:
            cikti.append(bayt.decode(kodlama, "replace"))
            bayt.clear()

    for m in _RTF_PARCA.finditer(rtf):
        kelime, sayi, onaltilik, kacis, parantez, duz = m.groups()
        if onaltilik is None:
            bosalt()
        if parantez == "{":
            yigin.append((atla, uc))
        elif parantez == "}":
            if yigin:
                atla, uc = yigin.pop()
        elif kacis is not None:
            if kacis == "*":
                atla = True
            elif not atla and kacis in "\\{}":
                cikti.append(kacis)
            elif not atla and kacis == "~":
                cikti.append(" ")
        elif kelime is not None:
            if kelime in _RTF_ATLA:
                atla = True
            elif atla:
                pass
            elif kelime in ("par", "line", "row", "sect", "page"):
                cikti.append("\n")
            elif kelime in ("tab", "cell"):
                cikti.append("\t")
            elif kelime == "uc":
                uc = int(sayi or 1)
            elif kelime == "u" and sayi:
                n = int(sayi)
                cikti.append(chr(n + 65536 if n < 0 else n))
                atlanacak = uc  # ardından gelen ANSI yedek karakter(ler)i
        elif onaltilik is not None:
            if atlanacak:
                atlanacak -= 1
            elif not atla:
                bayt.extend(bytes.fromhex(onaltilik))
        elif duz is not None and not atla:
            duz = duz.replace("\r", "").replace("\n", "")
            if atlanacak:
                k = min(atlanacak, len(duz))
                duz, atlanacak = duz[k:], atlanacak - k
            cikti.append(duz)
    bosalt()
    satirlar = (re.sub(r"[^\S\n]+", " ", x).strip() for x in "".join(cikti).splitlines())
    return "\n".join(x for x in satirlar if x)
