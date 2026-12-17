"""Sancaktepe Belediyesi: aylık "Meclis Karar Özeti ve Raporu" duyuruları.

Belediye Meclisi sayfasında karar yok; e-Belediye'deki "Meclis Encümen Kararları" ekranı
(e-belediye.sancaktepe.bel.tr/MeclisEncumenKararlari/Index/) giriş istiyor. Kararlar ise
her ay Duyurular'da yayımlanıyor (17 Aralık 2026'da Türkiye IP'sinden incelendi, Ekim 2024'ten beri):

    /sancaktepe/duyurular/meclis-karar-ozeti-ve-raporu-2026-12-17-32-36-11/
      → /documents/693/Meclis_Karar_Özeti_ve_Raporu.pdf

Duyurular sayfası sayfalanmıyor; duyurular sitenin aramasıyla bulunur
(/search/results/?query=meclis+karar). Site yalnızca Türkiye'den açılıyor.

PDF'in ilk sayfaları karar özeti, her karar üç satırlık bir künye:

    Karar No      150
    1- Karar Tarihi  10.12.2026
    Karar Özeti   Kadro Derece Değişikliği Hakkındaki Hukuk ve Tarifeler Komisyonunun 2026/29 Nolu
                  Raporu Komisyondan geldiği şekliyle oybirliği ile kabul edildi.

ardından özette anılan komisyon raporlarının tam metni gelir ("HUKUK VE TARİFELER KOMİSYONU
RAPORU / RAPOR NO : 2026/29 / TARİHİ : 08.12.2026 / TEKLİFİN ÖZÜ … / KOMİSYON İNCELEMESİ VE
KARARI …"). Her karara özetinin yanında kendi raporu da eklenir: mahalle, ada/parsel ve
tutarlar çoğunlukla yalnız raporda yazar.

PDF metin katmanlı ama Türkçe harfli yazı tipi ToUnicode tablosu olmadan gömülü: metin
okuyucular harf yerine glif numarası verir (".DUDU" = "Karar"). `pdf_satirlari` bu
glifleri gömülü yazı tipinin kendi karakter tablosundan geri çevirir; çözülemeyen sayfalar
Tesseract kuruluysa OCR ile okunur. Künye iki sütunlu olduğundan metin koordinata göre
satır satır kurulur.
"""
from __future__ import annotations

import html
import logging
import re
import urllib.parse
from dataclasses import replace

from ..gundem import GundemMaddesi, ekle, eslestir, gundem_tarihi, maddeleri_ayir
from ..metin import bosluk, kucuk, ocr_var, sayfa_ocr, tarih_cevir
from ..models import Belge, Karar
from .ortak import baglantilar, html_metin
from .ozet_pdf import TopluPdfAdaptor, yil_ay

log = logging.getLogger(__name__)

SAYFA_AYRACI = "\f"

KUNYE = re.compile(r"Karar[ \t]*No[ \t]*[:.]?\s*(?P<no>[\dlI|]{1,4})(?![\dlI|]|[ \t]*/)", re.I)
KARAR_TARIHI = re.compile(r"Karar\s*Tarihi\s*[:.]?\s*(\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4})", re.I)
OZET_ETIKETI = re.compile(r"Karar\s*[ÖO]zeti\s*[:.]?", re.I)
SIRA = re.compile(r"(?m)^\s*\d{1,3}\s*[-–.]\s*(?=Karar\b|$)")
BASLIK_TARIHI = re.compile(r"(\d{1,2}[./]\d{1,2}[./]\d{4})\s*TAR[İI]H[İI]NDE\s+YAPILAN", re.I)
RAPOR_NO = re.compile(r"RAPOR\s*NO\s*[:.]?\s*(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})", re.I)
# Özette raporun anılışı: "… Komisyonunun 2026/64 Nolu Ortak Raporu …"
OZET_RAPORU = re.compile(r"(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})\s*Nolu\s*(?P<ortak>Ortak\s*)?Rapor", re.I)
_RAKAM = str.maketrans({"l": "1", "I": "1", "|": "1"})


# --- PDF metni -------------------------------------------------------------------------

