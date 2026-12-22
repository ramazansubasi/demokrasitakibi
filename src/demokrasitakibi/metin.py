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


def _tc_gecerli(s: str) -> bool:
    d = [int(c) for c in s]
    return (d[0] != 0 and (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9]
            and sum(d[:10]) % 10 == d[10])


def tc_gizle(s: str) -> str:
    """Kararlarda açık yazılmış T.C. kimlik numaralarını yıldızlar.

    Yalnız sağlama basamakları tutan 11 haneli sayılara dokunur; evrak, telefon ve
    parsel numaraları olduğu gibi kalır.
    """
    return re.sub(r"(?<!\d)\d{11}(?!\d)", lambda m: "*" * 11 if _tc_gecerli(m[0]) else m[0], s)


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
    # Word belgeleri (Bayrampaşa) ve arşivler (Pendik: ay başına RAR/ZIP, içinde karar başına PDF)
    if veri[:4] == b"PK\x03\x04":
        return zip_metni(veri, ocr)
    if veri[:4] == b"Rar!":
        return rar_metni(veri, ocr)
    # Eski Kartal kararları (2009–2015): .rtf ve RTF içerikli .doc, Word'den kaydedilmiş .htm, gerçek .doc
    bas = veri[:512].lstrip(b"\xef\xbb\xbf \t\r\n")
    if bas.startswith(b"{\\rtf"):
        return rtf_metin(veri.decode("latin-1"))
    if re.match(rb"(?i)<(!doctype html|html|\?xml)", bas):
        return html_belge_metni(veri)
    if veri[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return word97_metni(veri)
    parcalar = []
    with pymupdf.open(stream=veri, filetype="pdf") as doc:
        for sayfa in doc:
            t = sayfa.get_text()
            if ocr and (zorla or len(t.strip()) < 30) and sayfa.get_images():
                t = sayfa_ocr(sayfa, psm=psm)
            parcalar.append(t)
    return "\n".join(parcalar)


# Arşivdeki her dosyanın metni bu başlıkla başlar; adaptörler dosya adından karar no/konu okur.
DOSYA_BASLIGI = "[[DOSYA: {}]]"
DOSYA_DESENI = r"\[\[DOSYA: (?P<dosya>[^\]]+)\]\]"
_BELGE_UZANTILARI = (".pdf", ".docx", ".doc", ".rtf", ".htm", ".html", ".jpg", ".jpeg", ".png", ".zip", ".rar")


def docx_metni(veri: bytes) -> str:
    """Word (.docx) belgesinin paragraf ve tablo hücrelerini satır satır döndürür."""
    import html
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        x = z.read("word/document.xml").decode("utf-8", errors="replace")
    x = re.sub(r"<w:tab/>", "\t", x)
    x = re.sub(r"</w:p>|<w:br/>", "\n", x)
    return html.unescape(re.sub(r"<[^>]+>", "", x))


def html_belge_metni(veri: bytes) -> str:
    """Word'ün "Web sayfası" olarak kaydettiği .htm belgeleri: kodlama sayfadan okunur,
    Office üst verisi (<xml>, koşullu yorumlar) atlanır."""
    from .adapters.ortak import html_metin

    m = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", veri[:65536], re.I)
    try:
        s = veri.decode(m.group(1).decode("ascii") if m else "utf-8")
    except (LookupError, UnicodeDecodeError):
        s = veri.decode("cp1254", "replace")  # Türkçe Windows'ta kaydedilmiş, kodlaması yazılmamış
    s = re.sub(r"(?is)<!--.*?-->|<xml\b.*?</xml>|<head\b.*?</head>", " ", s)
    return html_metin(s)


def word97_metni(veri: bytes) -> str:
    """Eski Word (.doc, OLE) belgesi: kuruluysa LibreOffice ile .docx'e, yoksa `antiword` ile metne çevrilir.

    LibreOffice'in düz metne çevirisi metin çerçevesindeki tabloları sessizce atlıyor (Aralık 2026,
    Esenler'in 05.11.2015 özetinde 82–88 numaralı kararlar kayboldu); .docx'e çevirip okumak
    çerçeveleri de alır.
    """
    import os
    import shutil
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        yol = os.path.join(d, "belge.doc")
        with open(yol, "wb") as f:
            f.write(veri)
        ofis = shutil.which("soffice") or shutil.which("libreoffice") or next(
            (y for y in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                         r"C:\Program Files (x86)\LibreOffice\program\soffice.exe") if os.path.exists(y)), None)
        if ofis:
            subprocess.run([ofis, "--headless", "--convert-to", "docx", "--outdir", d, yol],
                           capture_output=True, timeout=300)
            docx = os.path.join(d, "belge.docx")
            if os.path.exists(docx):
                with open(docx, "rb") as f:
                    metin = docx_metni(f.read())
                if metin.strip():
                    return metin
        if shutil.which("antiword"):
            r = subprocess.run(["antiword", "-m", "UTF-8.txt", "-w", "0", yol], capture_output=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", "replace")
    raise RuntimeError("eski Word belgesi okunamadı (antiword ya da LibreOffice gerekli)")


def _arsiv_dosyalari(dosyalar: list[tuple[str, bytes]], ocr: bool) -> str:
    parcalar = []
    for ad, icerik in sorted(dosyalar, key=lambda x: _dogal_sira(x[0])):
        if not ad.lower().endswith(_BELGE_UZANTILARI) or not icerik:
            continue
        try:
            t = pdf_metni(icerik, ocr)
        except Exception:  # bozuk ya da tanınmayan dosya: arşivin geri kalanı okunsun
            continue
        parcalar.append(DOSYA_BASLIGI.format(ad.replace("\\", "/").rsplit("/", 1)[-1]) + "\n" + t)
    return "\n".join(parcalar)


def _dogal_sira(ad: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", ad)]


def _zip_adi(info) -> str:
    # Windows'ta sıkıştırılmış Türkçe adlar UTF-8 bayrağı olmadan cp857 ile yazılır
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp857")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def zip_metni(veri: bytes, ocr: bool) -> str:
    """.docx ise Word metni, değilse arşivdeki belgelerin metni (dosya başlıklarıyla)."""
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        if "word/document.xml" in z.namelist():
            return docx_metni(veri)
        dosyalar = [(_zip_adi(i), z.read(i)) for i in z.infolist() if not i.is_dir()]
    return _arsiv_dosyalari(dosyalar, ocr)


def rar_programi() -> str | None:
    """RAR açabilen libarchive `bsdtar` (Linux: libarchive-tools; Windows 10+ `tar` budur)."""
    import shutil
    import sys

    if shutil.which("bsdtar"):
        return shutil.which("bsdtar")
    if sys.platform == "win32":
        return shutil.which("tar")
    return None


def yedek_rar_programi() -> str | None:
    """bsdtar'ın açamadığı RAR'lar (RAR5'in bazı türleri, bozuk başlıklar) için 7-Zip ya da unrar."""
    import os
    import shutil

    for ad in ("7z", "7za", "unrar"):
        if shutil.which(ad):
            return shutil.which(ad)
    for yol in (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if os.path.exists(yol):
            return yol
    return None


def _rar_ac(arsiv, hedef) -> None:
    import subprocess

    prog = rar_programi()
    yedek = yedek_rar_programi()
    if prog is None and yedek is None:
        raise RuntimeError("RAR açmak için bsdtar gerekli (apt install libarchive-tools)")
    if prog is not None:
        try:
            subprocess.run([prog, "-xf", str(arsiv), "-C", str(hedef)], check=True,
                           capture_output=True, timeout=600)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if yedek is None:
                raise
            for p in list(hedef.rglob("*"))[::-1]:  # yarım kalan çıktı yedek programın üzerine yazmasın
                p.unlink() if p.is_file() else p.rmdir()
    if "unrar" in yedek.lower():
        komut = [yedek, "x", "-o+", "-y", str(arsiv), str(hedef) + "/"]
    else:
        komut = [yedek, "x", "-y", f"-o{hedef}", str(arsiv)]
    subprocess.run(komut, check=True, capture_output=True, timeout=600)


def rar_metni(veri: bytes, ocr: bool) -> str:
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        arsiv = Path(d) / "a.rar"
        arsiv.write_bytes(veri)
        hedef = Path(d) / "x"
        hedef.mkdir()
        _rar_ac(arsiv, hedef)
        dosyalar = [(str(p.relative_to(hedef)), p.read_bytes()) for p in hedef.rglob("*") if p.is_file()]
    return _arsiv_dosyalari(dosyalar, ocr)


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
    m = (re.search(r"KARAR\s+TAR[İI]H[İI]?\s*[:.…=]*\s*(\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4})", metin, re.I)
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
