"""İzmir'in ilçe belediyeleri (24.12.2026'da incelendi). Her sınıf önce belgeleri listeler, sonra böler."""
from __future__ import annotations

import html
import json
import math
import re
import unicodedata
import urllib.parse
from collections import Counter
from dataclasses import replace
from datetime import date
from typing import Iterator

from ..http import _quote_url
from ..metin import bosluk, kucuk, tarih_bul, tarih_cevir
from ..models import Belge, Karar
from .ankara_ilceler import TARIH, BelgeAdaptor, _duz, _tarih
from .ankara_ilceler import ayin_gunu as _ayin_gunu
from .meclis_cms import kayitlar
from .ortak import baglantilar, html_metin, konu_cikar
from .ozet_pdf import yil_ay

DOSYA = r"(?i)\.(?:pdf|docx?|xlsx|jpe?g|png|rar|zip)(?:$|\?)"


def gun(s: str) -> str | None:
    """Başlık ya da dosya adındaki gün: "02.12.2024", "01-09-2025", "04_10_2019", "02112026"."""
    m = re.search(r"(?<!\d)(\d{1,2})[\s._/-]{1,3}(\d{1,2})[\s._/-]{1,3}(20\d\d)(?!\d)", s) \
        or re.search(r"(?<!\d)(\d\d)(\d\d)(20[012]\d)(?!\d)", s)
    return tarih_cevir(".".join(m.groups())) if m else None


def donem(*yazilar: str) -> str:
    """Yazıların ilk okunabilenindeki gün, ay ya da yıl: "2024-12-02", "2024-12", "2024"."""
    for s in yazilar:
        if g := gun(s):
            return g
    yil = ay = 0
    for s in yazilar:
        y, a = yil_ay(s)
        yil, ay = yil or y, ay or a
    return f"{yil}-{ay:02d}" if yil and ay else str(yil or "")


_RAKAM = str.maketrans("lI|OoıİSg", "111001159")


_KURUM = r"(?:Müdürlü\w+|Başkanlı\w+|Komisyon\w*|Birimi\w*|Encümeni?\w*|Rapor\w*|Önerge\w*)"
_YAZI = r"(?:yazı|önerge|müzekkere|rapor|dilekçe|talep)\w*"
# Kararın asıl konusundan önceki usul cümleleri: hangi birleşimde, hangi yazıyla, hangi komisyondan geldiği
_GIRIS = [re.compile(x, re.I) for x in (
    r"[a-zçğıöşü©®€£&]{1,2}\s+(?-i:(?=[A-ZÇĞİÖŞÜ]))",
    r"SAYISI\s+(?=\w)",
    r"(?:BAŞKANLIK\s+ÖNERGELERİ\W+)?(?:Önerge\s*)?\d{1,2}\s*[-–.)]\s*(?=[(\"“A-ZÇĞİÖŞÜ])",
    r"\([^()]{0,90}(?:Müdürlü|MÜDÜRLÜ|MDR)[^()]{0,90}\)\s*",
    r"Gündem\s+gereği\s+",
    r"Başkan\w*\s+[^.;:]{0,40}?açılış\s+konuşmasından\s+sonra\s*,?\s*(?:Meclis\s+üyelerine\s+dağıtılan\s+)?",
    r"(?:Belediye(?:miz)?\s+)?(?:Meclis\w*\s+)?(?:\d\d\.\d\d\.\d{4}\s+)?(?:\w+\s+Günü\s+)?(?:Saat\W+[\d.:\s]+['’]?\s?\w{2}\s+)?(?:yap\w+\s+)?20\d\d\s+Yılı\s+"
    r"[^.;:]{0,90}?(?:Birleşim|Toplantı)\w*(?:n?de|n?da|ne|na)\s+ait\s+[^;:]{0,160}?" + _YAZI + r"\s+olup,\s*",
    r"(?:[\w’'.\s]{0,60}?Meclis\w*\s+)?(?:\d\d\.\d\d\.\d{4}\s+)?[^.;]{0,20}?(?:Saat\W+[\d.:\s]+['’]?\s?\w{2}\s+)?(?:yap\w+\s+)?[^.;:]{0,60}?(?:\d\s*\.\s*|I+\.?\s*)?"
    r"(?:birleşim|toplantı|oturum)\w*(?:de|da|ne|na)n?,?\s+(?:(?:görüş|değerlen)\w+\s+)?[^.;:]{0,140}?(?:havale|iade)\s+(?:edilen|olunan)\s*[;:,]?\s*(?:ilgili\s+komisyon[^;:]{0,60}(?:bulunan|edilen)\s*[;:]\s*)?",
    r"(?:[^.;:]{0,60}\s)?\d{1,2}[./]\d{1,2}[./]\d{4}\s+(?:tarih\w*)?\s*[,ve]{0,2}\s*(?:[EZ]\W{0,2})?[\w./\s-]{1,45}?\s+(?:sayı\w*|nolu)\s+[^;:.]{0,170}?" + _YAZI + r"(?:nda|sında|sıyla|yla|\s+ile|sı|ları\s+ile|nde|sinde|leri\s+ile)\s*[;:,.]\s*",
    r"Yapılan\s+(?:görüşme|müzakere)[^.;:]{0,80}[;,]\s*",
    r"[“”\"‘’']+\s*",
)]


def giris_at(metin: str) -> str:
    """Metnin başındaki usul cümlelerini atar; geriye konu kalmıyorsa metin olduğu gibi döner."""
    g = bosluk(metin).lstrip(" :;.,-–|_*")
    for _ in range(5):
        once = g
        for d in _GIRIS:
            if (m := d.match(g)) and len(g) - m.end() >= 40:
                g = g[m.end():].lstrip(" :;.,-–|_*")
        if g == once:
            break
    return g


def ilgisiz(g: str) -> str:
    """Baştaki "İlgi: 24.12.2021 tarihli dilekçe. İlgi dilekçe ile;" kararın konusunu söylemez."""
    son = r"(?:dilekçe(?:si|ler\w*)?|yazı(?:sı|mız|ları)?|karar[ıi]?|başvuru(?:su)?|yönetmeli[kğ]\w*)"
    ilk = g
    if re.match(r"(?i)[\W_]*[iı]̇?lgi\s*(?:[:;.,]|[a-zç]\s?\))", g):
        g = re.sub(r"^\W*\w+\s*[:;.,]?\s*", "", g, count=1)
        for _ in range(8):
            m = re.match(r"(?i)[a-zç1-9]?\s?[).-]?\s*.{0,300}?\b" + son + r"(?:\s+ve\s+ek\w*)?\s*[.,;]\s*(?=(?P<devam>[a-zç1-9]\s?\))|\S)", g)
            if not m:
                break
            g = g[m.end():]
            if not m.group("devam"):
                break
    g = re.sub(r"(?i)^\W*[iı]̇?lgi(?:de)?\s+(?:(?:sayılı|tarihli|kayıtlı)\s+)?(?:dilekçe|yazı|başvuru)\w*\s*(?:ile|gereği(?:nce)?|konu|ler\w*de)?\s*[;,:]?\s+", "", g)
    return ("İ" if g[:1] == "i" else g[:1].upper()) + g[1:] if len(g) > 40 else ilk


def ilk_cumle(metin: str, sinir: int = 300) -> str:
    """Özet yayımlayan belediyelerde konu ayrıca yazmaz: kararın ilk cümlesi, uzunsa kısaltılır."""
    g = giris_at(metin)
    g = ilgisiz(g)
    m = re.match(r"(.{30,}?[a-zçğıöşü]{4}[a-zçğıöşü’'”\")\]])\.\s+(?=[A-ZÇĞİÖŞÜ“\"])", g)
    g = m.group(1) if m else g
    return g if len(g) <= sinir else g[:sinir].rsplit(" ", 1)[0] + "…"


def basi_tamamla(konu: str, metin: str) -> str:
    """Madde numarası sanılıp atılan sayıyı geri koyar: "(5393) Sayılı Kanun", "(2014) Yılı", "(On Üç) İlde"."""
    if not re.match(r"(?i)(?:sayılı|yıllık|yılı|adet|numaralı|no\.?lu|ilde)\s", konu):
        return konu
    m = re.search(r"(?i)\b(\d{1,5}|on\s+üç|bir|iki|üç)[\s.]+" + re.escape(konu[:25]).replace("İ", "[İiı]̇?"), bosluk(metin))
    return f"{m.group(1)} {konu[:1].replace('İ', 'i').lower() if m.group(1).isdigit() else konu[:1]}{konu[1:]}" if m else konu


def cizgisiz(metin: str) -> str:
    """Taramada "1" yerine dik çizgi okunan yerleri düzeltir, kâğıt kenarından gelen çizgileri atar."""
    if "|" not in metin:
        return metin
    metin = re.sub(r"(?<=[a-zçğıöşü])\|(?=[a-zçğıöşü])", "l", metin)   # "Mahal|esi"
    metin = re.sub(r"(\bada,?[ ]+)\|(?=[\s,]+(?:parsel|nolu|no['’.]|ve\b|sayılı|numara))", r"\g<1>1", metin)
    metin = re.sub(r"(?m)(?<=[^\d\s|])([ ]+)\|(?= +(?:adet|parsel|nolu|no['’.]|yıl|numara|\(bir\)))", r"\g<1>1", metin)
    return re.sub(r"(?m)^[ ]*[|]+[ ]*|[ ]*[|]+[ ]*$|(?<= )[|]+ ", "", metin)


SONUC = (r"(?i)oy\s*(?:birli|çoklu)|kabul\s+edil|redded|karar\s+veril|havale|seçil|uygun\s+(?:görül|bulun)|ertelen"
         r"|komisyon\w*\s+gönderil|gündemden")


def imzasiz(metin: str) -> str:
    """Kararın sonundaki imza satırlarını atar: son cümleden sonra kısa, fiilsiz satırlardan başka bir şey yoksa."""
    m = re.search(r"(?s)\A(.*(?:karar\s+ver\w+|kabul\s+edil\w+|redded\w+|seçil\w+|yapıldı|edildi)\s*[.’”\"]*)\s*\n(.*)\Z", metin, re.I)
    return (m.group(1) if m and len(m.group(2)) < 400 else metin).strip()


_IMZA_DISI = re.compile(r"(?i)\b(?:ile|ve|için|olarak|tarafından|bir|olan|oyu?|sayılı|cetvel\w*|tarife\w*|mah|mahalle\w*|adet|toplam|asil|yedek|üyeler\w*|soyadı|komisyon\w*|eğitmen|teknisyen\w*|edildi|sonucu\w*)\b|\d{3}")


def imza_at(metin: str) -> str:
    """Karar cümlesinden sonra yalnız başkan ve kâtip adları (ve taranmış imzanın karalaması) kalmışsa atar;
    ardından gelen çizelge, liste ya da cümle durur."""
    ilk = max(len(metin) - 3000, 0)
    m = None
    for m in re.finditer(r"(?i)(?:karar\s+ver\w+|kabul\s+edil\w+|redded\w+|havale\s+edil\w+|seçil\w+)[\s.’”\"]*(?=\n)", metin[ilk:]):
        pass
    son = metin[ilk + m.end():] if m else ""
    if not re.search(r"(?i)başkan|k[aâ]tip", son) or len(bosluk(son)) > 500 or _IMZA_DISI.search(son):
        return metin
    return metin[:ilk + m.end()].rstrip()


def adsiz(metin: str) -> str:
    """Kararın başındaki üye listesini atar: küçük harfle başlayan sözcüğü olmayan ilk satırlar."""
    satirlar = metin.strip().splitlines()
    i = next((i for i, x in enumerate(satirlar) if re.search(r"(?:^|\s)(?!(?:ve|ile|an|am|az)\b)[a-zçğıöşü]{2,}", x)), 0)
    return "\n".join(satirlar[i:])


def madde_konu(metin: str) -> str:
    """"Gündemin 3. maddesi: ..." cümlesindeki konu; yoksa ilk cümle."""
    m = re.search(r"(?s)(?:Gündem|Önerge)[^:\n]{0,60}\s*[:;]\s*(.{15,})", metin)
    return ilk_cumle(m.group(1) if m else metin)


def usulsuz(metin: str) -> str:
    """Kararın gövdesi: "... görüşülmesine geçildi. Yazı okundu, dinlendi. Meclisimizce yapılan görüşmelerde;" ve
    "Başkan konuyu müzakereye açtı ... konunun oylamasına geçildi." sözlerinden sonrası; geriye az kalıyorsa metnin tamamı."""
    g = metin
    for d in (r"(?s)\A.{0,500}?görüşülmesine\s+geçildi\W+(?:\w+\s+okundu,?\s*dinlendi\W+)?",
              r"(?s)\A.{0,900}?oylamasına\s+geçildi[.,;\s]+",
              r"(?s)\A\s*(?:Meclisimizce\s+)?yapılan\s+(?:görüşme|müzakere)\w*(?:\s+(?:sonucunda|neticesinde))?\W+"):
        yeni = re.sub(d, "", g, count=1, flags=re.I)
        g = yeni if len(yeni) > 60 else g
    return g


_GARIP_HARF = str.maketrans({
    "\u0d74": "i", "\u09fb": "i", "\u0422": "T", "\u0435": "e", "\u0406": "I", "\u039f": "O", "\u019f": "ti", "\u01a8": "tı",
    "\ufb01": "fi", "\u0203": "â", "\u1d9f": "³", "\u20a3": "ğ", "\u1e9e": "ß", "\u201f": "’", "\u05f4": '"', "\u201a": ",", "\u037e": ";",
    "\u2010": "-", "\u2012": "–", "\uf02d": "-", "\uf0b7": "•", "\uf0d8": "•", "\uf075": "•", "\uf0a8": "•", "\uf0b1": "±",
    "\u200b": None, "\u200e": None, "\u200f": None, "\ufeff": None, "\ufe0f": None, "\xad": None})


def garip_harf(s: str) -> str:
    """Belgelerde Türkçe harf yerine geçen benzer işaretleri düzeltir: "Beled\u0d74ye" → "Belediye", "c" + çengel → "ç"."""
    if s.isascii():
        return s
    s = unicodedata.normalize("NFC", s.translate(_GARIP_HARF))
    return re.sub(r"\bĞ(?=[a-zçğıöşü])", "İ", re.sub("(?<=[iİ])\u0307", "", s.replace("ı\u0307", "i")))


def izmir_metni(veri: bytes, oku=None) -> str:
    """Tarayıcının sayfa görüntüsünün altına yazdığı görünmez metin Türkçe harfleri tanımıyor ("KARAR r.lnİrıİ");
    böyle sayfalar metin katmanı olsa da yeniden okunur."""
    import pymupdf

    from .. import metin as M
    if veri[:4] != b"%PDF" or not M.ocr_var():
        return M.pdf_metni(veri)
    sayfalar = []
    with pymupdf.open(stream=veri, filetype="pdf") as d:
        for s in d:
            t = s.get_text()
            if M.cizili(s, t) or s.get_images() and (len(t.strip()) < 30 or M.bozuk_katman(t) or _gorunmez(s)):
                t = (oku or M.sayfa_ocr)(s)
            sayfalar.append(t.translate(_ESKI_YAZI) if re.search("[Ģģ]", t) else t)
    return "\n".join(sayfalar)