def _ad(s: str) -> str:
    s = s.split("+", 1)[1] if re.match(r"^[A-Z]{6}\+", s or "") else (s or "")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _glif_tablolari(doc, sayfa) -> dict[str, dict[int, str]]:
    """Sayfadaki ToUnicode'suz Type0 (Identity-H) yazı tipleri için glif no → karakter."""
    import pymupdf

    tablolar: dict[str, dict[int, str]] = {}
    for xref, _ext, tur, taban, *_ in sayfa.get_fonts(full=True):
        if tur != "Type0" or doc.xref_get_key(xref, "ToUnicode")[0] != "null":
            continue
        try:
            tampon = doc.extract_font(xref)[3]
            if not tampon:
                continue
            yt = pymupdf.Font(fontbuffer=tampon)
            tablo: dict[int, str] = {}
            for cp in yt.valid_codepoints():
                gid = yt.has_glyph(cp)
                if gid and gid not in tablo:
                    tablo[gid] = chr(cp)
            if tablo:
                tablolar[_ad(taban)] = tablo
        except Exception as e:  # bozuk ya da okunamayan gömülü yazı tipi: o sayfa OCR'a kalır
            log.debug("yazı tipi okunamadı %s: %s", taban, e)
    return tablolar


def _tablo_bul(tablolar: dict[str, dict[int, str]], ad: str) -> dict[int, str] | None:
    a = _ad(ad)
    for k, t in tablolar.items():
        if a and (k == a or k.startswith(a) or a.startswith(k)):
            return t
    return None


def _bozuk_mu(s: str) -> bool:
    """Metin hâlâ glif numaralarından mı oluşuyor? (kontrol karakterleri, harfsiz sayfa)"""
    t = re.sub(r"\s", "", s)
    if len(t) < 30:
        return True
    kotu = sum(1 for c in t if ord(c) < 32 or c == "\ufffd" or 0x80 <= ord(c) < 0xA0)
    harf = sum(1 for c in t if c.isalpha())
    return kotu / len(t) > 0.02 or harf / len(t) < 0.5 or not re.search(r"(?i)[aeıioöuü]{1}\w", t)


def sayfa_satirlari(doc, sayfa) -> str:
    """Bir sayfanın metni, koordinata göre satır satır (iki sütunlu künye tek satırda kalır)."""
    tablolar = _glif_tablolari(doc, sayfa)
    parcalar = []  # (y ortası, yükseklik, x, metin)
    for blok in sayfa.get_text("dict")["blocks"]:
        for satir in blok.get("lines", []):
            for span in satir["spans"]:
                metin = span["text"]
                tablo = _tablo_bul(tablolar, span["font"]) if tablolar else None
                if tablo:
                    metin = "".join(tablo.get(ord(c), c) for c in metin)
                if not metin.strip():
                    continue
                x0, y0, x1, y1 = span["bbox"]
                parcalar.append(((y0 + y1) / 2, y1 - y0, x0, metin))
    parcalar.sort(key=lambda p: (p[0], p[2]))
    satirlar: list[list] = []
    for p in parcalar:
        if satirlar and abs(p[0] - satirlar[-1][0][0]) <= max(2.5, 0.4 * min(p[1], satirlar[-1][0][1])):
            satirlar[-1].append(p)
        else:
            satirlar.append([p])
    sonuc = []
    for s in satirlar:
        s.sort(key=lambda p: p[2])
        sonuc.append(re.sub(r"[^\S\n]+", " ", " ".join(p[3].strip() for p in s)).strip())
    return "\n".join(sonuc)


def pdf_satirlari(veri: bytes, ocr: bool | None = None) -> str:
    """Sayfalar `SAYFA_AYRACI` ile ayrılmış metin; çözülemeyen sayfa OCR ile okunur."""
    import pymupdf

    if ocr is None:
        ocr = ocr_var()
    sayfalar = []
    with pymupdf.open(stream=veri, filetype="pdf") as doc:
        for sayfa in doc:
            t = sayfa_satirlari(doc, sayfa)
            if _bozuk_mu(t):
                if ocr:
                    t = sayfa_ocr(sayfa, psm=4)
                else:
                    log.warning("Sancaktepe PDF sayfası %d okunamadı (OCR için Tesseract gerekli)", sayfa.number + 1)
            sayfalar.append(t)
    return SAYFA_AYRACI.join(sayfalar)


