"""Zeytinburnu Belediyesi: tek sayfada oturum başına toplu karar PDF'leri.

Kaynak: https://zeytinburnu.istanbul/zeytinburnu-kurumsal/belediye-meclisi/meclis-kararlari/
3 Aralık 2026'da Türkiye IP'sinden incelendi: ~1.400 PDF, 2006–2026. 2021'de geçmiş yıllar
toplu yüklenmiş (`wp-content/uploads/2021/08/karar-03.12.2014_meclis.pdf`); bir kısmı taranmış
(OCR gerekir). Site yalnızca Türkiye'den açılıyor.

Her karar bir sayfa: önce "RAPOR VE KARAR:" gövdesi, ardından künye ve imzalar:

    T.C. / ZEYTİNBURNU BELEDİYE BAŞKANLIĞI / MECLİS KARARI
    Karar No: 2026/73 / Dairesi: … / Karar Tarih:08/10/2026 / Konu: … / Evrak No: … / Özet: …
    … GÖRÜLDÜ 08/10/2026 Ömer ARISOY Belediye Başkanı 1
    [Doğrulama Kodu : … Bu belge, güvenli elektronik imza ile imzalanmıştır.]

Künye gövdeden sonra geldiği için bölme, künyenin bittiği yerden (imza satırları) yapılır.
"""
from __future__ import annotations

import re
from dataclasses import replace

from ..metin import bosluk, tarih_cevir
from ..models import Karar
from .ortak import baglantilar
from .ozet_pdf import TopluPdfAdaptor

KUNYE = re.compile(r"MECL[İI]S\s+KARARI\s*\n?\s*Karar\s+No\s*:\s*(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})", re.I)
KUNYE_SONU = re.compile(
    r"Belediye\s+Başkan(?:ı|\s+V(?:\.|ekili))[^\n]*\n(?:\s*\d{1,2}\s*\n)?"
    r"(?:\s*Doğrulama\s+Kodu.*?imzalanmıştır\.?)?", re.S | re.I)
ALAN = r"{}\s*:\s*(.+?)\s*(?:\n|$)"
DOSYA_TARIHI = re.compile(r"(\d{1,2})[.\-_](\d{1,2})[.\-_](\d{4})")
_AY = {"ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7,
       "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12}


def dosya_tarihi(url: str) -> str | None:
    """Dosya adındaki oturum tarihi ('08-Ekim-2026', '09.09.2026', '03-12-2007')."""
    ad = url.rsplit("/", 1)[-1].lower()
    m = DOSYA_TARIHI.search(ad)
    if m:
        return tarih_cevir(f"{m.group(1)}.{m.group(2)}.{m.group(3)}")
    m = re.search(r"(\d{1,2})-([a-z]+)-(\d{4})", ad)
    if m and m.group(2) in _AY:
        return f"{m.group(3)}-{_AY[m.group(2)]:02d}-{int(m.group(1)):02d}"
    return None


def sira_anahtari(url: str) -> tuple:
    t = dosya_tarihi(url)
    if t:
        return (t,)
    m = re.search(r"/uploads/(\d{4})/(\d{2})/", url)  # tarih adda yoksa yükleme ayı
    return (f"{m.group(1)}-{m.group(2)}-00",) if m else ("0",)


class ZeytinburnuAdaptor(TopluPdfAdaptor):
    SAYFA = "https://zeytinburnu.istanbul/zeytinburnu-kurumsal/belediye-meclisi/meclis-kararlari/"

    def pdfler(self) -> list[tuple[str, str]]:
        s = self.getir_metin(self.ayarlar.get("sayfa", self.SAYFA))
        b = baglantilar(s, "https://zeytinburnu.istanbul/", r"(?i)(?:/wp-content/uploads/.+\.pdf$|/Document/MeclisKararlari/)")
        # Aynı belge hem www'lu hem www'suz adresle geçebilir
        tekil = {}
        for url, _ in b:
            tekil.setdefault(url.replace("://www.", "://"), url)
        sonuc = [(u, u.rsplit("/", 1)[-1]) for u in tekil.values()]
        return sorted(sonuc, key=lambda x: sira_anahtari(x[0]), reverse=True)

    def kararlari_listele(self):
        for k in super().kararlari_listele():
            k.tarih = dosya_tarihi(k.kaynak_id)
            yield k

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        kunyeler = list(KUNYE.finditer(metin))
        if not kunyeler:
            return super().bol(karar, metin)
        parcalar: list[Karar] = []
        bas = 0
        for i, m in enumerate(kunyeler):
            sonraki = kunyeler[i + 1].start() if i + 1 < len(kunyeler) else len(metin)
            s = KUNYE_SONU.search(metin, m.end(), sonraki)
            bitis = s.end() if s else sonraki if i + 1 == len(kunyeler) else _satir_sonu(metin, m.end(), sonraki)
            parca = metin[bas:bitis].strip()
            bas = bitis
            no = int(m.group("no"))
            kunye = metin[m.start():bitis]
            if parcalar and parcalar[-1].karar_no == no:  # çok sayfalı karar
                parcalar[-1].metin += "\n" + parca
                continue
            tarih = re.search(ALAN.format(r"Karar\s+Tarih[iİ]?"), kunye, re.I)
            konu = re.search(ALAN.format("Konu"), kunye)
            ozet = re.search(r"Özet\s*:\s*(.+?)(?:\n[A-ZÇĞİÖŞÜ][a-zçğıöşü]+\s+[A-ZÇĞİÖŞÜ]{2,}|\n\s*\n|$)", kunye, re.S)
            parcalar.append(replace(
                karar,
                kaynak_id=f"{karar.kaynak_id}#{m.group('yil')}/{no}",
                karar_no=no,
                tarih=(tarih_cevir(re.sub(r"\s+", "", tarih.group(1))) if tarih else None) or karar.tarih,
                konu=bosluk(konu.group(1)).rstrip(" .") if konu else "",
                baslik=bosluk(ozet.group(1)) if ozet else (bosluk(konu.group(1)) if konu else ""),
                metin=parca,
                ham={**karar.ham, "toplu_kaynak": karar.kaynak_id},
            ))
        return parcalar


def _satir_sonu(metin: str, bas: int, son: int) -> int:
    """İmza satırı bulunamazsa künyeyi 'Özet:' satırından sonra keser."""
    m = re.search(r"Özet\s*:[^\n]*\n", metin[bas:son])
    return bas + m.end() if m else son