# Eski Windows yazı tipleri (cp1254 → cp1257 karışması): "görüĢülmesi", "GAġGĠL", "ĠZMĠR"
_ESKI_YAZI = str.maketrans("ĢģġĠ", "şşŞİ")


def _gorunmez(sayfa) -> bool:
    parca = sayfa.get_texttrace()
    toplam = sum(len(p["chars"]) for p in parca)
    return sum(len(p["chars"]) for p in parca if p["type"] == 3 or p.get("opacity") == 0) > toplam / 2


def _cizgiler(sayim: list[int], esik: float) -> list[tuple[int, int]]:
    """Koyu nokta sayısı eşiği aşan art arda satırlar (ya da sütunlar): çizginin başı ve sonu."""
    c: list[tuple[int, int]] = []
    for i, n in enumerate(sayim):
        if n >= esik:
            c = [*c[:-1], (c[-1][0], i)] if c and i - c[-1][1] <= 3 else [*c, (i, i)]
    return c


def _kalin(seritler: list[bytes]) -> list[int]:
    """Her satırın (sütunun) komşularıyla birlikte koyu nokta sayısı: silik ve hafif eğik çizgi kopuk görünmesin."""
    b = [int.from_bytes(x, "big") for x in seritler]
    return [(b[max(i - 1, 0)] | x | b[min(i + 1, len(b) - 1)]).bit_count() for i, x in enumerate(b)]


def tablo_ocr(sayfa) -> str:
    """Taranmış çizgili tabloyu hücre hücre okur. Karar numarası satırın ortasında durduğu için sayfa düz okununca
    numaralar kayboluyor ya da komşu kararın metnine karışıyordu. Her tablo satırı tek satır olur, hücreler
    sekmeyle ayrılır; çizgi yoksa sayfa düz okunur."""
    import pymupdf

    from .. import metin as M
    z, tablo = 150 / 72, bytes(1 if i < 185 else 0 for i in range(256))

    def ciz(aci):
        px = sayfa.get_pixmap(matrix=pymupdf.Matrix(z, z).prerotate(aci), colorspace=pymupdf.csGRAY, alpha=False)
        return px, px.samples.translate(tablo), px.width, px.height, px.stride

    # Eğrilik: çizgi parçalarının en çok aynı hizaya geldiği eğim
    px, d, w, h, st = ciz(0)
    en = w // 24
    parca = [[y for y in range(h) if d[y * st + k * en:y * st + (k + 1) * en].count(1) >= en * 0.8] for k in range(24)]
    en_iyi, egim = 0, 0
    for e in range(-30, 31):
        oy: dict[int, int] = {}
        for k, ys in enumerate(parca):
            for y in ys:
                oy[y - round(e * k / 24)] = oy.get(y - round(e * k / 24), 0) + 1
        puan = sum(n * n for n in oy.values() if n > 6)
        if puan > en_iyi or puan == en_iyi and abs(e) < abs(egim):
            en_iyi, egim = puan, e
    aci = -math.degrees(math.atan2(egim, w))
    px, d, w, h, st = ciz(aci)
    yatay = _cizgiler(_kalin([d[y * st:y * st + w] for y in range(h)]), w * 0.55)

    def dikeyler(ust, alt):
        return _cizgiler(_kalin([d[(ust + 3) * st + x:(alt - 2) * st + x:st] for x in range(w)]), (alt - ust - 5) * 0.62)

    # Tek satırlık tabloda iki yatay çizgi vardır; başlık altı çizgilerinden sütunlarıyla ayrılır
    if len(yatay) < 2 or len(yatay) == 2 and (yatay[1][0] - yatay[0][1] < 60 or len(dikeyler(yatay[0][1], yatay[1][0])) < 4):
        return M.sayfa_ocr(sayfa)
    buyuk = sayfa.get_pixmap(matrix=pymupdf.Matrix(2 * z, 2 * z).prerotate(aci), colorspace=pymupdf.csGRAY, alpha=False)

    def oku(x0, y0, x1, y1, psm=6):
        k = pymupdf.IRect(buyuk.x + 2 * x0, buyuk.y + 2 * y0, buyuk.x + 2 * x1, buyuk.y + 2 * y1) & buyuk.irect
        if k.width < 20 or k.height < 20:
            return ""
        if not any(d[y * st + x0 + 3:y * st + x1 - 3].count(1) for y in range(y0 + 3, y1 - 3)):
            return ""
        g = pymupdf.Pixmap(pymupdf.csGRAY, k, False)
        g.copy(buyuk, k)
        cerceve = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(k.x0 - 20, k.y0 - 20, k.x1 + 20, k.y1 + 20), False)
        cerceve.clear_with(255)
        cerceve.copy(g, k)
        return M.goruntu_ocr(cerceve.tobytes("png"), psm=psm)

    cikti = [oku(0, 0, w, yatay[0][0])]
    for (_, ust), (alt, _) in zip(yatay, yatay[1:]):
        if alt - ust < 12:
            continue
        dikey = dikeyler(ust, alt)
        kenar = [0, *[x for c in dikey for x in c], w - 1]
        hucre = [bosluk(oku(a + 2, ust + 2, b - 1, alt - 1, 6 if b - a > w * 0.25 else 4))
                 for a, b in zip(kenar[::2], kenar[1::2])]
        cikti.append("\t".join(hucre[1:-1] if len(hucre) > 3 else hucre).rstrip())
    cikti.append(oku(0, yatay[-1][1] + 1, w, h))
    return "\n".join(c for c in cikti if c.strip())


def tablo_metni(veri: bytes) -> str:
    return izmir_metni(veri, tablo_ocr)


def kutulu_oku(sayfa, no: str = r"(?i)NUMARASI\W*((?:[\d.\s-]{6,30}/\s*)?\d{1,3})\b") -> str:
    """Tarih ve numara, metnin üstündeki çerçeveli kutuda; bütün sayfa okununca kayboluyorsa kutu ayrıca okunur."""
    import pymupdf

    from .. import metin as M
    t = M.sayfa_ocr(sayfa)
    if re.search(r"MECLİS\s+KARAR", t[:900]) and not re.search(no, t[:900]):
        r = sayfa.rect
        for psm in (4, 11):
            ust = M.goruntu_ocr(sayfa.get_pixmap(dpi=300, clip=pymupdf.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * 0.35)).tobytes("png"), psm=psm)
            n, trh = re.search(no, ust), re.search(r"(?i)TARİHİ\W*(" + TARIH + ")", ust)
            if n:
                return re.sub(r"(MECLİS\s+KARAR[^\n]*\n)", lambda m: f"{m.group(1)}KARAR TARİHİ:{trh.group(1) if trh else ''} "
                                                                        f"KARAR NUMARASI:{n.group(1)}\n", t, count=1)
    return t


def kutulu_metin(veri: bytes) -> str:
    return izmir_metni(veri, kutulu_oku)


def torbali_metin(veri: bytes) -> str:
    return izmir_metni(veri, lambda s: kutulu_oku(s, r"(?i)(5317\s?2231\s*[/.]\s*\d+\s*[/.]\s*\d{1,3})\b"))


def _ortak_sira(ps: list[Karar]) -> None:
    """Numaraların çoğu birer artıyorsa aradaki yanlış okunanı ("33, 28, 35", "58, 59, 660") düzeltir."""
    fark = [p.karar_no - i if p.karar_no else None for i, p in enumerate(ps)]
    ortak = max(set(fark) - {None}, key=fark.count, default=None)   # numara - sıra: belgenin çoğunda aynı
    iyi = [i for i, f in enumerate(fark) if f == ortak]
    if ortak is not None and len(iyi) >= max(3, 0.6 * len(ps)):
        for i, p in enumerate(ps):
            no = p.karar_no or 0
            if i not in iyi and (iyi[0] < i < iyi[-1] or i < iyi[0] and not 0 < no < iyi[0] + ortak
                                 or i > iyi[-1] and not iyi[-1] + ortak < no < iyi[-1] + ortak + 20):
                yeni = i + ortak
                if not any(x.karar_no == yeni for x in ps):
                    p.karar_no, p.kaynak_id = yeni, f"{p.kaynak_id.rsplit('#', 1)[0]}#{yeni}"


def _hane_duzelt(ps: list[Karar]) -> None:
    """Bir hanesi yanlış ya da eksik okunduğu için on ve üstü sıçrayan numara ("31, 32, 83", "9, 92, 93")."""
    def benzer(a, b):
        return abs(a - b) > 9 and (str(a) in str(b) or len(str(a)) == len(str(b)) and sum(x != y for x, y in zip(str(a), str(b))) == 1)
    def yakin(no):
        return sum(abs(x.karar_no - no) <= len(ps) + 3 for x in ps if x.karar_no)
    for sira, adim in ((ps[::-1], -1), (ps, 1)):
        for a, b in zip(sira, sira[1:]):
            if a.karar_no and b.karar_no and benzer(b.karar_no, a.karar_no + adim) \
                    and all(x.karar_no != a.karar_no + adim for x in ps) and yakin(a.karar_no + adim) > yakin(b.karar_no) + 1:
                b.karar_no = a.karar_no + adim
    if len(ps) > 4 and ps[-1].karar_no and ps[-2].karar_no and ps[-1].karar_no > ps[-2].karar_no + 20 and yakin(ps[-1].karar_no) == 1:
        ps[-1].karar_no = None   # belgenin son satırı, "136, 199": doğrusu bilinmiyor


def _komsu_duzelt(ps: list[Karar]) -> list[Karar]:
    """Numarasız kararları olan belgeler için: iki komşusuna uymayan numara ("16, 96, 18", "21, 89, 90") düzeltilir."""
    def yaz(p, no):
        if not any(x is not p and x.karar_no == no for x in ps):
            p.karar_no, p.kaynak_id = no, f"{p.kaynak_id.rsplit('#', 1)[0]}#{no}"
    nolu = [p for p in ps if p.karar_no is not None]
    for a, p, b in zip(nolu, nolu[1:], nolu[2:]):
        if b.karar_no - a.karar_no == 2 and p.karar_no != a.karar_no + 1:
            yaz(p, a.karar_no + 1)
    if len(nolu) > 2:
        ilk, son = nolu[0], nolu[-1]
        if ilk.karar_no < nolu[1].karar_no - 1 and nolu[2].karar_no == nolu[1].karar_no + 1 and ilk.karar_no < 10:
            yaz(ilk, nolu[1].karar_no - 1)
        if son.karar_no < nolu[-2].karar_no == nolu[-3].karar_no + 1:
            yaz(son, nolu[-2].karar_no + 1)
    return ps


def _bosluk_doldur(ps: list[Karar]) -> None:
    """Numarası okunamayan kararlar komşularından numaralanır: "31, ?, ?, 34" ve belgenin başındaki "?, 24, 25"."""
    nolar = [p.karar_no for p in ps]
    for i, n in enumerate(nolar):   # "51, 57, ?, 54, 55, 56, 57": yinelenen ve iki komşusuna da uymayan numara okunmamış sayılır
        if n and nolar.count(n) > 1 and (i and nolar[i - 1]) != n - 1 and (i + 1 < len(nolar) and nolar[i + 1]) != n + 1 \
                and any(nolar[max(0, j - 1)] == n - 1 or nolar[j + 1:j + 2] == [n + 1] for j, x in enumerate(nolar) if x == n and j != i):
            ps[i].karar_no = None
    for i, p in enumerate(ps):   # "80, 31, ?, 83" ve sondan başa sıralı belgede "153, ?, 151"
        for j in range(i + 2, min(i + 6, len(ps))):
            a, b = p.karar_no, ps[j].karar_no
            if a and b and abs(b - a) == j - i:
                ara = ps[i + 1:j]
                if any(x.karar_no is None for x in ara) and not any(x.karar_no and min(a, b) < x.karar_no < max(a, b) for x in ara):
                    for k, x in enumerate(ara, 1):
                        x.karar_no = a + (k if b > a else -k)
                        x.kaynak_id = f"{x.kaynak_id.rsplit('#', 1)[0]}#{x.karar_no}"
                break
    var = {p.karar_no for p in ps}
    i = 0
    while i < len(ps):
        j = i
        while j < len(ps) and ps[j].karar_no is None:
            j += 1
        if j > i and j < len(ps):
            ilk = ps[j].karar_no - (j - i)
            saglam = i == 0 and j + 1 < len(ps) and ps[j + 1].karar_no == ps[j].karar_no + 1
            if ilk > 0 and (saglam or i > 0 and ps[i - 1].karar_no == ilk - 1) and not var & set(range(ilk, ilk + j - i)):
                for n, p in enumerate(ps[i:j], ilk):
                    p.karar_no, p.kaynak_id = n, f"{p.kaynak_id.rsplit('#', 1)[0]}#{n}"
        i = j + 1


def _komsu_tarih(ps: list[Karar]) -> None:
    """İki komşusu aynı günde olan kararın başka okunan tarihi ("01.02", "06.03") komşularınınkidir."""
    for i, p in enumerate(ps):
        once, sonra = (ps[i - 1].tarih if i else None), (ps[i + 1].tarih if i + 1 < len(ps) else None)
        if once and p.tarih != once and (once == sonra or sonra is None and i > 1 and ps[i - 2].tarih == once > (p.tarih or "")):
            p.tarih = once


def tek_karar(ad: "IzmirAdaptor", karar: Karar, metin: str) -> list[Karar]:
    """Bölünemeyen belge tek karardır; karar alınmayan toplantının (çoğunluk yok) tutanağı atlanır."""
    m = imzasiz(adsiz(metin))
    if not re.search(SONUC, m) or re.search(r"(?i)çoğunluğun?\s+(?:sağlan(?:a)?ma|olma)", m):
        return []
    p = ad._parca(karar, m, None, 1)
    p.konu = p.baslik = ilk_cumle(m)
    return [p]


def ayin_gunu(t: str | None, ay: str | None, metin: str) -> str | None:
    """Ankara'dakinden sıkı: yalnız ayı bilinen belgede gün, metindeki rastgele bir tarihten ("01.01.2023'ten geçerli",
    "II. Birleşimin 06.11.2026'da toplanması") değil "Karar/Toplantı Tarihi" etiketinden ya da "... günü saat"ten alınır."""
    r = _ayin_gunu(t, ay, metin)
    if r == t or len(ay or "") == 10 or t and t[5:7] == (ay or "")[5:7]:
        return r
    for m in re.finditer(TARIH, metin):
        g = _tarih(m.group(0))
        if g and g.startswith(ay) and (
                re.search(r"(?i)(?:karar|toplantı|birleşim)\s*tarih[^\n]{0,12}$", metin[max(0, m.start() - 40):m.start()])
                or re.match(r"\s*(?:tarihi(?:nde)?\s*)?(?:Pazartesi|Salı|Çarşamba|Perşembe|Cuma)\s+günü\s+saat", metin[m.end():])
                and not re.search(r"(?i)birleşim\w*\s*$", metin[:m.start()])):
            return g
    return t if t and t.startswith((ay or "")[:4]) else None