# --- Kararlar ve raporlar ---------------------------------------------------------------

def _komisyonlar(s: str) -> list[str]:
    """Metinde geçen komisyon adlarının ilk sözcükleri: 'hukuk', 'plan', 'imar', 'eğitim' …"""
    t = kucuk(s)
    return re.findall(r"([a-zçğıöşü]+)(?:\s+(?:ve|,)\s*[a-zçğıöşü]+)*\s+komisyon", t)


def _baslik_mi(satir: str) -> bool:
    """Rapor başlığı satırı: büyük harfli, "KOMİSYON"/"RAPOR" geçen ("İMAR KOMİSYONU RAPORU")."""
    harf = [c for c in satir if c.isalpha()]
    return bool(harf) and sum(c.isupper() for c in harf) / len(harf) > 0.8 and bool(
        re.search(r"KOM[İI]SYON|RAPOR", satir))


def raporlari_ayir(metin: str) -> list[dict]:
    """Rapor sayfalarını raporlara böler: [{'yil', 'no', 'ortak', 'komisyonlar', 'metin'}]."""
    metin = metin.replace(SAYFA_AYRACI, "\n")
    eslesmeler = list(RAPOR_NO.finditer(metin))
    baslar = []
    for i, m in enumerate(eslesmeler):
        sinir = eslesmeler[i - 1].end() if i else 0
        bas = metin.rfind("\n", sinir, m.start()) + 1 or m.start()
        if bas <= sinir:
            bas = m.start()
        for _ in range(3):  # başlık en çok üç satır
            onceki = metin.rfind("\n", sinir, max(sinir, bas - 1)) + 1
            if onceki <= sinir or onceki >= bas or not _baslik_mi(metin[onceki:bas]):
                if sinir == 0 and onceki == 0 and _baslik_mi(metin[0:bas]):
                    bas = 0
                break
            bas = onceki
        baslar.append(bas)
    raporlar = []
    for i, m in enumerate(eslesmeler):
        son = baslar[i + 1] if i + 1 < len(baslar) else len(metin)
        baslik = metin[baslar[i]:m.start()]
        raporlar.append({
            "yil": int(m.group("yil")), "no": int(m.group("no")),
            "ortak": bool(re.search(r"(?i)ortak", baslik)),
            "komisyonlar": _komisyonlar(baslik),
            "metin": metin[baslar[i]:son].strip(),
        })
    return raporlar


def rapor_bul(ozet: str, raporlar: list[dict]) -> dict | None:
    """Özette "2026/29 Nolu Raporu" diye anılan raporu bulur (komisyonların numaraları ayrı)."""
    m = None
    for m in OZET_RAPORU.finditer(ozet):
        pass  # en son anılan rapor kararın dayandığı rapordur
    if not m:
        return None
    yil, no, ortak = int(m.group("yil")), int(m.group("no")), bool(m.group("ortak"))
    adaylar = [r for r in raporlar if (r["yil"], r["no"]) == (yil, no)]
    if len(adaylar) > 1:
        adaylar = [r for r in adaylar if r["ortak"] == ortak] or adaylar
    if len(adaylar) > 1:
        # "… Hakkındaki İmar Komisyonunun 2026/43 Nolu Raporu": konudaki "İmar Planı" değil,
        # "Hakkında"dan sonra anılan komisyon belirleyici
        h = kucuk(ozet[:m.start()])
        i = h.rfind("hakkında")
        anilan = _komisyonlar(h[i:] if i >= 0 else h)
        if anilan:
            adaylar = [r for r in adaylar if r["komisyonlar"][:1] == anilan[:1]] or adaylar
    return adaylar[0] if len(adaylar) == 1 else None


def belge_adresleri(sayfa: str, taban: str) -> list[str]:
    """Duyuruya gömülü (iframe) ya da bağlantılı belgeler: /documents/<id>/<ad>.pdf"""
    gorulen = []
    for m in re.finditer(r'(?:src|href)=["\']([^"\']*/documents/\d+/[^"\']+\.pdf)["\']', sayfa, re.I):
        u = urllib.parse.urljoin(taban, html.unescape(m.group(1)))
        if u not in gorulen:
            gorulen.append(u)
    return gorulen


