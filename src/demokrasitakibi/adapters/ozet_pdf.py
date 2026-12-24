"""Aylık ya da birleşim başına toplu PDF yayımlayan belediyeler.

Hepsi aynı kalıpta: bir liste sayfasından PDF bağlantıları toplanır, her PDF
okunup (gerekirse OCR) "Karar No" başlıklarından ya da özet tablosu
satırlarından kararlara bölünür.

- Şişli: aylık "Karar Özetleri" PDF'leri (tarih, no, konu tablosu), sayfalı AJAX liste; Mart 2025'ten
  beri "Meclis Sıfatlı Encümen Karar Özetleri" kategorisinde.
- Bahçelievler: ay başına "karar özeti" sayfası → PDF (taranmış, tablo).
- Küçükçekmece: yıl → ay sayfası → aylık özet PDF (tablo); 2017'de tablo ay sayfasının kendisinde.
- Şile: tek sayfada aylık tam metin PDF'leri ("Karar No : 2024/54").
- Ümraniye: tek sayfada birleşim başına tam metin PDF'leri ("KARAR NO: 2026/132"; 2008–2018'de
  sayfa başlığı "Sayfa: 1/2 09/08/2012 2012/88", 2015'ten sonra ":02/02/2015 :2015/28").
- Sultanbeyli: birleşim başına karar PDF'leri (WordPress).
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Iterator

from ..metin import bosluk, kucuk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor
from .ortak import _OCR_RAKAM, BASLIK_KARAR_NO, SATIR_OZET, baglantilar, bol_kararlar, html_metin

_AY = {"ocak": 1, "subat": 2, "şubat": 2, "mart": 3, "nisan": 4, "mayis": 5, "mayıs": 5, "haziran": 6,
       "temmuz": 7, "agustos": 8, "ağustos": 8, "eylul": 9, "eylül": 9, "ekim": 10, "kasim": 11,
       "kasım": 11, "aralik": 12, "aralık": 12}


def yil_ay(s: str) -> tuple[int, int]:
    """Metin ya da adresten (yıl, ay); sıralama için. Bulunamazsa (0, 0)."""
    t = kucuk(s)
    y = re.search(r"(?<!\d)(20\d\d|19\d\d)(?!\d)", t)
    a = next((n for ad, n in _AY.items() if ad in t), 0)
    return (int(y.group(1)) if y else 0, a)


# SATIR_OZET'in kaçırdığı tablo satırı: tarihi bozuk ("11.12.226 112 Resmi...", "14-.03.2022 28 ...") ya da
# konusu tarihle başlayan ("07.03.2014 46 13.12.2013 tasdik tarihli..."). Konu içindeki sayılarla karışmasın
# diye yalnızca biten cümlenin ardında aranır ve numaranın bir önceki kararı izlemesi beklenir.
_GEVSEK_SATIR = re.compile(r"(?<=[.|])\s+(?P<tarih>\d{1,2}[.,:/\- ]{1,3}\d{2,3}[.,:/\- ]{1,3}\d{2,4})(?!\d)"
                           r"[^\w.]{1,4}(?:[oO]\s?)?(?P<no>[\dlI|]{1,4})\s+(?=\S)")


def karisan_satirlari_ayir(parcalar: list[Karar]) -> list[Karar]:
    """Özet tablosunda bir önceki kararın metnine yapışmış satırları ayrı karar yapar."""
    numaralar = {p.karar_no for p in parcalar}
    sonuc = []
    for p in parcalar:
        sonuc.append(p)
        if p.karar_no is None or "#" not in p.kaynak_id:
            continue
        taban = p.kaynak_id.rsplit("#", 1)[0]
        while True:
            son = sonuc[-1]
            m = next((m for m in _GEVSEK_SATIR.finditer(son.metin)
                      if m.group("no").translate(_OCR_RAKAM) == str(son.karar_no + 1)), None)
            if not m or son.karar_no + 1 in numaralar:
                break
            no = son.karar_no + 1
            metin = son.metin[m.end():].strip()
            son.metin = son.metin[:m.start()].strip()
            sonuc.append(replace(son, kaynak_id=f"{taban}#{no}", karar_no=no, metin=metin,
                                 tarih=tarih_cevir(m.group("tarih")) or son.tarih, ham=dict(son.ham)))
            numaralar.add(no)
    return sonuc


class TopluPdfAdaptor(Adaptor):
    """Alt sınıflar `pdfler()` ile (adres, başlık) çiftleri döndürür, yeniden eskiye."""

    yeniden_eskiye = True
    toplu = True
    DESEN = BASLIK_KARAR_NO
    OZET = False

    def pdfler(self) -> list[tuple[str, str]]:
        raise NotImplementedError

    def kararlari_listele(self) -> Iterator[Karar]:
        for url, ad in self.pdfler():
            ya = yil_ay(ad + " " + url)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad,
                        belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
                        ham={"belge": ad, "yil": ya[0] or None, "ay": ya[1] or None, "ozet_mi": self.OZET})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        parcalar = bol_kararlar(karar, metin, self.DESEN)
        for p in parcalar:
            if p is karar:
                continue
            if self.OZET:
                # Özet satırı: tarih ve numaradan sonrası kararın konusu
                p.metin = re.sub(self.DESEN, "", p.metin, count=1, flags=re.I | re.M).strip()
            else:
                p.baslik = f"{p.ham.get('yil') or ''} {karar.baslik} karar {p.karar_no}".strip()
        if self.OZET and parcalar[0] is not karar:
            if self.DESEN == SATIR_OZET:
                parcalar = karisan_satirlari_ayir(parcalar)
            for p in parcalar:
                p.konu = p.baslik = bosluk(p.metin)[:300]
        return parcalar


class SisliAdaptor(TopluPdfAdaptor):
    TABAN = "https://www.sisli.bel.tr"
    DESEN = SATIR_OZET
    OZET = True

    # 1: Karar Özetleri (Mart 2025'e kadar). 5: "Meclis Sıfatlı Encümen Karar Özetleri": Mart 2025'ten
    # beri meclisin yerine encümen karar veriyor ve aylık özetler yalnız bu kategoride (taranmış PDF).
    KATEGORILER = (1, 5)

    def pdfler(self):
        sonuc = []
        for kategori in self.KATEGORILER:
            sayfa = 1
            while sayfa < 100:
                s = self.getir_metin(f"{self.TABAN}/kurumsal/meclis-kararlari?page={sayfa}&categoryId={kategori}")
                yeni = [x for x in baglantilar(s, self.TABAN, r"/Content/council-resolution/[^\"']+\.pdf")
                        if x not in sonuc]
                if not yeni:
                    break
                sonuc += yeni
                sayfa += 1
        return sorted(sonuc, key=lambda x: yil_ay(x[1]), reverse=True)


class BahcelievlerAdaptor(TopluPdfAdaptor):
    """Ay başına "karar özeti" sayfası: 2025'ten beri taranmış PDF (OCR katmanlı), öncesinde
    tablo sayfanın kendisinde. Karar sayısı "2026/61" (OCR'da "2026l6l"); tarih çoğu satırda
    önünde, PDF'te sayıdan önceki satırda ya da hiç yok (bir önceki satırın tarihi geçerli)."""
    TABAN = "https://www.bahcelievler.istanbul"
    _NO = r"(?P<yil>20[\dlI|]{2})[ \t]*[/l|][ \t]*(?P<no>[\dlI|]{1,4})"
    DESEN = (r"(?m)(?:(?P<tarih>\d{1,2}[./]\d{1,2}[./]\d{4})\s+|^[ \t]*(?=" + _NO.replace("?P<yil>", "").replace("?P<no>", "")
             + r"[ \t]*$))" + _NO + r"(?=\s)")
    OZET = True

    def pdfler(self):
        s = self.getir_metin(f"{self.TABAN}/meclis-kararlari")
        sayfalar = baglantilar(s, self.TABAN, r"/sayfa/[^\"']*(karar-ozet|karar-ozeti)")
        sayfalar.sort(key=lambda x: yil_ay(x[0]), reverse=True)
        sonuc = []
        for url, ad in sayfalar:
            sayfa = self.getir_metin(url)
            pdf = [a for a, _ in baglantilar(sayfa, self.TABAN, r"/upload/files/[^\"']+\.pdf")]
            tablolar = [t for t in re.findall(r"(?is)<table\b.*?</table>", sayfa) if re.search(r"20\d\d\s*/\s*\d", t)]
            if pdf or tablolar:
                sonuc += [(p, ad or url, None) for p in pdf] or [(url, ad or url, html_metin("\n".join(tablolar)))]
        return sonuc

    def kararlari_listele(self):
        for url, ad, metin in self.pdfler():
            ya = yil_ay(ad + " " + url)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad, metin=metin or "",
                        belgeler=[] if metin else [Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
                        ham={"belge": ad, "yil": ya[0] or None, "ay": ya[1] or None, "ozet_mi": True})

    def bol(self, karar, metin):
        # Tablo dışındaki "...tarih ve 2024/25 sayılı" anmaları satır başında olmadığından eşleşmez.
        parcalar = super().bol(karar, metin)
        son = None
        for p in parcalar:
            if p is karar:
                continue
            if p.tarih and p.tarih[:4] == str(p.ham.get("yil") or p.tarih[:4]):
                son = p.tarih
            else:
                p.tarih = son
        return parcalar


class KucukcekmeceAdaptor(TopluPdfAdaptor):
    TABAN = "https://kucukcekmece.istanbul"
    DESEN = SATIR_OZET
    OZET = True

    def pdfler(self):
        s = self.getir_metin(f"{self.TABAN}/icerikler/meclis-kararlari")
        yillar = baglantilar(s, self.TABAN, r"/icerikler/\d{4}-\d+$")
        yillar.sort(key=lambda x: x[0], reverse=True)
        sonuc = []
        for yurl, _ in yillar:
            aylar = baglantilar(self.getir_metin(yurl), self.TABAN, re.escape(yurl.split(self.TABAN)[1]) + r"/[^\"']+/\d+$")
            aylar.sort(key=lambda x: int(x[0].rsplit("/", 1)[1]), reverse=True)
            for aurl, ad in aylar:
                sayfa = self.getir_metin(aurl)
                pdf = [a for a, _ in baglantilar(sayfa, self.TABAN, r"/Content/dosya/\d+/[^\"']+\.pdf")
                       if "/" + aurl.rsplit("/", 1)[1] + "/" in a]
                if pdf:
                    sonuc += [(p, ad or aurl, None) for p in pdf]
                    continue
                # 2017: özet tablosu PDF'te değil, ay sayfasının kendisinde
                metin = html_metin(sayfa)
                i = metin.find("ALINAN KARARLAR")
                if i >= 0 and re.search(self.DESEN, metin[i:]):
                    sonuc.append((aurl, ad or aurl, metin[i:]))
        return sonuc

    def kararlari_listele(self):
        for url, ad, metin in self.pdfler():
            ya = yil_ay(ad + " " + url)
            yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=url, baslik=ad, metin=metin or "",
                        belgeler=[] if metin else [Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
                        ham={"belge": ad, "yil": ya[0] or None, "ay": ya[1] or None, "ozet_mi": True})


class SileAdaptor(TopluPdfAdaptor):
    SAYFA = "https://sile.bel.tr/tr/kurumsal/meclis-kararlari/"

    def pdfler(self):
        s = self.getir_metin(self.SAYFA)
        return sorted(baglantilar(s, self.SAYFA, r"/uploads/[^\"']+\.pdf"), key=lambda x: yil_ay(x[1]), reverse=True)


class UmraniyeAdaptor(TopluPdfAdaptor):
    SAYFA = "https://umraniye.bel.tr/kurumsal/meclis-kararlari/"

    def pdfler(self):
        s = self.getir_metin(self.SAYFA)

        def anahtar(x):
            m = re.search(r"/(\d{8})-", x[0])
            return m.group(1) if m else re.sub(r".*/uploads/(\d{4})/(\d{2})/.*", r"\1\g<2>00", x[0])
        return sorted(baglantilar(s, self.SAYFA, r"/wp-content/uploads/[^\"']+\.pdf"), key=anahtar, reverse=True)

    # 2008–2018 birleşim PDF'lerinde "KARAR NO" başlığı yok; her karar sayfası
    # "Sayfa: 1/2 09/08/2012 2012/88" diye başlar (çok sayfalı kararda aynı numara tekrar eder).
    SAYFA_BASLIGI = (r"Sayfa:\s*\d+\s*/\s*\d+\s+:?\s*(?P<tarih>\d{2}/\d{2}/\d{4})\s+:?\s*"
                     r"(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})\b")

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        parcalar = super().bol(karar, metin)
        if len(parcalar) == 1 and parcalar[0] is karar and re.search(self.SAYFA_BASLIGI, metin):
            parcalar = bol_kararlar(karar, metin, self.SAYFA_BASLIGI)
            for p in parcalar:
                p.baslik = f"{p.ham.get('yil') or ''} {karar.baslik} karar {p.karar_no}".strip()
        return parcalar

    def kararlari_listele(self):
        for k in super().kararlari_listele():
            m = re.search(r"/(\d{4})(\d{2})(\d{2})-", k.kaynak_id)
            if m:
                k.tarih = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            yield k


class SultanbeyliAdaptor(TopluPdfAdaptor):
    """Birleşim başına "Karar Özeti" (PDF ya da Word) ve eski tam metin karar PDF'leri.

    Özette her gündem maddesi "SIRA NO: 3" ile başlar; komisyona havale dışındaki
    kararların sonunda karar sayısı yazar: "(K:101)". Yalnız komisyona havale edilen
    maddeler alınmaz; konu, komisyon raporuyla karara bağlandığı gün gelir. Aynı birleşimin hem tam metin
    PDF'i hem özeti varsa yalnız özet okunur (taranmış PDF tek parça kalıyordu).
    """
    SAYFA = "https://www.sultanbeyli.bel.tr/meclis-kararlari/"
    _BELGE = re.compile(r"https?://www\.sultanbeyli\.bel\.tr/+wp-content/uploads/(\d{4})/(\d{2})/"
                        r"[^\"'<>&\s]+?\.(?:pdf|docx)", re.I)

    @staticmethod
    def _gun_ay(url: str) -> tuple[int, int] | None:
        ad = kucuk(url.rsplit("/", 1)[-1])
        m = re.match(r"0?(\d{1,2})[-_]+([a-zçğışöü]+)", ad)
        if not m:
            return None
        ay = next((n for k, n in _AY.items() if m.group(2).startswith(k)), 0)
        return (int(m.group(1)), ay) if ay else None

    def pdfler(self):
        s = self.getir_metin(self.SAYFA)
        gorulen, belgeler = set(), []
        for m in self._BELGE.finditer(s):
            url = m.group(0).replace("bel.tr//", "bel.tr/")
            if url not in gorulen:
                gorulen.add(url)
                belgeler.append((url, (m.group(1), m.group(2))))
        ozet = [(u, k) for u, k in belgeler if re.search(r"zet", u, re.I)]
        ozetli = {(k[0], self._gun_ay(u)) for u, k in ozet}
        tam = [(u, k) for u, k in belgeler
               if not re.search(r"ndem|zet|ilan", u, re.I) and (k[0], self._gun_ay(u)) not in ozetli]
        sonuc = [(u, u.rsplit("/", 1)[-1]) for u, k in sorted(ozet + tam, key=lambda x: x[1], reverse=True)]
        return sonuc

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        if not re.search(r"SIRA\s*NO\s*:", metin, re.I):
            return super().bol(karar, metin)
        b = re.search(r"(\d{1,2}[./]\d{1,2}[./]\d{4})\s*TAR[İI]HL[İI]\s+TOPLANTI", metin, re.I)
        tarih = tarih_cevir(b.group(1)) if b else karar.tarih
        parcalar = []
        maddeler = re.split(r"SIRA\s*NO\s*:\s*(\d{1,3})", metin, flags=re.I)
        for i in range(1, len(maddeler) - 1, 2):
            sira, govde = int(maddeler[i]), maddeler[i + 1].strip()
            if not govde:
                continue
            k = re.search(r"\(\s*K\s*[:.]\s*(\d{1,4})\s*\)", govde)
            if not k and re.search(r"havalesine", govde, re.I):
                continue  # yalnız komisyona havale: asıl karar, rapor görüşülünce (K:..) çıkar
            konu = re.search(r"[“\"]\s*(.+?)\s*[”\"]\s*(?:konulu|konu)", govde, re.S | re.I)
            baslik = bosluk(konu.group(1)).rstrip(" .") if konu else bosluk(govde)[:200]
            parcalar.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#sira{sira}", tarih=tarih,
                                    karar_no=int(k.group(1)) if k else None, baslik=baslik, konu=baslik,
                                    metin=bosluk(govde), ham={**karar.ham, "sira_no": sira}))
        return parcalar