def _baslik_duzelt(metin: str) -> str:
    """Taramada bozulan karar başlığı ("MECLIS KARARI", "MECUİZ KARARI", "MİGLİS KARARI") tanınsın."""
    def duz(m):
        s = m.group(2)
        fark = sum(a != b for a, b in zip(s, "MECLİS")) + abs(len(s) - 6)
        return m.group(1) + "MECLİS" + m.group(3) if s[0] == "M" and fark <= 3 and s != "MECLİS" else m.group()
    metin = re.sub(r"(?m)^([^\n]{0,4}?)\b(M[A-ZÇĞİÖŞÜ]{4,6})(\s+KARARI?\b[^\n]{0,10})$", duz, metin)
    return re.sub(r"(?m)^[^\n]{1,8}?\s(MECLİS\s+KARAR(?:I|\s+KAĞIDI))\W{0,6}$", r"\1", metin)   # "wi i MECLİS KARAR KAĞIDI"


class IzmirAdaptor(BelgeAdaptor):
    """`belgeler()`in üçüncü öğesi `donem` biçimindedir; gün biliniyorsa kararların tarihi odur."""

    TABAN = ""
    YASA_ALINTISI = False   # metin yasa maddesi alıntısıyla başlıyorsa kısa konu olduğu gibi kalır
    KISA_KONU = 25   # bundan kısa konuya kararın ilk cümlesi eklenir
    belge_metni = staticmethod(izmir_metni)

    def kararlari_listele(self) -> Iterator[Karar]:
        """Adreslerdeki boşluk ve Türkçe harfler kodlanır: kaynak bağlantısı sitede tıklanabilsin."""
        for k in super().kararlari_listele():
            adres = _quote_url(k.kaynak_id)
            ad = k.baslik
            if re.search("[ÃÄÅ][\x80-\xbf]", ad):   # Bayraklı: UTF-8 harfler Latin-1 sanılıp yeniden kodlanmış
                ad = ad.encode("latin-1", "ignore").decode("utf-8", "ignore")
            yield replace(k, kaynak_id=adres, kaynak_url=adres, baslik=ad, belgeler=[Belge(url=adres, dosya_adi=ad)],
                          ham={**k.ham, "belge": ad})

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        """Belgeyi kararlara ayırır; alt sınıf yazar."""
        raise NotImplementedError

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        """Belgenin yılını tutmayan tarih yanlış okunmuştur ("2036"). Günü bilinmeyen kararın tarihi metnin içindeki
        başka tarihlerden doldurulmaz; belgenin ayı `ham.ay`da durur."""
        ps, ay = self.ayir(karar, _baslik_duzelt(garip_harf(metin))), karar.ham.get("ay") or ""
        for p in ps:
            p.metin, p.konu, p.baslik = imza_at(cizgisiz(p.metin)), cizgisiz(p.konu), cizgisiz(p.baslik)
            if p.tarih and ay and abs(int(p.tarih[:4]) - int(ay[:4])) > (1 if len(ay) == 4 else 0):
                p.tarih = None
            p.tarih = p.tarih or (ay if len(ay) == 10 else None)
        for i, p in enumerate(ps):   # tarihi okunamayan karar, önündeki ve ardındaki aynı gündeyse o gündedir
            if not p.tarih:
                once = next((x.tarih for x in ps[:i][::-1] if x.tarih), None)
                if once and once == next((x.tarih for x in ps[i + 1:] if x.tarih), None):
                    p.tarih = once
        for p in ps:
            if not p.tarih:
                p.ham["tarih_bilinmiyor"] = True
            if re.match(r"(?:\d{1,2}[./])?(?:19|20)\d\d\s", p.konu) and (
                    m := re.search(r"((?:\d{1,2}[./]){1,2})" + re.escape(p.konu[:40]), bosluk(p.metin))):
                p.konu = m.group(1) + p.konu   # "07.06.2024 tarihli" yazısının günü madde numarası sanılmış
            if re.search("[ĢĠ]", p.konu):   # Çiğli: bağlantı yazısı da eski yazı tipiyle
                p.konu = p.konu.translate(_ESKI_YAZI)
            if kucuk(p.konu) == "olağan":   # Selçuk: konu yerine toplantı türü yazılmış
                p.konu = ""
            p.konu = p.baslik = basi_tamamla(re.sub(r"\s+(?:[|\\/©®]|[a-zıi])$", "", p.konu), p.metin)
            if len(p.konu) < self.KISA_KONU:   # "TAHSİS", "Araç alımı": neyin tahsisi olduğu metinden eklenir
                govde = re.sub(r"^\W*" + re.escape(p.konu) + r"\W*", "", usulsuz(bosluk(p.metin)))
                oz = ilk_cumle(govde, 200)
                mevzuat = self.YASA_ALINTISI and re.match(r"\W*\d{4} [Ss]ayılı [^,;]{3,40}Kanun|\W*Mahalli İdareler Bütçe|\W*22 Şubat 2007", oz)
                if len(oz) > 25 and not (mevzuat and len(p.konu) > 8):   # yasa alıntısı konuyu açıklamaz
                    p.konu = p.baslik = f"{p.konu.strip(' .:-')}: {oz}" if len(p.konu) > 3 else oz
        return ps

    def _liste(self, sayfa: str, desen: str, taban: str = "") -> list[tuple[str, str]]:
        return baglantilar(self.getir_metin(sayfa), taban or sayfa, desen)

    def _parca(self, karar: Karar, metin: str, no: int | None, sira: int, tarih: str | None = None,
               konu: str = "", ek: str = "") -> Karar:
        ay = karar.ham.get("ay") or ""
        return replace(karar, kaynak_id=f"{karar.kaynak_id}#{no if no is not None else f'sıra {sira}'}{ek}", karar_no=no,
                       tarih=tarih or (ay if len(ay) == 10 else None), metin=metin.strip(), konu=konu, baslik=konu,
                       ham={**karar.ham, "toplu_kaynak": karar.kaynak_id})

    def _bol(self, karar: Karar, metin: str, desen: str, konu=None, sil: bool = True) -> list[Karar]:
        """Metni `desen`in eşleşmelerinden böler (`no`, isteğe bağlı `tarih`). `sil`: eşleşen başlık metne girmez.
        Aynı numara art arda gelirse (sayfa başlığı) parçalar birleşir."""
        sonuc: list[Karar] = []
        es = list(re.finditer(desen, metin, re.M))
        for i, m in enumerate(es):
            n = re.sub(r"\D", "", m.group("no").translate(_RAKAM))
            no = int(n) if n else None
            govde = metin[m.end() if sil else m.start():es[i + 1].start() if i + 1 < len(es) else len(metin)].strip()
            if sonuc and no is not None and sonuc[-1].karar_no == no:
                sonuc[-1].metin += "\n" + govde
                continue
            t = _tarih(m.groupdict().get("tarih"))
            ek = "-2" if any(x.karar_no == no for x in sonuc) and no is not None else ""
            sonuc.append(self._parca(karar, govde, no, i + 1, t, ek=ek))
        _ortak_sira(sonuc)
        for p in sonuc:
            p.konu = p.baslik = bosluk(konu(p.metin) if konu else ilk_cumle(p.metin))[:400]
        return sonuc

    def _kayitlar(self, karar: Karar, metin: str, ayir: str, no: str, tarih: str, govde: str, konu: str | None = None) -> list[Karar]:
        """Her kararı aynı başlık kutusuyla başlayan belgeler. Numarası ve gövde işareti okunamayan parça önceki
        kararın devam sayfasıdır; numarası okunamayan ama gövdesi belli olan parça sıradan numara alır."""
        sonuc: list[Karar] = []
        for i, md in enumerate(re.split(ayir, metin)[1:], 1):
            n, t, g = re.search(no, md[:1500]), re.search(tarih, md[:1500]), re.search(govde, md)
            m = imzasiz(md[g.end():] if g else adsiz(md) if n else md)
            if len(bosluk(m)) < 15:
                continue
            if sonuc and not g and (not n or int(n.group(1)) == sonuc[-1].karar_no):
                sonuc[-1].metin += "\n" + m
                continue
            k = re.search(konu, md[:g.start() if g else 1500]) if konu else None
            sonuc.append(self._parca(karar, m, int(n.group(1)) if n else 0, i,
                                     ayin_gunu(tarih_cevir(t.group(1)) if t else None, karar.ham["ay"], md),
                                     konu=bosluk(k.group(1)).strip(" :.;") if k else ""))
        return self._sira_duzelt(sonuc)

    def _satirlar(self, karar: Karar, metin: str, no: int, tarih: int) -> list[Karar]:
        """`tablo_ocr` satırları: numara ve tarih hücresi dolu satır yeni karar, boş satır öncekinin devamı.
        Çizgisi görülemeyen sayfa düz okunmuştur; onu `_duz_satirlar` böler."""
        gunu = r"\d\d[.,]\s?\d\d[., ]?\s?20\d\d"
        sonuc: list[Karar] = []
        duz: list[str] = []

        def ekle(govde, n, t):
            sonuc.append(self._parca(karar, govde, n, len(sonuc) + 1,
                                     ayin_gunu(_tarih(re.sub(r"[ ,]+", ".", t)) if t else None, karar.ham["ay"], metin)))

        def duzu_bitir():
            for govde, n, t in self._duz_satirlar("\n".join(duz), gunu, no > tarih):
                if n and sonuc and sonuc[-1].karar_no == n:
                    sonuc[-1].metin += "\n" + govde
                else:
                    ekle(govde, n, t)
            duz.clear()

        for satir in metin.splitlines():
            satir = re.sub(r"^\W*(" + gunu + r") (\d{1,3})\t", r"\1\t\2\t", satir)   # tarih ile numara tek hücrede okunmuş
            h = [x.strip() for x in satir.split("\t")]
            if len(h) > 3 and len(h[0]) < 3 and re.search(gunu, h[tarih + 1]):   # sol kenar boşluğu hücre sanılmış
                h = h[1:]
            if len(h) < 3:
                if len(h) == 1 and (len(satir) > 200 or re.search(r"BELEDİYESİNİN\b.*TARİHİNDE", satir)):   # hücreleri ayrılamamış satır, yeni sayfa
                    duzu_bitir()
                    duz.append(satir)
                    if len(satir) > 200:
                        duzu_bitir()
                elif len(h) == 1:
                    duz.append(satir)
                continue
            duzu_bitir()
            n = re.fullmatch(r"\W*(\d{1,3})\W*", h[no].replace("I", "1").replace("l", "1"))
            t = re.search(gunu, h[tarih])
            if n or t:
                govde = "\n".join(x for x in h[2:] if x)
                if n and sonuc and sonuc[-1].karar_no == int(n.group(1)):   # sayfa sonunda bölünen satır
                    sonuc[-1].metin += "\n" + govde
                    continue
                ekle(govde, int(n.group(1)) if n else 0, t.group(0) if t else None)
            elif sonuc and not h[0] and any(h[2:]):
                sonuc[-1].metin += "\n" + "\n".join(x for x in h[2:] if x)
        duzu_bitir()
        return self._sira_duzelt(sonuc)

    @staticmethod
    def _duz_satirlar(metin: str, gunu: str, once_tarih: bool) -> Iterator[tuple[str, int, str | None]]:
        """Numara ve tarih, satırın dikey ortasındaki metin satırına karışır ("62 03.07.2026 oylama sonucunda ...").
        Kararlar sonlarındaki "karar verildi"den bölünür."""
        metin = re.sub(r"(?is)\A.*(?:Oturumu|KARAR\s+ÖZETLERİ(?:DİR)?)\b[^\n\w]*(?:\n|\Z)", "", metin)
        metin = re.sub(r"(?m)^\W*(?:Sayfa\s*)?\d{1,2}\s*/\s*\d{1,2}\W*$", "", metin)
        no = r"(\d{1,3})\b"
        isaret = re.compile(r"(?m)(?:^\W*(?:\w\W)?|(?<=\s))" + (rf"(?P<t>{gunu})(?:\W+(?P<n>{no}))?" if once_tarih else rf"(?:(?P<n>{no})\W+)?(?P<t>{gunu})\W*(?=[^\n]*$)"))
        ilk = list(re.finditer(r"(?m)^[^\w\n]*(?:\w\W)?(?:\d{1,3}\W+)?" + gunu, metin))
        parcalar = re.findall(r"(?is).+?(?:karar\s+veril\w+|\Z)[ .]*", metin) if len(ilk) > 1 else [metin]
        for parca in parcalar:
            m = isaret.search(parca)
            satir = "\n" not in metin.strip()
            if len(bosluk(parca)) < 60 or not re.search(SONUC, parca) or not (m or satir):
                continue
            govde = imzasiz((parca[:m.start()] + " " + parca[m.end():]) if m else parca)
            yield re.sub(r"(?m)^\s*(?:\|+|J(?=[a-zçğıöşü]))", "", govde).strip(), int(m.group("n") or 0) if m else 0, m.group("t") if m else None

    @staticmethod
    def _sira_duzelt(ps: list[Karar]) -> list[Karar]:
        """Belgede numaralar birer artar; tek hanesi yanlış okunan ya da okunamayan numara komşusundan bulunur."""
        nolar = [p.karar_no for p in ps if p.karar_no]
        if sum(a - b == 1 for a, b in zip(nolar, nolar[1:])) > sum(b - a == 1 for a, b in zip(nolar, nolar[1:])):
            return IzmirAdaptor._sira_duzelt(ps[::-1])[::-1]   # sondan başa sıralanmış belge (Selçuk)
        _ortak_sira(ps)
        _hane_duzelt(ps)
        nolar = [p.karar_no for p in ps if p.karar_no]
        nolar_ayri = {n for n in nolar if nolar.count(n) > 1}
        for i, p in enumerate(ps):
            once = ps[i - 1].karar_no + 1 if i and ps[i - 1].karar_no else None
            sonra = ps[i + 1].karar_no - 1 if i + 1 < len(ps) and ps[i + 1].karar_no else None
            dogru = once if once and (once == sonra or i + 1 == len(ps)) else sonra if i == 0 else None
            if p.karar_no and p.karar_no not in nolar_ayri and min(nolar) < p.karar_no < max(nolar) and once != sonra:
                dogru = None   # sayfaların yeri değişmiş ("96, 98, 97"): numara boşluğa oturuyor
            if dogru and dogru != p.karar_no and (not p.karar_no or once == sonra or i in (0, len(ps) - 1)
                                                  and len(ps) > 2 and sum(a != b for a, b in zip(f"{dogru:3}", f"{p.karar_no:3}")) == 1):
                p.karar_no = dogru
            p.karar_no = p.karar_no or None
            p.kaynak_id = f"{p.kaynak_id.rsplit('#', 1)[0]}#{p.karar_no or f'sıra {i + 1}'}"
            p.konu = p.baslik = p.konu or ilk_cumle(p.metin)
        _bosluk_doldur(ps)
        _komsu_tarih(ps)
        return ps

    def _sayfali(self, sablon: str, desen: str) -> Iterator[tuple[str, str]]:
        """Yeni bağlantı gelmeyene kadar sayfa sayfa okur."""
        gorulen: set[str] = set()
        for n in range(1, 200):
            yeni = [x for x in self._liste(sablon.format(n), desen) if x[0] not in gorulen]
            if not yeni:
                return
            gorulen |= {a for a, _ in yeni}
            yield from yeni