def duyuru_metni(sayfa: str) -> str:
    """Duyurunun kendi metni (PDF'siz eski duyurular): numaralı listeler "1. …" satırı olur,
    menü ve yan sütundaki duyuru başlıkları atılır."""
    sayac = [0]

    def li(m):
        sayac[0] += 1
        return f"\n{sayac[0]}. "

    s = re.sub(r"(?i)<ol\b[^>]*>", lambda m: sayac.__setitem__(0, 0) or "\n", sayfa)
    s = re.sub(r"(?i)<li\b[^>]*>", li, s)
    metin = html_metin(s)
    bas = max(metin.find("Sonraki\n"), 0)
    son = metin.find("\nPaylaş", bas)
    return metin[bas + (8 if bas else 0):son if son > 0 else len(metin)].strip()


def konu_basligi(ozet: str) -> str:
    """'Kadro Derece Değişikliği Hakkındaki Hukuk ve …' → 'Kadro Derece Değişikliği Hakkında'."""
    m = re.search(r"(?i)^(.{8,250}?)\s+Hakk[ıi]nda(?:ki)?\b", ozet)
    if m:
        return bosluk(m.group(1)) + " Hakkında"
    return bosluk(ozet)[:200]


class SancaktepeAdaptor(TopluPdfAdaptor):
    TABAN = "https://www.sancaktepe.bel.tr"
    ARAMALAR = ("meclis karar özeti", "meclis karar", "karar özeti")
    OZET = True
    belge_metni = staticmethod(pdf_satirlari)
    onbellek = None  # gündem PDF'leri için; None: topla.VARSAYILAN_ONBELLEK/<belediye>
    _gundem: list[GundemMaddesi] | None = None

    def duyurular(self) -> list[tuple[str, str]]:
        """Karar özeti duyuruları (adres, başlık), aramanın sırasıyla (yeniden eskiye)."""
        sonuc: list[tuple[str, str]] = []
        for q in self.ARAMALAR:
            s = self.getir_metin(f"{self.TABAN}/search/results/?query={urllib.parse.quote_plus(q)}")
            for url, ad in baglantilar(s, self.TABAN, r"/duyurular/[^\"'?#]*karar-ozet"):
                if url not in [u for u, _ in sonuc]:
                    sonuc.append((url, ad))
                elif ad and len(ad) > len(dict(sonuc)[url]):
                    sonuc = [(u, ad if u == url else a) for u, a in sonuc]
        return sonuc

    def kararlari_listele(self):
        for url, ad in self.duyurular():
            m = re.search(r"-(20\d\d)-(\d\d)-(\d\d)-\d\d-\d\d-\d\d/?$", url)
            ya = yil_ay(ad + " " + url)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad,
                        ham={"belge": ad, "yil": ya[0] or None, "ay": ya[1] or None, "ozet_mi": True,
                             "yayin_tarihi": f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None})

    def hazirla(self, karar: Karar) -> None:
        """Duyurunun PDF'i (sayfaya iframe ile gömülü); PDF yoksa (2024 duyuruları) künye sayfanın kendisinde."""
        s = self.getir_metin(karar.kaynak_url)
        pdf = belge_adresleri(s, self.TABAN)
        if pdf:
            karar.belgeler = [Belge(url=u, dosya_adi=urllib.parse.unquote(u.rsplit("/", 1)[-1])) for u in pdf]
            return
        metin = duyuru_metni(s)
        if not KUNYE.search(metin):
            raise ValueError("duyuruda karar özeti PDF'i ya da künyesi yok")
        karar.metin = metin

    # --- Gündem ---------------------------------------------------------------------

    def gundem_duyurulari(self) -> list[tuple[str, str]]:
        sonuc: list[tuple[str, str]] = []
        for q in ("meclis gündemi", "gündem"):
            s = self.getir_metin(f"{self.TABAN}/search/results/?query={urllib.parse.quote_plus(q)}")
            for url, ad in baglantilar(s, self.TABAN, r"/duyurular/[^\"'?#]*gundem"):
                if url not in [u for u, _ in sonuc]:
                    sonuc.append((url, ad))
        return sonuc

    def gundem_maddeleri(self) -> list[GundemMaddesi]:
        """Tüm gündem duyurularının maddeleri (bir çalıştırmada bir kez okunur, PDF'ler önbellekte)."""
        if self._gundem is not None:
            return self._gundem
        from ..topla import VARSAYILAN_ONBELLEK, belge_indir

        self._gundem = []
        try:
            duyurular = self.gundem_duyurulari()
        except Exception as e:
            log.warning("Sancaktepe gündem listesi alınamadı: %s", e)
            return self._gundem
        for url, _ad in duyurular:
            try:
                s = self.getir_metin(url)
                pdf = belge_adresleri(s, self.TABAN)
                if pdf:
                    metin = "\n".join(pdf_satirlari(belge_indir(u, self.onbellek or VARSAYILAN_ONBELLEK / self.belediye))
                                      for u in pdf)
                else:
                    metin = duyuru_metni(s)
                m = re.search(r"-(20\d\d)-(\d\d)-(\d\d)-\d\d-\d\d-\d\d/?$", url)
                self._gundem += maddeleri_ayir(metin, gundem_tarihi(metin) or (
                    f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None), url)
            except Exception as e:  # bir gündem okunamazsa kararlar yine alınır
                log.warning("Sancaktepe gündemi okunamadı %s: %s", url, e)
        return self._gundem

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        r = RAPOR_NO.search(metin)
        if r:
            # Rapor bölümü, ilk "RAPOR NO"nun bulunduğu sayfanın başından başlar
            sayfa_basi = metin.rfind(SAYFA_AYRACI, 0, r.start())
            ozet_metni, rapor_metni = metin[:max(0, sayfa_basi)], metin[max(0, sayfa_basi):]
            if not KUNYE.search(ozet_metni):  # sayfa ayracı yoksa (ör. OCR'lı tek parça)
                ozet_metni, rapor_metni = metin[:r.start()], metin[r.start():]
        else:
            ozet_metni, rapor_metni = metin, ""
        raporlar = raporlari_ayir(rapor_metni)
        b = BASLIK_TARIHI.search(ozet_metni)
        oturum = tarih_cevir(b.group(1)) if b else None
        eslesmeler = list(KUNYE.finditer(ozet_metni))
        if not eslesmeler:
            raise ValueError("karar özetinde 'Karar No' künyesi bulunamadı")
        parcalar: list[Karar] = []
        for i, m in enumerate(eslesmeler):
            no = int(m.group("no").translate(_RAKAM))
            son = eslesmeler[i + 1].start() if i + 1 < len(eslesmeler) else len(ozet_metni)
            govde = ozet_metni[m.end():son].replace(SAYFA_AYRACI, "\n")
            t = KARAR_TARIHI.search(govde)
            tarih = tarih_cevir(re.sub(r"\s", "", t.group(1))) if t else oturum
            govde = KARAR_TARIHI.sub(" ", govde)
            govde = SIRA.sub(" ", govde)
            govde = OZET_ETIKETI.sub(" ", govde)
            govde = re.sub(r"(?m)^\s*\d{1,3}\s*[-–]\s*$", " ", govde)  # tek başına kalan sıra no
            ozet = bosluk(govde)
            # Sayfa altındaki sayfa numarası ya da sonraki kararın sıra numarası
            ozet = re.sub(r"\s+\d{1,3}\s*[-–]?$", "", ozet)
            if not ozet:
                continue
            rapor = rapor_bul(ozet, raporlar)
            kid = f"{karar.kaynak_id}#{no}"
            if any(p.kaynak_id == kid for p in parcalar):
                kid = f"{kid}-{i}"
            baslik = konu_basligi(ozet)
            parcalar.append(replace(
                karar, kaynak_id=kid, karar_no=no, tarih=tarih, baslik=baslik, konu=baslik, belgeler=list(karar.belgeler),
                metin=ozet + (f"\n\n{rapor['metin']}" if rapor else ""),
                ham={**karar.ham, "toplu_kaynak": karar.kaynak_id, "ozet": ozet,
                     "rapor": f"{rapor['yil']}/{rapor['no']}" if rapor else None},
            ))
        if parcalar:
            for k, madde, skor in eslestir(parcalar, self.gundem_maddeleri()):
                ekle(k, madde, skor)
        return parcalar