class AliagaAdaptor(IzmirAdaptor):
    def belgeler(self):
        for u, ad in self._liste("https://www.aliaga.bel.tr/meclis-kararlari/meclis-kararlari", r"/upload/dosyalar/meclis-karari[^/]*\.pdf$"):
            yield u, ad, ""

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        m = re.search(r"MECLİS KARARI\s*\n\s*(" + TARIH + r")\s*\n\s*(.+)", metin)
        karar.karar_no = int(re.search(r"meclis-karari-(\d+)", karar.kaynak_id).group(1))
        # Kararın kendisi "KARAR" ile "KARAR ÖZETİ" arasında; öncesi üye listesi, sonrası aynı kararın yinelenmesi
        g = re.search(r"(?ms)^\s*KARAR\s*$(.{40,}?)^\s*KARAR ÖZETİ\s*$", metin)
        karar.tarih, karar.konu, karar.metin = _tarih(m.group(1)), bosluk(m.group(2)), g.group(1).strip() if g else metin
        return [karar]


class BayindirAdaptor(IzmirAdaptor):
    def belgeler(self):
        for u, _ in self._liste("https://www.bayindir.bel.tr/guncel/meclis-kararlari", r"/guncel/meclis-kararlari/."):
            for a, ad in self._liste(u, r"(?i)/storage/.*\.(?:pdf|docx?|jpe?g|png)$"):
                yield a, ad, donem(ad, u)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        sonuc: list[Karar] = []
        for i, md in enumerate(re.split(r"(?mi)^\W*(?=Karar\s*No\s*[:;.]|No\s*:\s*20\d\d/\d)", metin)[1:], 1):
            if len(md) < 100:
                continue
            no = re.match(r"(?i)(?:Karar\s*)?No\s*[:;.]*\s*(?:20\d\d\s*/\s*)?(\d{1,3})", md)
            t = re.search(r"(?i)Karar\s*Tarihi\s*[:;.]*\s*(" + TARIH + ")", md)
            konu = re.search(r"(?mis)^\W*(?:ÖZETİ|KONUSU?|ÖZÜ)\W*\n?(.+?)\n\W*MECLİSİ?\s+TEŞKİL", md)
            govde = re.split(r"(?m)^\W*KARAR\W*$", md, maxsplit=1)
            n = int(no.group(1)) if no else None
            ek = "-2" if any(x.karar_no == n for x in sonuc) else ""
            m = re.sub(r"\n\W*(?:T\.?\s*C\.?\s*)?\n?\W*BAYINDIR BELEDİYE BAŞKANLIĞI\s*\n\W*MECLİS KARARI\s*$", "", govde[-1].rstrip())
            sonuc.append(self._parca(karar, imzasiz(m), n, i, ayin_gunu(_tarih(t.group(1)) if t else None, karar.ham["ay"], md),
                                     konu=bosluk(konu.group(1)) if konu else ilk_cumle(m), ek=ek))
        return sonuc


class BayrakliAdaptor(IzmirAdaptor):
    """Gün başına sayfa; belgeleri (Excel, PDF, Word) sayfanın gömülü JSON'unda `path` alanındadır."""

    def belgeler(self):
        s = self.getir_metin("https://www.bayrakli.bel.tr/sitemap.xml")
        for u in dict.fromkeys(re.findall(r"https?://[^<\s]*karar-ozeti-detay/[^<\s]*", s)):
            s = self.getir_metin(u)
            yollar = re.findall(r'\\"path\\":\\"(/uploads/[^"\\]+)', s) \
                + [html.unescape(y) for y in re.findall(r'href="https://bayrakli\.bel\.tr(/uploads/[^"]+)"', s)]
            belge = [y for y in dict.fromkeys(yollar) if re.search(DOSYA, y) and gun(y)]
            for y in [y for y in belge if not re.search(r"(?i)gündem", y)] or belge:
                yield "https://bayrakli.bel.tr" + y, y.rsplit("/", 1)[-1], donem(u)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        if re.search(r"(?m)^\s*BAŞKAN\s*[-–]", metin):
            return self._tutanak(karar, metin)
        sonuc = []
        if "\t" in metin:   # hücre içindeki satır sonu ("_x000D_\n") satırı bölüyor
            for satir in re.split(r"\n(?=\d{1,3}\t" + TARIH + r"\t)", metin.replace("_x000D_", "")):
                satir = re.sub(r"(?s)(\t\d{0,3}\t" + TARIH + r"[\t ]*)\n.*\Z", r"\1", satir)   # tablonun altındaki imzalar
                h = [x.strip() for x in satir.split("\t")]
                if len(h) > 4 and re.fullmatch(r"\d{1,3}", h[0]) and re.fullmatch(TARIH, h[1]):
                    while len(h) > 4 and re.fullmatch(r"[\d.\s]*", h[-1]):   # madde no, evrak tarihi
                        h.pop()
                    sonuc.append(self._parca(karar, "\n".join(h[2:]), int(h[0]), 0, _tarih(h[1]), konu=self._konu("\n".join(h[2:]))))
            return sonuc
        # Son sütunlardaki "madde no, evrak tarihi" ("2 26.12.2024") karar başlığına benziyor: yalnız toplantı günü başlıktır
        metin = re.sub(r"(?m)^\s*Sayfa \d+\s*/\s*\d+\s*$", "", metin)
        gunu = ".".join(reversed(karar.ham["ay"].split("-")))
        ps = self._bol(karar, metin, r"^\s*(?P<no>\d{1,3})\s*\n?\s*(?P<tarih>" + (re.escape(gunu) if len(gunu) == 10 else TARIH) + r")\s",
                       konu=self._konu)
        for p in ps:
            p.metin = re.split(r"\n\s*\d{1,3}\s*\n?\s*\d\d\.\d\d\.20\d\d\s*(?=\n|\Z)", p.metin)[0].strip()
        return ps

    @staticmethod
    def _konu(metin: str) -> str:
        """Büyük harfli konu satırları; "YÖNETMELİK" gibi kısaysa teklifin özüyle birlikte."""
        bas, _, oz = metin.partition("\n") if "\n" in metin else (metin, "", "")
        while oz and not re.search("[a-zçğıöşü]{3}", oz.split("\n")[0]) and len(bas) < 150:
            satir, _, oz = oz.partition("\n")
            bas += " " + satir
        return bas if len(bas) > 30 or not oz else f"{bas}: {ilk_cumle(oz, 200)}"

    def _tutanak(self, karar: Karar, metin: str) -> list[Karar]:
        """Nisan 2026'dan beri özet yerine konuşma tutanağı yayımlanıyor: maddenin kendisi, komisyon raporu ve
        oylama sonucu alınır, konuşmalar alınmaz. Yalnız komisyona gönderilen maddeler karar sayılmaz.
        Art arda okunan maddeler tek oylamayla geçebilir ("2, 3, 4, 5 komisyonlardan geldiği haliyle"); aynı
        oturumda aradan sonra okunan komisyon raporunun madde numarası olmayabilir."""
        konusan = r"(?:BAŞKAN|[^\W\d_][\w. ]{2,40}\s[A-ZÇĞİÖŞÜ]{2,})\s*[-–]\s"
        maddeler: list[dict] = []
        bekleyen: list[dict] = []
        madde: dict | None = None
        for satir in (x.strip() for x in metin.splitlines() if x.strip()):
            rapor = re.match(r"\D*KOMİSYON\w*\s+(?:ORTAK\s+)?RAPORU$", satir)
            if re.match(r"[IVX]+\.\s.*(?:GÖRÜŞÜL|AÇILMA|KAPANIŞ|MAZERET|DİLEK|OKUNMA)", satir):   # yeni bölüm; öncekinin oylanmayan maddesi kalmaz
                madde, bekleyen = None, []
            elif re.match(r"\d{1,2}\s*-\s*\(", satir) or rapor and (madde is None or madde["konusma"]):
                madde = {"satirlar": [satir], "konusma": False, "sonuc": ""}
                maddeler.append(madde)
                bekleyen.append(madde)
            elif madde and not rapor and re.match(konusan, satir):
                madde["konusma"] = True
            elif madde and not madde["konusma"]:
                madde["satirlar"].append(satir)
            if madde and madde["konusma"]:
                for soru, sonuc in re.findall(r"([^?!]*[Oo]y(?:lar)?ınıza\s+sun[^?!]*)\?[^?]*\?\s*([^.?!]*(?:edilmiştir|verilmiştir|reddedil\w+)\.)", satir):
                    if not re.search(r"(?i)mazeret|oylanmasını", soru):
                        for m in bekleyen:
                            m["sonuc"] = "" if re.search(r"(?i)havale", soru) else bosluk(sonuc)
                        bekleyen = []
        sonuclar = []
        for i, m in enumerate(maddeler, 1):
            if m["sonuc"]:
                satirlar = m["satirlar"]
                konu = re.sub(r"^\d{1,2}\s*-\s*\([^)]*\)\s*[-–]?\s*", "", satirlar[0])
                if konu == satirlar[0]:   # numarasız rapor: konu, "... toplantılarında incelendi" satırından sonra
                    konu = next((x for x in satirlar[1:] if not re.search(r"incelendi\W*$", x)), konu)
                sonuclar.append(self._parca(karar, "\n".join([konu, *[x for x in satirlar[1:] if x != konu], m["sonuc"]]), None, i, konu=ilk_cumle(konu)))
        return sonuclar


class BucaAdaptor(IzmirAdaptor):
    def belgeler(self):
        for yil in range(date.today().year, 2018, -1):
            for a, ad in self._liste(f"https://www.buca.bel.tr/tr/meclis-kararlari/{yil}", r"/council-decisions/"):
                yield a, ad, donem(ad, a, str(yil))

    belge_metni = staticmethod(tablo_metni)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        if "\t" in metin:
            return self._satirlar(karar, metin, 1, 0)
        # Sayfa başı ve sütun başlıkları kararların arasına giriyor
        metin = re.sub(r"(?m)^\s*\d+\s*/\s*\d+\s*$|^BUCA BELEDİYESİNİN .*\n(?:.*\n){1,5}?.*Oturumu\s*$"
                       r"|^KARAR\s*\n\s*TARİHİ\s*\n(?:.*\n){1,5}?\s*(?:ALINAN\s*)?KARAR\s*$", "", metin)
        ps = self._bol(karar, metin, r"^\W*(?P<tarih>" + TARIH + r")\s+(?P<no>\d{1,3})(?=\s)")
        for p in ps:
            p.tarih = ayin_gunu(p.tarih, karar.ham["ay"], metin)
        return ps


def altbilgisiz(metin: str) -> str:
    """Kararın kendisi web sayfasıysa sondaki iletişim kutusunu ve site menüsünü keser."""
    return re.split(r"\n\s*(?:Cumhuriyet Mahallesi 313 Sk No\.22 DİKİLİ|(?:Çeşme SECAP raporunu[^\n]*\s*)?İletişim Bilgileri\s*T:)",
                    metin, maxsplit=1)[0]


class CesmeAdaptor(IzmirAdaptor):
    def belgeler(self):
        u = "https://www.cesme.bel.tr/meclis-gundem-ve-kararlari"
        for a, ad in self._liste(u, r"(?i)kararlari(?:-ilani)?$"):
            if a != u and "encumen" not in a:
                yield a, ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        return self._bol(karar, altbilgisiz(metin), r"(?:(?P<tarih>\d\d[/.]\d\d[/.]20\d\d)\s*)?20\d\d\s*/\s*\d{1,2}\s*-\s*(?P<no>\d{1,3})\s*$")


class CigliAdaptor(IzmirAdaptor):
    YASA_ALINTISI = True

    def belgeler(self):
        from ..http import get
        for yil in range(date.today().year, 2013, -1):
            u = f"https://www.cigli.bel.tr/karar/{yil}-Yili-Meclis-Kararlari.html"
            s = get(u).decode("cp1254", "replace")
            for satir in re.findall(r"(?s)<tr.*?</tr>", s):
                ay = re.search(r"<td>\s*(\d\d)\s*</td>", satir)
                for a, ad in baglantilar(satir, u, r"/mecliskarar/")[:1]:
                    yield a, ad, f"{yil}-{ay.group(1)}" if ay else str(yil)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        t = re.search(r"Karar\s*Tarihi\W*(" + TARIH + ")", metin[:3000])
        n = re.search(r"(?i)\d{6,}\s*-\s*[\d.]+\s*/\s*(\d{1,3})\b|Karar\s*Sayısı\s*:\s*\d{6,}[\d.\s-]*/\s*(\d{1,3})\b", metin[:3000])
        karar.karar_no = int(n.group(1) or n.group(2)) if n else None
        karar.tarih = ayin_gunu(_tarih(t.group(1)) if t else None, karar.ham["ay"], metin)
        karar.konu = karar.baslik = re.sub(r"^\d{1,3}\s*[-.]\s*", "", karar.baslik).strip(" .")
        metin = re.sub(r"(?m)^\s*\d{0,2}\s*Doküman No:(?:[^\n]*\n){0,3}?[^\n]*?Sayfa No:\s*\d+(?:/\d+)?\s*$", "", metin)
        k = re.search(r"(?m)^\s*(?:KONU|Konu)\s*:[^\n]*\n(?:[ \t]*[(“][^\n]*[)”][ \t]*\n)?", metin[:4000])   # önceki satırlar yoklama listesi
        karar.metin = imzasiz(metin[k.end():] if k else metin)
        return [karar]


def dikili_konu(metin: str) -> str:
    """"Gündem gereği İmar Komisyonu'nun ... sayılı "<konu>" hakkındaki kararının görüşülmesine geçildi." """
    m = re.search(r"(?s)[“\"](.{8,400}?)[”\"]\s+(?:hakkında(?:ki)?|konulu)\s+(?!Meclis)", metin[:900]) \
        or re.search(r"(?s)(?<![\w.])(?:[“\"]|[‘']{1,2})([^“”\"]{8,400})[”\"]", metin[:900])
    k = bosluk(m.group(1)) if m else re.sub(r"(görüşülmesi)ne\s+geçildi.*", r"\1", ilk_cumle(metin))
    return ("İ" if k[:1] == "i" else k[:1].upper()) + k[1:]


class DikiliAdaptor(IzmirAdaptor):
    """Liste, sayfa aşağı kaydırıldıkça POST ile on ikişer uzar."""
    TABAN = "https://www.izmir-dikili.bel.tr/"

    def _sayfalar(self) -> Iterator[str]:
        from ..http import post
        yield self.getir_metin(self.TABAN + "meclis-kararlari")
        for bas in range(12, 2400, 12):
            s = post(self.TABAN + "At45.php?fr=mecliskarar", f"offset={bas}&dil=1".encode()).decode("utf-8", "replace")
            if not s.strip():
                return
            yield s

    def belgeler(self):
        for s in self._sayfalar():
            for u, baslik in re.findall(r'<a href="(/[^"]*)"\s+title="([^"]*)"', s):
                ad = html.unescape(baslik)
                sayfa = self.TABAN + u.strip("/")
                belge = [a for a, _ in self._liste(sayfa, r"/uploads?/.+\.(?:pdf|docx?|jpe?g|png)$") if "logo" not in a]
                for a in dict.fromkeys(belge or [sayfa]):   # Şubat 2025'e kadar özet sayfanın kendisinde
                    yield a, ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        metin = re.sub(r"⊃([23]);", lambda m: "²³"[int(m.group(1)) - 2], metin)   # sitenin bozduğu "&sup2;"
        metin = altbilgisiz(metin)
        ps = self._bol(karar, metin, konu=dikili_konu, desen=r"^\W*(?:(?i:G[ÜU]NDEM\s*NO)[\s:.]*[\dIVXL]*\s*\n\W*)?(?i:KARAR\s*NO)[\s:.]*[ıil|]?\s*(?:20\d\d\s*/\s*)?(?P<no>\d{1,3})\b")
        # Belge birkaç birleşimi içerebilir: kararın günü kendinden önceki "Toplantı Tarihi: ..." kutusunda, kutu yoksa
        # "... tarihli ... Meclis Toplantısı" başlığında
        gunler = next(filter(None, ([(m.start(), _tarih(m.group(1))) for m in re.finditer(d, metin)] for d in (
            r"(?i:Toplantı\s*Tarihi)\W*(" + TARIH + ")",
            r"(" + TARIH + r")\s*(?i:tarihli)[^.\n]{0,40}(?i:ayı)[^.]{0,60}(?i:toplantısı)"))), [])
        for p in ps:
            yer = metin.find(p.metin[:60])
            p.tarih = ayin_gunu(next((g for y, g in reversed(gunler) if y < yer), None), karar.ham["ay"], metin)
        return ps


class FocaAdaptor(IzmirAdaptor):
    """Eylül 2025'ten beri PDF, öncesinde özet sayfanın kendisinde."""

    def belgeler(self):
        u = "https://www.foca.bel.tr/kurumsal/meclis-encumen/meclis-kararlari"
        for a, _ in self._sayfali(u + "?page={}", r"/meclis-kararlari/."):
            ad = urllib.parse.unquote(a.rsplit("/", 1)[-1]).replace("-", " ")
            belge = re.findall(r'<a href="([^"]+)"[^>]*class="document-link"', self.getir_metin(a))
            for d in dict.fromkeys(belge or [a]):
                yield html.unescape(d), ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        ps = self._bol(karar, metin, r"^\W*(?i:Karar)\s*(?i:No|Sayısı)\s*[:.;]*\s*(?:20\d\d\s*[/-]\s*)?(?P<no>\d{1,3})\s*[:.)-]*\s*")
        # Kasım 2024: "Karar Yılı / Karar No / Karar Tarihi" sütunları alt alta satırlarda
        ps = ps or self._bol(karar, metin, r"^20\d\d\s*\n\s*(?P<no>\d{1,3})\s*\n\s*(?P<tarih>\d{1,2}[./]\d{1,2}[./]20\d\d)\s*$")
        for p in ps:
            p.tarih = ayin_gunu(p.tarih, karar.ham["ay"], metin)
        return ps


class GaziemirAdaptor(IzmirAdaptor):
    def belgeler(self):
        for a, ad in self._sayfali("https://www.gaziemir.bel.tr/meclis-karar-ve-ozetleri.php?sayfa={}", DOSYA):
            if "//api.gaziemir" not in a:   # Nisan 2026 ve öncesi: alan adı kapandı, tohumda yalnız başlıkları var
                yield a, ad or urllib.parse.unquote(a.rsplit("/", 1)[-1]), donem(ad, urllib.parse.unquote(a))

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        """Karar başına bir Word belgesi, toplantı başına bir "karar özeti" var. Numara aynı kaynak kimliğini
        verir: komisyona havale edilen kararlar yalnız özette geçer."""
        yay = karar.ham["ay"]
        no = re.search(r"(?i)Karar\s*(?:No|Sayısı)\s*[:;.]*\s*(\d{1,3})\s*(?:/\s*(20\d\d))?", metin)
        t = re.search(r"(?i)Karar\s*Tarihi\s*[:;.]*\s*(" + TARIH + ")", metin)
        ozet = re.search(r"(?i)özet|tutana", karar.baslik) or not t and len(re.findall(r"(?i)Karar\s*No", metin)) > 1
        if ozet:
            gun_ = _tarih((re.search(TARIH, metin[:400]) or [None])[0]) or (yay if len(yay) == 10 else None)
            ps = self._bol(karar, metin, r"^\W*\d{1,3}\s*[-–.)]*\s*(?:Meclis\s*No\s*[:;.]*\s*[\d/\s]*)?[-–]?\s*Karar\s*No\s*[:;.]*\s*(?P<no>\d{1,3})\s*(?:/\s*\d{4})?\s*[-–:.]*\s*")
            for p in ps:
                p.tarih = gun_
                p.kaynak_id = f"{(gun_ or yay)[:4]}/{p.karar_no}"
            return ps
        karar.tarih = _tarih(t.group(1)) if t else None
        karar.karar_no = int(no.group(1)) if no else None
        govde = metin[max(m.end() for m in (no, t) if m):] if no or t else metin
        karar.metin = imzasiz(govde)
        ad = re.sub(r"(?i)\s*DOCX?\s+Yayın Tarihi.*$|^\s*\d{1,3}\s*[-.]?\s*(?:NOLU\s*)?(?:KARAR\b)?\s*[-.]?\s*", "", karar.baslik)
        ad = re.sub(r"(?i)^(?:OCAK|ŞUBAT|MART|NİSAN|MAYIS|HAZİRAN|TEMMUZ|AĞUSTOS|EYLÜL|EKİM|KASIM|ARALIK)\s+(?:AYI\s+)?", "", ad)
        karar.konu = karar.baslik = bosluk(ad)
        yil = no and no.group(2) or (karar.tarih or yay)[:4]
        if no:
            karar.kaynak_id = f"{yil}/{karar.karar_no}"
        return [karar]


class GuzelbahceAdaptor(IzmirAdaptor):
    def belgeler(self):
        for a, ad in self._liste("https://www.guzelbahce.bel.tr/dokumanlar/meclis-kararlari/", r"(?i)KARAR_OZETLERI[^/]*\.pdf$"):
            yield a, ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        # Başlık kutusu ("K. TARİHİ K. NO / 2014 1 1 03.01.2014 1") üye listesinin üstünde; 2009–2011'de kutu da numara da yok
        sonuc: list[Karar] = []
        parcalar = re.split(r"(?m)^\W*(?:MECLİS|BELEDİYE)\s+(?:(?:[1-3]\.?|I{1,2}\.?|BİRİNCİ|İKİNCİ)\s*)?BAŞKANI?\s*(?:V\.?|VEKİLİ|\([^)\n]{0,30}\))?\s*:", metin)
        for i in range(1, len(parcalar)):
            ust = parcalar[i - 1][-260:]
            b = re.search(r"(?is)(?:K\.\s*NO|Karar\s*(?:No|Numarası|Sayısı))\b.*?(" + TARIH + r")\s+(\d{1,3})\b", ust)
            m = re.split(r"(?i)\n[^\n]*(?:\bDÖNEM\s*\n|\w+\s+20\d\d\s+MECLİS\s+KARARLARI|İZMİR\s+İLİ\s*\n|Karar\s*Tarihi)", parcalar[i])[0]
            g = re.search(r"(?m)^\W*(?:Belediye\s+)?Meclisi(?:miz|n|miz)\w*\s|^\s*" + TARIH, m)
            t = b.group(1) if b else (re.search(TARIH, m[g.start():] if g else m) or [None])[0]
            # Başkan ve üye adları: içinde küçük harfli sözcük olmayan ilk satırlar
            m = imzasiz(m[g.start():] if g else re.sub(r"\A(?:(?![^\n]*[a-zçğıöşü]{3})[^\n]*\n)+", "", m))
            if b and sonuc and sonuc[-1].karar_no == int(b.group(2)):   # başlığı yinelenen devam sayfası
                sonuc[-1].metin += "\n" + m
                continue
            if len(m) > 40:
                sonuc.append(self._parca(karar, m, int(b.group(2)) if b else None, i, ayin_gunu(_tarih(t), karar.ham["ay"][:4], m)))
                onerge = re.search(r"(?s)Önerge\w*\s*;?\s*[“\"]\s*(.{30,})", m)
                sonuc[-1].konu = sonuc[-1].baslik = ilk_cumle(onerge.group(1) if onerge else re.sub(r"(?s)\A.{0,220}?(?:Toplantısında|yaptığı)\W+", "", m))
        for i, p in enumerate(sonuc):
            if any(p.kaynak_id == x.kaynak_id for x in sonuc[:i]):
                p.kaynak_id += f"-{i + 1}"
        return sonuc


class KaraburunAdaptor(IzmirAdaptor):
    def belgeler(self):
        for a, ad in self._liste("https://www.karaburun.bel.tr/tr/detay/meclis-kararlari/112", r"/files/[^/]+$"):
            yield a, ad, donem(ad, a)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        kutu = r"KARABURUN\s+BELEDİYE\s+BAŞKANLIĞI\s+MECLİS\s+KARARI\s"
        if len(re.findall(kutu, metin)) > 1:   # Nisan 2014: karar başına bir sayfa, "Karar Numarası: 26/5"
            ps = self._kayitlar(karar, metin, kutu, r"Karar\s+Numarası\s*:\s*(\d{1,3})\s*/", r"Karar\s+Tarihi[^\d\n]*(" + TARIH + ")",
                                r"(?i)saygı\s+duruşu\s+yapıldı\W*(?:\w\s+)?(?:Gündem\s+maddelerinin\s+görüşülmesine\s+geçildi\W*)?")
            ilk = Counter((p.karar_no or 0) - i for i, p in enumerate(ps)).most_common(1)[0][0]
            for i, p in enumerate(ps):
                p.karar_no, p.kaynak_id = ilk + i, f"{karar.kaynak_id}#{ilk + i}"
                p.metin = re.sub(r"\A\W*(?:\w\s+)?Gündemin\s+\d+\.\s*maddesine\s+konu\s+olan\s+", "", p.metin)
                p.konu = p.baslik = ilk_cumle(p.metin)
            return ps
        ps = self._bol(karar, metin, r"^[^\n(]{0,4}[({]\s*20\d\d\s*[-–—]\s*(?P<no>[\dlIO]{1,3})\s*[)}]\W*")
        if ps:
            ps[-1].metin = re.split(r"\n[^\n]*toplanılmak\s+üzere", ps[-1].metin)[0]
            return self._sira_duzelt(ps)
        # 2019'a kadar numara yok: açılıştan sonra her paragraf "... karar verildi. (5393 S.K. Mad.18/c)" ile biter
        g = re.split(r"(?i)birleşim,?\s+(?:başkan\w*\s+)?(?:tarafından\s+)?[^.\n]{0,40}açıldı\s*\.?", metin, maxsplit=1)[-1]
        g = re.split(r"(?i)\n[^\n]*(?:toplanılmak\s+üzere|birleşim[^\n]{0,40}kapatıldı)", g)[0]
        for i, m in enumerate(re.finditer(r"(?s)(.+?(?:karar\s+ver\w+|kabul\s+edil\w+|redded\w+|seçil(?:di|miş\w*))\s*\.?(?:\s*\([^)]{3,60}\))?)(?=\s*\n|\Z)", g), 1):
            if len(bosluk(m.group(1))) > 40:
                p = self._parca(karar, re.sub(r"\A[\W\d_]*?(?=(?:\d{1,5}\s+)?[^\W\d_]{2})", "", m.group(1)) if not re.match(r"\s*\d", m.group(1)) else m.group(1), None, i)
                p.konu = p.baslik = ilk_cumle(p.metin)
                ps.append(p)
        return ps or tek_karar(self, karar, metin)


class KarsiyakaAdaptor(IzmirAdaptor):
    def belgeler(self):
        s = self.getir_metin("https://www.karsiyaka.bel.tr/meclis-karar-ozetleri")
        for li in re.findall(r"(?s)<li\b.*?</li>", s):
            for a, _ in baglantilar(li, "https://www.karsiyaka.bel.tr/", DOSYA):
                ay = re.search(r'data-date="(\d\d)\.(\d{4})"', li)
                ad = re.sub(r"\s*Özet$", "", _duz(re.sub(r"^<li[^>]*>", "", li)))
                yield a, ad, donem(ad, f"{ay.group(2)}" if ay else "") if gun(ad) else f"{ay.group(2)}-{ay.group(1)}" if ay else donem(ad)

    # "1-(YAZI İŞLERİ MDR.-134972) ... önerge.\\nOY BİRLİĞİ İLE KABUL EDİLDİ :13"; komisyona gidenlerde ": XX"
    MADDE = r"(?m)^\s*(?=\d{1,3}\s*[-–.]\s*(?:[(\[]|[A-ZÇĞİÖŞÜ .+]{3,60}M(?:DR|D|ÜD)\b))"
    SONU = r"(?m)(?:EDİLDİ|VERİLDİ)\s*[.:;]?\s*(?:KARAR\s*NO)?\s*:\s*(?:XX+|\d{1,3})(?=\s*$)"   # maddenin son satırı
    SAYI = r"(?m)(?:[.:;]|\bNO)?\s*(?<!\d)(?<!\d[./])(XX+|\d{1,3})\s*$"

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        sonuc: list[Karar] = []
        yerler = [m.start() for m in re.finditer(self.MADDE, metin)] + [len(metin)]
        # İşareti tanınmayan madde öncekine yapışmasın: "EDİLDİ :208" satırından sonra yeni bir "EDİLDİ :209" geliyorsa böl
        sonlar = [m.end() for m in re.finditer(self.SONU, metin)]
        yerler = sorted({*yerler, *[a for a, b in zip(sonlar, sonlar[1:]) if not any(a <= y < b for y in yerler)]})
        tarih = None
        sayilar = {int(m.group(1)) for m in re.finditer(self.SAYI, metin) if m.group(1)[0] != "X"}
        # Yılın ilk toplantısında küçük numaralar gerçek, ötekilerde sayfa numarası
        ocak = karar.ham.get("ay", "")[5:7] == "01" and 1 in sayilar or len(sayilar & set(range(7, 13))) > 2 or max(sayilar, default=0) < 12
        for i, blok in enumerate([metin[:yerler[0]], *[metin[a:b] for a, b in zip(yerler, yerler[1:])]]):
            if i:
                adaylar = [m for m in re.finditer(self.SAYI, blok)
                           if re.search(SONUC + r"|edildi|alındı|bilgi", bosluk(blok[max(0, m.start() - 45):m.start()]))]
                # Tek başına satırda duran sayı, öncesinde ":" yoksa sayfa numarası olabilir; son çare olarak bakılır
                n = next((m for m in adaylar if not re.search(r"\n\s*$", blok[:m.start(1)]) or re.search(r"[:;]\s*$", blok[:m.start(1)])),
                         adaylar[0] if adaylar else None)
                no = None if not n or n.group(1)[0] == "X" else int(n.group(1))
                if no and no < 10 and (not ocak or any((x.karar_no or 0) >= no and x.tarih == tarih for x in sonuc)):
                    no = None   # sayfa numarası
                govde = re.sub(r"(?i)\s*KARAR\s*NO\s*:?\s*$", "", blok[:n.start()].rstrip(" :.\n")) if n else blok
                govde = re.sub(r"^\s*\d{1,3}\s*[-–.]\s*", "", govde).strip()
                if no is not None or not re.search(r"(?i)havale", govde[-400:]) and re.search(SONUC, govde):
                    ek = "-2" if no is not None and any(x.karar_no == no for x in sonuc) else ""
                    p = self._parca(karar, govde, no, len(sonuc) + 1, tarih, ek=ek)
                    p.konu = p.baslik = ilk_cumle(re.sub(r"^(?:[(\[]|(?=[A-ZÇĞİÖŞÜ .+]{3,60}[.\s]*-?\s*\d*[)\]]))[^)\]]*[)\]]\s*", "", govde))
                    sonuc.append(p)
            t = re.findall(r"(" + TARIH + r")\s*(?:TARİHLİ|\(OLAĞAN|\(?OLAĞANÜSTÜ|GÜNLÜ)", blok)
            tarih = _tarih(t[-1]) if t else tarih
        for g in {p.tarih for p in sonuc}:   # bir belgede birkaç oturum olabilir
            _komsu_duzelt([p for p in sonuc if p.tarih == g])
        return sonuc


class KemalpasaAdaptor(IzmirAdaptor):
    """www.kemalpasa.bel.tr Artvin'in Kemalpaşa'sıdır; İzmir'inki izmir-kemalpasa.bel.tr."""

    def belgeler(self):
        for a, _ in self._sayfali("https://www.izmir-kemalpasa.bel.tr/meclis?sayfa={}", r"^/belge\?d="):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(a).query)
            ad = q["ad"][0]
            if not re.search(r"(?i)gündem", ad):
                if q["d"][0].endswith("/1hCAHbqGgjAL.pdf"):   # listede "Ağustos 2022", belge Ağustos 2023 toplantısı
                    ad = ad.replace("2022", "2023")
                yield urllib.parse.urljoin(a, q["d"][0]), ad, donem(ad)

    belge_metni = staticmethod(kutulu_metin)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        ps = self._kayitlar(karar, metin, r"(?m)^[^\n]{0,4}MECLİS\s+KARAR\s+KAĞIDI", r"(?i)NUMARASI\W*(?:[\d.\s-]{6,30}/\s*)(\d{1,3})\b",
                            r"(?i)KARAR\s*TARİHİ\W*(" + TARIH + ")", r"(?i)\bADI\s+ve\s+SOYADI\b")
        for p in ps:
            p.metin = adsiz(p.metin)
            p.konu = p.baslik = ilk_cumle(re.split(r"(?i)müzekkerede\s+aynen\s*[;:]?\s*[\"“”]*", p.metin)[-1])
        return ps


class KinikAdaptor(IzmirAdaptor):
    def belgeler(self):
        for a, _ in self._sayfali("https://www.kinik.bel.tr/Content/CouncilDecisions/?page={}", r"(?i)/Uploads/.*\.pdf$"):
            ad = urllib.parse.unquote(a.rsplit("/", 1)[-1])
            yield a, ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        def gunu(m):   # "TOCAK 2026", "| NİSAN 2026", "İSEYLUL 2026", "5S KASIM 2025": 7, 1, 15, 5
            g = re.sub(r"^5S$|^2Z$", lambda x: x.group()[0], m.group(2)).translate(str.maketrans("İIl|TSGZ", "11117562"))
            return f"KARAR TARİHİ : {int(g)} {m.group(3).replace('EYLUL', 'EYLÜL')} {m.group(4)}"
        metin = re.sub(r"(KARAR\s*TAR[İI]H[İI])[\s:;.]*([\dİIl|TSGZ]{1,2})\s*(OCAK|ŞUBAT|MART|NİSAN|MAYIS|HAZİRAN|TEMMUZ|AĞUSTOS|EYL[ÜU]L|EKİM|KASIM|ARALIK)\s*(20\d\d)", gunu, metin)
        ps = self._kayitlar(karar, metin, r"KINIK\s+BELEDİYESİ\s+MECLİS\s+KARARI", r"(?i)KARAR\s*NUMARASI\W*\d{1,2}\s*/\s*(\d{1,3})",
                            r"(?i)KARAR\s*TARİHİ\W*(\d{1,2}\s+[A-ZÇĞİÖŞÜa-zçğıöşü]+\s+20\d\d)",
                            r"(?is)MEVCUT\s*ÜYE\b.{0,60}?\bkişi.{0,12}?(?:SAYISI)?[^\n]{0,3}\n",
                            r"(?is)KARARIN\s*ÖZÜ\W*(.+?)\n[^\n]{0,6}(?:KARAR\s*NUMARASI|MECLİS\s*:|BAŞKANI)")
        return ps


class KirazAdaptor(IzmirAdaptor):
    def belgeler(self):
        s = self.getir_metin("https://www.kiraz.bel.tr/meclis-kararlari")
        for a, slug in re.findall(r'(?s)href="([^"]+/meclis-kararlari/indir/\d+)".*?/meclis-kararlari/([^"/]+)"', s):
            if "karar" in slug:
                yield a, slug.replace("-", " "), donem(slug)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        return self._bol(karar, metin, r"^\s*\d{1,3}\s*[-.)4]?\s*\((?P<no>\d{1,3})\s*/\s*20\d\d\)\s*[-–]?\s*")


class MenderesAdaptor(IzmirAdaptor):
    belge_metni = staticmethod(kutulu_metin)

    def belgeler(self):
        for yil in range(date.today().year, 2019, -1):
            s = self.getir_metin(f"https://www.menderes.bel.tr/{yil}-meclis-kararlari/")
            for p in re.findall(r"(?s)<(?:p|li|h\d|td)\b.*?</(?:p|li|h\d|td)>", s):
                for a, _ in baglantilar(p, "https://www.menderes.bel.tr/", r"(?i)menderes.*\.(?:pdf|docx?)$"):
                    if a.startswith("https://eski."):
                        continue  # 2020-2021 dosyalarının sunucusu kapanmış, her gece zaman aşımı bekletir
                    ad = _duz(p)
                    yield a, ad, donem(urllib.parse.unquote(a.rsplit("/", 1)[-1]), ad, str(yil))

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        # Temmuz 2022'ye kadar numara ve tarih "MECLİS KARARI" başlığının üstünde
        metin = re.sub(r"(?im)^[^\n]{0,4}Karar\s*No\s*[:;.]?\s*(\d{1,3})\W*\n+[^\n]{0,4}Karar\s*Tarihi\s*[:;.]?\s*([^\n]{8,14})\n+[^\n]{0,4}MECLİS\s+KARARI[^\n]{0,4}$",
                       r"MECLİS KARARI\nKARAR NUMARASI: \1\nKARAR TARİHİ: \2", metin)
        baslik = r"(?m)^[^\n]{0,4}MECLİS\s+KARARI[^\n]{0,4}$"
        # Başlığı okunamamış ("NN, MECLİS KARARI", "MECLİS KARARI Emeği") kararın başına başlık konur
        metin = re.sub(r"(?im)^[^\n]{0,12}TAR[İIı]H[İIı]\W*\d[^\n]{0,25}KARAR\s*NUMARASI", lambda m: m.group() if re.search(
            baslik, metin[max(0, m.start() - 60):m.start()]) else "MECLİS KARARI\n" + m.group(), metin)
        ps = self._kayitlar(karar, metin, baslik, r"(?i)KARAR\s*NUMARASI\s*\W*\s*(\d{1,3})",
                              r"(?i)KARAR\s*TARİHİ\W*(" + TARIH + ")",
                              r"(?m)^[^\n]{0,5}(?:(?:Komisyon|Gündem|Başkanlık|Meclis\s+Üye|Önerge|Ek\s|İlave|Gündeme)[^\n;]{0,60}[-–]\s*[\dIl|]{1,2}\s*[;:.]|Gündem\s+Maddesi[^\n]{0,10})")
        for p in ps:   # gündem satırı tanınmadıysa üye listesi başta kalıyor: "Meclis 1. ve 2. Başkan Vekili Seçimi;"
            liste = re.search(r"(?is)\A.{0,1300}?BULUN(?:AN|MAYAN)\s+ÜYE", p.metin)
            g = liste and (re.search(r"(?m)^(?![^\n]*(?:Denil|edilen|dair|husus|neticesinde))[^\n;:]{5,110}[;:]\s*$", p.metin[:2200][liste.end():])
                           or re.search(r"\n\s*\n", p.metin[:2200][liste.end():]))
            if g:
                p.metin = p.metin[liste.end() + g.end():].strip()
                p.konu = p.baslik = ilk_cumle(p.metin)
        no = re.search(r"(\d{1,3})-Nolu-Karar", karar.kaynak_id)
        if no and len(ps) == 1:
            ps[0].karar_no, ps[0].kaynak_id = int(no.group(1)), f"{karar.kaynak_id}#{no.group(1)}"
        return ps


class MenemenAdaptor(IzmirAdaptor):
    def belgeler(self):
        for a, _ in self._sayfali("https://www.menemen.bel.tr/meclis-kararlari?page={}", r"(?i)/pdfcatalog/.*karar"):
            yield a, a.rsplit("/", 1)[-1], donem(a.rsplit("/", 1)[-1])

    belge_metni = staticmethod(tablo_metni)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        # Özet tablosunun ardına ya da önüne kararların suretleri ve yönetmelikler eklenmiş olabiliyor
        suret = re.search(r"MENEMEN\s+BELEDİYE\s*BAŞKANLIĞI\s+(?:[^\n]{0,20}\n)?[^\n]{0,12}MECLİS\s*KARARI", metin)
        if suret:
            ozet = re.search(r"KARAR\s+ÖZETLERİ", metin[suret.end():])
            metin = metin[suret.end() + ozet.start():] if ozet and suret.start() < 200 else metin[:suret.start()]
        return self._satirlar(karar, metin, 0, 1)


class NarlidereAdaptor(IzmirAdaptor):
    def belgeler(self):
        s = self.getir_metin("https://www.narlidere.bel.tr/meclis-kararlari.php?tur=kararlar&yil=0")
        for ar in re.findall(r"(?s)<article>.*?</article>", s):
            for a, _ in baglantilar(ar, "https://www.narlidere.bel.tr/", r"uploads/council/"):
                if a.endswith("20261117135345-5d10039eb5.pdf"):
                    continue  # 7 Haziran 2024 tutanağı; aynı kararlar numaralarıyla ayın özet tablosunda
                ad = re.search(r"(?s)<h3>(.*?)</h3>", ar)
                yield a, _duz(ad.group(1)) if ad else "", donem(_duz(ad.group(1)) if ad else "", a)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        """Tutanak: bölüm başlıklarının altında numaralı maddeler, her maddenin sonunda sonucu. Karar numarası yok.
        Haziran 2024'te bunun yerine "Sıra No, Karar Tarihi, Karar No, Karar Özeti" tablosu var."""
        if re.search(r"Karar Tarihi\s+Karar No\s+Karar Özeti", metin):
            ps = [self._parca(karar, bosluk(re.split(r"\n\s*T\.C\b", m.group(3))[0]), int(m.group(2)), 1, _tarih(m.group(1))) for m in re.finditer(
                r"(?ms)^\s*\d{1,2}\s*\n\s*(" + TARIH + r")\s*\n\s*(\d{1,3})\s*\n(.+?)(?=^\s*\d{1,2}\s*\n\s*" + TARIH + r"|\Z)", metin)]
            for p in ps:
                p.konu = p.baslik = ilk_cumle(p.metin)
            return ps
        metin = re.split(r"(?mi)^\W*(?:[A-ZIVX]{1,5}\s*[-.–])?\s*DİLEK\w*\s*(?:VE|,)?\s*TEM", metin)[0]
        sonuc: list[Karar] = []
        for i, md in enumerate(re.split(r"(?m)^\W{0,3}(?=[\dIl|]{1,2}\s?[-–.]\s*[A-ZÇĞİÖŞÜ\d“\"])", metin)[1:], 1):
            md = re.split(r"(?m)^\W*(?:[A-Z]|[IVX]{2,5}|V)\s?[-.–]\s*(?=[A-ZÇĞİÖŞÜ])|^[^\n]{0,8}BİRLEŞİM\b", md)[0]
            m = re.sub(r"\A[\dIl|]{1,2}\s?[-–.]\s*", "", md).strip()
            if len(m) > 40 and re.search(SONUC, m) and not re.search(r"(?i)oturum\s+açılış", m[:120]):
                p = self._parca(karar, m, None, i)
                p.konu = p.baslik = ilk_cumle(re.split(r"\bhak\.", m)[0] if "hak." in m[:200] else m)
                sonuc.append(p)
        return sonuc


class SeferihisarAdaptor(IzmirAdaptor):
    """Karar özetleri sayfanın kendisinde. Liste yalnız son yılı gösterir; eski sayfalar sıra numarasıyla açılır
    (adresteki yazı önemsizdir). Gündem, tutanak ve komisyon raporu sayfaları `bol`de elenir. Kimi karar sayfasına
    imzalı kararlar PDF olarak da eklenmiş (2009'da yalnız PDF var); tarihi yazdıkları için sayfadan önce gelirler."""

    # Sayfa menüyle başlar: başlık, "Anasayfa /", tür. Kararın gününü sayfa yazmaz
    BASLIK = r"\n([^\n]+)\n+\s*Anasayfa\s*/\s*Meclis Kararları\s*\n"

    def belgeler(self):
        u = "https://www.seferihisar.bel.tr/kararlar"
        nolar = [int(a.rsplit("-", 1)[1]) for a, _ in self._liste(u, r"/kararlar/.*-\d+$")]
        for no in range(max(nolar), 0, -1):
            sayfa = f"{u}/karar-{no}"
            m = re.search(self.BASLIK, html_metin(self.getir_metin(sayfa)))
            if m:
                for a, _ in self._liste(sayfa, r"/assets/dosyalar/[^/]+\.pdf$"):
                    yield a, m.group(1).strip(), ""
                yield sayfa, m.group(1).strip(), donem(m.group(1))

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        m = re.search(self.BASLIK, metin)
        if not m:
            return self._ek(karar, metin)
        g = re.split(r"ŞEFFAF BELEDİYECİLİK", metin[m.end():])[0]
        g = re.split(r"\(Özet\)\s*\n", g, maxsplit=1)[-1]
        ps = self._bol(karar, g, r"^\W*(?i:Karar)(?:\s*(?i:No|Sayısı))?\s*[:.]*\s*(?:E\s*[-.]?\s*)?(?:20\d\d\s*/\s*)?(?P<no>\d{1,3})\s*[-–:.\s\"“]+(?!sayılı)")
        for p in ps:
            p.kaynak_id = f"{karar.ham['ay'][:4]}/{p.karar_no}"
        return ps

    def _ek(self, karar: Karar, metin: str) -> list[Karar]:
        """2024'ten beri e-imzalı kararlar ("Karar Sayısı : E-17 KARAR ..."), 2009'da taranmış karar kâğıtları."""
        sonuc: list[Karar] = []
        for i, md in enumerate(re.split(r"(?i)SEFERİHİSAR\s+BELEDİYE(?:Sİ|\s+BAŞKANLIĞI)\s+MECLİS\s+KARAR[Iİ]?(?:\s+KAĞIDI)?|(?=\n[^\n]{0,5}KARAR TAR[İI]H[İI] )", metin)[1:], 1):
            t = re.search(r"(?i)Karar\s*Tarihi\W*(" + TARIH + ")", md[:300])
            n = re.search(r"(?i)Karar\s*Sayısı\W*(?:E-)?(\d{1,3})", md[:400]) or re.search(r"(?i)" + TARIH + r"\W+KARAR\s+([\dl]{1,3})\b", md[:300])
            g = re.search(r"(?m)^\W*KARAR\W*$|(?i:meclis\s+toplantısında)\W*", md)
            if not (t and g):
                continue
            p = self._parca(karar, imzasiz(re.split(r"\n\s*e-imzalıdır|\n\W*Hüseyin\s+EYGÜL", md[g.end():])[0]), int(n.group(1).replace("l", "1")) if n else 0, i, _tarih(t.group(1)))
            p.konu = p.baslik = ilk_cumle(re.sub(r"\A\W*(?:[\da-z]{1,2}\s*[-).]+\s*)+", "", p.metin))
            sonuc.append(p)
        for p in self._sira_duzelt(sonuc):
            p.kaynak_id = f"{(p.tarih or '')[:4]}/{p.karar_no or p.kaynak_id.rsplit('#', 1)[1]}"
        return sonuc


class SelcukAdaptor(IzmirAdaptor):
    def belgeler(self):
        for yil in range(date.today().year, 2016, -1):
            for k in json.loads(self.getir_metin(
                    f"https://www.selcuk.bel.tr/siteApi/services/meclisGundemVeKararlari.json?month=0&year={yil}")):
                if "Karar" in k["buttonTitle"] and "Gündem" not in k["title"]:
                    ay = yil_ay(k["date"])
                    g = re.match(r"\s*(\d{1,2})\s", k["date"])
                    yield (urllib.parse.urljoin("https://www.selcuk.bel.tr/", k["link"]), k["title"],
                           f"{ay[0]}-{ay[1]:02d}-{int(g.group(1)):02d}" if g and ay[1] else str(yil))

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        metin = re.sub(r"(?m)^\W*Sayfa\s*\d+\W*$", "", metin)
        if not re.search(r"(?i)Karar\s*No\W*20\d\d", metin):   # 2019: bir belgede toplantının bütün kararları
            return self._bol(karar, metin, r"^(?:\W*|[^\n]{0,30}\.)KARAR\s*[:;.«»-]+\s*(?P<no>\d{1,3})\b(?:[^\n]{0,12}$|(?=\s+[A-ZÇĞİÖŞÜ]))")
        metin = re.sub(r"(?m)^([^\n]{0,4}MECLİS\s+KARARI)\b[^\n]{1,8}$", r"\1", metin)
        satirlar, son = metin.split("\n"), 0
        for i, s in enumerate(satirlar):   # "Konusu" kutusu her kararda bir kez; başlığı okunamayan karar öncekine karışmasın
            if re.match(r"\W{0,3}Konusu\s*[:;»«ş]", s):
                ust = range(son + 1 if son else 0, i)
                if not any(re.search(r"MECLİS\s+KARARI\b.{0,8}$", satirlar[j]) for j in ust):
                    yer = [j for j in ust if re.match(r"(?i)\W*sayfa\s*\S{0,2}$|.{0,4}Karar\s*No", satirlar[j])]
                    yer = next((j for j in yer if re.search(r"(?i)Karar\s*No", satirlar[j])), yer[-1] if yer else max(ust, default=i))
                    satirlar[yer] = "MECLİS KARARI\n" + satirlar[yer]
                son = i
        metin = "\n".join(satirlar)
        ayir = r"(?m)^[^\n]{0,4}MECLİS\s+KARARI[^\n]{0,4}$"
        if not re.search(ayir, metin):   # taramada başlığın yanına kaşe yazısı karışmış
            ayir = r"(?m)^[^\n]{0,4}MECLİS\s+KARARI\b[^\n]*$"
        ps = self._kayitlar(karar, metin, ayir, r"(?i)Karar\s*No\W*20\d\d\s*[-–—]\s*(\d{1,4})",
                              r"(?i)Karar\s*Tarihi\W*(" + TARIH + ")", r"(?m)^[^\n]{0,3}\bKARAR[^\n]{0,3}$",
                              r"(?is)Konusu\W*(.+?)\n[^\n]{0,4}KARARA\s+KATILANLAR")
        for p in ps:   # "KİRA ERTELEMESİ Mukatder YAMAN *. Yazı.Jşleri": konu kutusuna karışan imza ve kaşe
            p.konu = p.baslik = re.sub(r"(?s)\A([^a-zçğıöşü©®*>#“”»]{4,}[A-ZÇĞİÖŞÜ)])\s+(?!\d+\s*[a-z])\S*[a-zçğıöşü©®*>#“”»].*", r"\1", p.konu)
        return ps


class BornovaAdaptor(IzmirAdaptor):
    """Her karar ayrı belge. Sağ üstte "KARARIN NOSU TARİHİ" kutusu, 2022'den beri "TEKLİF KONUSU:" satırı var;
    ikinci sayfadan sonra bu başlık yinelenir."""

    LISTE = "https://bornova.bel.tr/services/meclisGundemVeKararlari?month=0&year={}&type=karar"
    KUTU = r"(?s)BORNOVA\s+BELEDİYESİ(?P<kutu>(?:[^a-zçğıöşü]|(?<=T)arihi|(?<=N)o){0,500}?)M\s?E\s?C\s?L\s?İ\s?S\s+K\s?A\s?R\s?A\s?R\s?I"

    def belgeler(self):
        for yil in range(date.today().year, 2011, -1):
            for k in json.loads(self.getir_metin(self.LISTE.format(yil))):
                ay = yil_ay(k["date"])
                g = re.match(r"\s*(\d{1,2})\s", k["date"])
                yield k["link"], k["title"], f"{ay[0]}-{ay[1]:02d}-{int(g.group(1)):02d}" if g and ay[1] else str(yil)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        ilk = re.search(self.KUTU, metin)
        kutu = ilk.group("kutu") if ilk else ""
        t = re.search(r"\d{1,2}\s?[./]\s?\d{1,2}\s?[./]\s?\d{4}", kutu)
        n = re.search(r"\b\d{1,3}\b", kutu.replace(t.group(), "") if t else kutu)
        ad = re.match(r"\W*(\d{1,3})\b", karar.ham.get("belge") or karar.baslik)
        bag = re.match(r"\D*(\d{1,3})\b", karar.kaynak_url.rsplit("/", 1)[-1])
        # Başlıktaki numara esas (kutudaki yanlış okunabiliyor). Belge de dosya adı da başka numara diyorsa kaynak
        # başka kararın belgesini bağlamıştır ("343" → 345.10.26.pdf): belgenin kendi numarası kalır, ikizi elenir.
        n = n if n and bag and int(n.group()) == int(bag.group(1)) else ad or n
        no, tarih = int(re.sub(r"\D", "", n.group())) if n else None, _tarih(re.sub(r"\s", "", t.group())) if t else None
        m = re.sub(self.KUTU, "\n", metin)
        return [self._parca(karar, imzasiz(m), no, 1, tarih, konu=self._konu(m))]

    @staticmethod
    def _konu(m: str) -> str:
        """Teklif konusu; eski kararlarda okunan yazının ilk cümlesi. "Yazıda:", "İlgi: ... sayılı yazısı" ve
        "... Olur'larınıza arz ederim, denilmekte olup;" konu değildir."""
        k = re.search(r"(?s)TEKL[İI]F[İI]?N?\s+KONUSU\s*:?\s*(.+?)(?=\n[^\na-zçğıöşü]*KOM[İI]SYONU?[^\na-zçğıöşü]*KARAR|\Z)", m)
        k = k.group(1) if k else re.sub(r"(?s)\A.{0,400}?Meclise\s+hitaben\s+(?:okun|sun)\w+\W*", "", m)
        if s := re.search(r"(?s)\A\W*(?:Yazıda\s*:?\s*)?İhtisas\s+Komisyonu\s+Üye\s+Seçimi.*?([A-ZÇĞİÖŞÜ][^.;:\n]{3,60}?)\s+Komisyonun?a?\s", k):
            return f"İhtisas Komisyonu Üye Seçimi: {bosluk(s.group(1))} Komisyonu"
        if s := re.search(r"(?s)açık\s+oylama\s+sonucu?\b.{0,60}?yıllığına\s+(.{4,80}?)\s+Komisyonu?\s+üye", k):
            return f"İhtisas Komisyonu Üye Seçimi: {bosluk(s.group(1))} Komisyonu"
        k = re.sub(r"\A\W*(?:İlgili\s+)?[yY]azıda\s*[:;]?\W*", "", k)
        # Eski komisyon raporları: "Başkanlık Önergesine ilişkin ... raporunda; Meclisimizin ... havale edilen <konu>"
        k = re.sub(r"(?s)\A.{0,400}?[öÖ]nergesine\s+ilişkin\s.{0,200}?raporu?nda\s*[;:,]\s*", "", k)
        k = re.sub(r"(?s)\A\W*Meclisimizin\s.{0,120}?havale\s+edilen\s+(?=[A-ZÇĞİÖŞÜ])", "", k)
        k = re.sub(r"(?s)\A\W*(?:Yazıda\s*:?\s*)?İlgi\s*:.{5,300}?sayılı\s+(?:iç\s+)?yazı\w*\W*\n\s*", "", k)
        k = re.sub(r"\A\s*(?:[A-ZÇĞİÖŞÜ –-]*KOMİSYON\w*\s+KARAR\w*\s*:?\s*\n\s*)+", "", k)
        if g := re.match(r"(?s)[^a-zçğıöşü]{0,300}?GÜNDEM\w*\s+KALMASI\w*[^a-zçğıöşü]{0,60}?DOSYALAR\W*", k):
            return ilk_cumle("Komisyon gündeminde kalan dosyalar: " + re.sub(r"\A\d{1,2}\s*[-–.)]\s*", "", k[g.end():]))
        # İçkili yer başvurusu yönetmelik maddesiyle başlar; konu, istenen sokaktır
        if g := re.search(r"(?s)(?:başvuru\w*|dilekçe\w*)\s*,\s*([^;]{10,250}?)\s+içkili\s+yer\s+(?:krokisi\w*|bölgesi\w*|kapsamı\w*)\s+alınması", k[:2500]):
            return bosluk(g.group(1)) + " içkili yer krokisine alınması"
        # Dayanak maddenin alıntısı ve norm kadro yönetmeliğinin künyesi konu değildir
        k = re.sub(r"(?s)\A[^\n]{0,160}?madde\w*.{0,1500}?(?:hükmü\s+(?:bulunmaktadır|yer\s+al\w+|gere\w+)|hükmündedir|hükmüne\s+istinaden|denilmektedir|gördürülebilir)[\s.,”\"’']*(?=\S)", "", k)
        k = re.sub(r"(?s)\A[^.]{0,20}(?:22\s+Şubat|22[./]02[./]|12\s+Eylül).{0,420}?(?:[çÇ]erçevesinde|kadro\s+cetvellerinde)(?:\s*,|\s+ve\b)?\s*", "", k)
        k = re.sub(r"\A\W*[dD]enilmektedir\W*", "", k)
        k = k[:1].replace("i", "İ").upper() + k[1:]
        return re.sub(r"\W*(?:Olur\S*\s*larınıza\s+)?(?:arz\s+(?:olunur|ederi[mz])\W*)?(?:denilmekte\s+olup\W*)?\Z", "", ilk_cumle(k))


class TorbaliAdaptor(IzmirAdaptor):
    belge_metni = staticmethod(torbali_metin)
    # Konu yerine geçmiş tören sözleri: "Önerge 2-Başkanlığın havalesiyle ... müzekkeresi okundu"
    KALIP = (r"(?i)\bn?erge\b|ÖNERGELER|havalesiyle|sunuş yazısı|(?:dilekçe|önerge)(?:si)?\s+(?:okun|orun)"
             r"|(?:KOMİSYON\w*|ORTAK HAZIRLANAN)\s+RAPORU?\b|^\W*(?:\w\W+)?İlgi|Tetkik edilmek")

    @staticmethod
    def _istem(metin: str) -> str:
        """Önergenin istediği iş: "Müzekkeresinde;" sözünden sonraki ilk cümle, "İlgi" satırları atlanarak."""
        m = re.search(r"(?i)\b(?:mü\w{0,2}zek\w*?[tr]es\w*nde|yazıs?ında|önerge(?:sin)?de|dilekçe(?:sin)?de)\s*[;:,.]", metin[:900])
        if not m:
            m = re.search(r"(?is)KOMİSYON\w*\s+RAPORU?\b(?:\s*\n[^\n]{0,45}(?=\n))*", metin[:400])
        if not m:
            return ""
        satirlar = metin[m.end():].strip().split("\n")
        while len(satirlar) > 1 and (len(re.findall(r"[a-zçğıöşüA-ZÇĞİÖŞÜ]{3,}", satirlar[0])) < 3 or re.match(
                r"(?i)\W*(?:\w{1,2}\W+)?(?:İLG[İI]\b|[a-f]\s?\)).{0,110}(?:yaz[ıi]\w*|dilekçe\w*|sayılı|başvuru\w*|karar\w*|tarih\w*)\W*$", satirlar[0])):
            satirlar.pop(0)
        g = re.sub(r"\A(?:[^\w\"“(]|(?:[a-zıi]{1,2}|[İNI])\s)+", "", "\n".join(satirlar))
        # Komisyon raporunun değişmeyen girişi: "Tetkik edilmek üzere ... aşağıda maddeler halinde belirtilerek ... 1-"
        g = re.sub(r"(?is)\A\W*(?:\d\W+)?[TL]e[tl]kik edilmek üzere.{20,420}?(?:karar\s+verilmi[şs]\w*|belirti\w+|verilmişti|incelenerek(?!,))"
                   r"(?:\W*(?:karar\s+verilmi[şs]\w*|[^\n]{0,30}\n))?\W*(?:\d{1,2}[./]\d{1,2}[./]\d{4})?\W*(?:[1l]\s*[-–.)]|\*)?\s*", "", g)
        g = re.sub(r"(?is)\A.{0,26}?(?:Torbalı\s+)?Belediye(?:miz)?\W+Mecli\S*\s(?:.{10,190}?sayılı\s+(?:meclis\s+)?karar(?:ıyla|ında)\s*[;,:]"
                   r"|(?:(?!havale).){0,190}?havale\s+(?:\w\s+){0,2}edilen(?!\s+konu))[\s;,:“\"]*(?:a\s?\)\s*)?", "", g)
        return ilk_cumle(g) if len(g) > 25 else ""

    def belgeler(self):
        for a, ad in self._liste("https://www.torbali.bel.tr/meclis-kararlari-1758", r"assets/upload/"):
            if a.endswith("06_937-434_7190-434.pdf"):
                continue  # "Nisan 2019" diye bağlanan dosya Kasım 2015 kararlarının kopyası
            if re.search(r"(?i)karar", ad) and not re.search(r"(?i)gündem", ad):
                yield a, ad, donem(re.sub(r"^\d+ \S+ \d{4} ", "", ad), ad)

    # Her karar "... OTURUMUNA AİT MECLİS KARARI" başlığıyla yeni sayfada başlar. Karar numarası yalnız ilk
    # kararda ("53172231/7/95") yazılı olabiliyor; ötekiler sırayla numaralanır. Çerçeve çizgileri harf okunup
    # başlığa karışıyor ("| MECLİS KARARI ii"); başlık hiç okunamadıysa "OTURUMUNA AİT" satırından bölünür.
    BASLIK = r"[^\n]{0,8}M[EF]CL[İI]S\s+KARAR[Iİ]\b[^\n]{0,6}$"
    MADDE = (r"(?m)^(?:" + BASLIK + r"|[^\n]{0,60}(?:OTUR[UL]MU?N?A|SYEURUMLUMA|UTURUMUNA)\s+A[İIT][İIT][^\n]*$"
             r"(?!(?:\n[^\n]{0,40}$){0,3}?\n" + BASLIK + r")(?:\n[^\n]{0,40}KA[RH][^\n]{0,30}$)?)")

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        sonuc: list[Karar] = []
        for i, md in enumerate(re.split(self.MADDE, metin)[1:], 1):
            no = re.search(r"(?i)karar\s*n(?:o|umarası)\W*[52][3S5]17\s?2231\s*[/.1#(]\s*\d+\s*[/.]\s*(\d{1,3})", md[:400])
            t = re.search(r"(?i)karar\s*tarihi\W*(" + TARIH + ")", md[:400])
            m = re.split(r"(?i)oturum\s*n[ou]\W*\d*\W*\n", md, maxsplit=1)[-1] if no else md
            m = re.sub(r"(?i)\A(?:[^\n]{0,8}(?:KARAR\s+TAR[İI]H|KARAR\s+N(?:O\b|UMARASI)|B[İI]RLE[ŞS][İI]M\s+NO)[^\n]*\n|[^\n]{0,6}\n)+", "", m.lstrip())
            if k := re.search(r"(?i)hakk[ıi]ndayd[ıi]\W*(?:BAŞKANLIK\s+ÖNER\S*(?:\s?ERİ)?)?|(?=\bÖnerge\s*\d{1,2}\s*[-–.])", m[:700]):
                m = m[k.end():]
            m = re.sub(r"(?s)\A\W*MADDE\s*\d+.{0,120}?hakkındaydı\W*(?:BAŞKANLIK\s+ÖNERGELERİ)?", "", m)
            m = re.sub(r"\n[^\n]{0,8}(?:T\s*\.?\s*C\.?[^\n]{0,4}\n)?[^\n]{0,8}TO[RZ]BALI BELED[İI]\s?YES[İI](?:.*\n?){0,4}\Z", "", m)
            if len(bosluk(m)) < 40:
                continue
            p = self._parca(karar, imzasiz(m), int(no.group(1)) if no else None, i,
                            ayin_gunu(_tarih(t.group(1)) if t else None, karar.ham["ay"], md))
            p.konu = p.baslik = ilk_cumle(re.sub(r"(?is)\A.{0,25}?(?:Önerge\s*)?\d{1,2}\s*[-–.]\s*.{0,260}?(?:sayılı\s+(?:yazısı|müzekkeresi)(?:\s+okundu\W+(?:Müzekkeresinde|Yazısında))?|(?:Müzekkeresinde|(?:sunuş|müzekkere) yazısında)\W)\W*(?:[a-zıi]{1,2}\s+)?", "", p.metin))
            # Gündem maddesinin adı kararın konusudur; "gelen önergelerin görüşülmesi" gibi toplu başlıklar değil.
            g = re.search(r"(?is)MADDE\s*\d+.{0,60}?maddesi\W*?[\"“”]\s*(.{15,400}?)[\"“”]\s*hakk?[ıi]ndayd[ıi]", md[:900])
            if g and not re.search(r"(?i)önerge|rapor(?:lar)?ın|gelen|yoklama|tutana", g.group(1)):
                p.konu = p.baslik = bosluk(re.sub(r"(?<=\s)[iİıN|©]\s+(?=[\wçğıöşü])", "", bosluk(g.group(1))))
            elif re.match(r"(?i)\W*Başkanlığın (?:havalesiyle|bu husustaki)", p.konu):
                govde = re.sub(r"(?is)\A.{0,400}?okundu\W+(?:\w+\s+)?(?:(?:müzekkere|yazı|sunuş|önerge)\S*\W+)?", "", p.metin, count=1)
                p.konu = p.baslik = ilk_cumle(govde) or p.konu
            if re.search(self.KALIP, p.konu[:260]):
                p.konu = p.baslik = self._istem(p.metin) or p.konu
            sonuc.append(p)
        _ortak_sira(sonuc)
        _komsu_duzelt(sonuc)
        _bosluk_doldur(sonuc)
        _komsu_tarih(sonuc)
        return sonuc


class UrlaAdaptor(IzmirAdaptor):
    TABAN = "https://www.urla.bel.tr/"

    def belgeler(self):
        yillar = self._liste(self.TABAN + "ListeSayfa/31/meclis-kararlari", r"/ListeSayfa/\d+/20\d\d-")
        gorulen = {a for a, _ in yillar}
        for yurl, yad in yillar:
            yield from self._in(yurl, yad, gorulen)

    def _in(self, u: str, yol: str, gorulen: set[str]):
        for a, ad in self._liste(u, r"/(?:Liste)?Sayfa/\d+/"):
            if a in gorulen or not re.search(r"(?i)mecl", a) or "/ListeSayfa/31/" in a:
                continue
            gorulen.add(a)
            if "/ListeSayfa/" in a:
                yield from self._in(a, f"{ad} {yol}", gorulen)
            else:
                s = self.getir_metin(a)
                for d in dict.fromkeys(re.findall(r'(?i)(?:href|src)="([^"]+\.(?:pdf|docx?|jpe?g))"', s)):
                    if re.search(r"(?i)mecl", d):
                        d = urllib.parse.urljoin(self.TABAN, html.unescape(d))
                        dad = urllib.parse.unquote(d.rsplit("/", 1)[-1]).replace("16subat2016", "16subat2017")   # içindeki kararlar 2017
                        yield d, f"{ad} {yol}", donem(dad, f"{ad} {yol}")

    # Her karar kendi sayfasında: "Karar Tarihi :07.12.2018 ... Karar No :410 ... KARAR 410 : <metin> ... imzalar"
    MADDE = r"(?m)^(?:\W*|[^\n]{0,20}[^\w\n])(?=URLA\s+BELEDİYESİ\s+MECLİS\s*KARARI[^\n]{0,6}$)"

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        sonuc: list[Karar] = []
        if re.search(self.MADDE, metin):   # yalnız kimi kararın başlığı okunamamışsa o kararın başına konur
            metin = re.sub(r"(?m)^\W*Karar\s+Tarihi\b", lambda m: m.group() if re.search(self.MADDE, metin[max(0, m.start() - 250):m.start()])
                           else "\nURLA BELEDİYESİ MECLİS KARARI\n" + m.group().lstrip(), metin)
        madde = self.MADDE if re.search(self.MADDE, metin) else r"(?m)^\W*(?=Karar\s+Tarihi\b)"   # başlık taramada okunamamış
        for i, md in enumerate(re.split(madde, metin)[1:], 1):
            bas = re.search(r"(?i)karar\s*no\s*[:;.]*\s*[a-z]?(\d{1,3})", md)
            govde = re.search(r"(?m)^\W*KARAR\s*[-:]?\s*(\d{1,3})\s*[-:;.]*\s*", md)
            t = re.search(r"(?i)(?:karar|toplantı)\s*tarihi\s*[:;.]*\s*(" + TARIH + ")", md)
            no = int((bas or govde).group(1)) if bas or govde else None
            m = md[govde.end():] if govde else md
            if len(bosluk(m)) < 15:
                continue
            if not govde and sonuc and (no is None or no == sonuc[-1].karar_no):
                sonuc[-1].metin += "\n" + md   # uzun kararın devam sayfası
                continue
            ek = "-2" if any(x.karar_no == no for x in sonuc) else ""
            p = self._parca(karar, imzasiz(m), no, i, ayin_gunu(_tarih(t.group(1)) if t else None, karar.ham["ay"], md), ek=ek)
            p.konu = p.baslik = ilk_cumle(p.metin)
            sonuc.append(p)
        ters = [p.karar_no or 0 for p in sonuc]
        if sum(a > b for a, b in zip(ters, ters[1:])) > len(ters) / 2:   # yeniden eskiye sıralı belge
            _ortak_sira(sonuc[::-1])
        else:
            _ortak_sira(sonuc)
        return _komsu_duzelt(sonuc)


class OdemisAdaptor(IzmirAdaptor):
    """Ortak CMS'nin eski sürümü: form yıl yıl sorulur; karar özetleri PDF, gündemler metin olarak durur."""

    def _yil(self, yil: int) -> str:
        """Formu gönderir (testlerde `getir_metin` ile değiştirilir)."""
        import http.cookiejar
        import urllib.request

        from ..http import USER_AGENT, ssl_baglami
        adres = "https://www.odemis.bel.tr/mecliskararlari"
        if not hasattr(self, "_acici"):
            self._acici = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_baglami()),
                                                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            self._acici.addheaders = [("User-Agent", USER_AGENT)]
            ilk = self._acici.open(adres, timeout=90).read().decode("utf-8", "replace")
            self._belirtec = re.findall(r'name="_token" value="([^"]+)"', ilk)[-1]
        govde = urllib.parse.urlencode({"_token": self._belirtec, "ay": "", "yil": yil, "submit": "Karar Getir"})
        return self._acici.open(adres, govde.encode(), timeout=120).read().decode("utf-8", "replace")

    def belgeler(self):
        for yil in range(date.today().year, 2011, -1):
            for k in reversed(kayitlar(self._yil(yil), "https://www.odemis.bel.tr/")):
                if "gündem" not in kucuk(k["baslik"]):
                    for adres, _ in k["belgeler"]:
                        yield adres, f"{k['baslik']} ({k['no']})", k["tarih"] or donem(k["baslik"])

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        metin = re.sub(r"(?mi)^\s*Ödemiş Belediye Meclisinin[^\n]*karar özetleri\s*(?:(?:Sayfa\s*)?\d+\s*/\s*\d+)?\s*$", "", metin)
        return self._bol(karar, metin, r"^\W*(?:KARAR\s+)?SAYISI\s*[:;.]?\s*(?P<no>\d{1,3})\b\s*[-–:;.]*\s*")


class BergamaAdaptor(IzmirAdaptor):
    """Toplantı başına karar özeti PDF'i. 2012-2024 kararlarının tam metni e-belediyeden alındığı (tohum) için 2025'ten okunur."""

    def belgeler(self):
        for a, ad in self._liste("https://www.bergama.bel.tr/meclis/meclis-karar-ozetleri/", r"(?i)\.pdf$"):
            if re.search(r"(?i)karar|özet", ad) and donem(ad) >= "2025":
                yield a, ad, donem(ad)

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        if not re.search(r"Karar\s*No\s*[:;.]*\s*\d{5,}", metin):   # 2020'ye kadar: tarih, "20/123", özet sütunları
            return self._bol(karar, metin, r"^\s*(?:(?P<tarih>\d\d[./]\d\d[./]20\d\d)\s+)?(?:20)?[12]\d\s*/\s*(?P<no>\d{1,3})\s*$", madde_konu)
        ps = self._kayitlar(karar, metin, r"(?m)^[^\n]{0,6}BERGAMA\s+BELEDİYE(?:Sİ|\s+BAŞKANLIĞI)\b[^\n]{0,20}$", r"(?i)Karar\s*No[\s\S]{0,40}?105\W{0,3}04\W*\d\d\W*(\d{1,3})\b",
                            r"(?i)\bTarih[i]?\s*[:;.]+\s*(" + TARIH + ")", r"görüşülmesine\s+geçildi\.?|toplandı\.")
        for p in ps:
            # "... tarihli ve 97621 sayılı <konu> konulu yazısı"
            m = re.search(r"(?s)\d{4}\s+tarihli\s+ve\s+[\w./-]+\s+sayılı\s+[\"“”'‘’]*\s*((?:(?!\bsayılı\b).){4,300}?)[\s\"“”'‘’]+konulu\s+(?:yazı|önerge|dilekçe|rapor)", p.metin)
            p.konu = p.baslik = bosluk(m.group(1)) if m else madde_konu(usulsuz(p.metin))
        return ps


class TireAdaptor(IzmirAdaptor):
    """Karar başına tarih, numara, özet ve PDF (2019'dan beri). Site yalnız Türkiye'den açılıyor. Ayrı sayfadaki
    toplantı özetleri aynı kararları içerir."""
    KISA_KONU = 0   # metin her zaman "havale edilen ... önergesine ilişkin" diye başlar

    def belgeler(self):
        gorulen: set[str] = set()
        for n in range(1, 200):
            yeni = 0
            for tr in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>",
                                 self.getir_metin(f"https://www.tire.bel.tr/tr/Kurumsal/MeclisKararlari?page={n}")):
                u = re.search(r'href="(/YuklenenDosyalar/[^"]+)"', tr)
                h = [_duz(x) for x in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", tr)]
                if u and len(h) >= 3 and u.group(1) not in gorulen:
                    gorulen.add(u.group(1))
                    yeni += 1
                    yield "https://www.tire.bel.tr" + html.unescape(u.group(1)), f"{h[1]} {h[2]}", tarih_cevir(h[0]) or donem(h[1])
            if not yeni:
                return

    def ayir(self, karar: Karar, metin: str) -> list[Karar]:
        m = re.match(r"\s*(?:\d{4}\s*[-/]\s*)?(\d{1,3})(?:\s*[-/]\s*20\d\d)?\s+(.*)", karar.baslik)
        karar.karar_no = int(m.group(1)) if m else None
        karar.konu = karar.baslik = bosluk(m.group(2) if m else karar.baslik)
        if "Toggle navigation" in metin:   # PDF bağlantısı boş, belge yerine sitenin sayfası geliyor
            karar.metin = karar.konu
            return [karar]
        if m := re.search(r"(?m)^\W*İLGİLİ\s+BİRİM|(?<=MECLİS KARARI)\s*\n", metin[:1200]):   # başlık kutusu
            metin = metin[m.start():]
        karar.metin = imzasiz(metin) if len(metin.strip()) > 60 else karar.konu
        return [karar]
