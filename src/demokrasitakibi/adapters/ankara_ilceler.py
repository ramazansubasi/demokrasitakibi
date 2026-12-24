"""Ankara'nın kendi sitesini kullanan ilçeleri (24.12.2026'da incelendi).

Çoğu ay ya da yıl başına tek belge yayımlar; belge, her kararın kendi başlığından (`BAS`) bölünür:

- Etimesgut: 2006'dan beri ay başına PDF. Akyurt: 2019–2024 yıllık, sonrası aylık. Çankaya: 2024'ten beri
  aylık, çoğu taranmış. Pursaklar: 2019–2025 yıllık, 2026 aylık, taranmış. Yenimahalle: 2022'den beri aylık,
  taranmış, karar başlığında tarih yok (metindeki "01.12.2022 tarihli birleşiminde"den okunur).
- Mamak: karar başına PDF, listede özet, sayı, tarih. Çubuk: e-belediye arama servisi, karar başına PDF
  (2010 – Haziran 2012 ile 2018'den bugüne; arası serviste yok).
- Yalnız karar özeti yayımlayanlar: Nallıhan, Gölbaşı (aylık PDF), Keçiören (aylık HTML sayfası).
- Bala: ay başına Word, kararların birer satırlık özeti (dokuz ay, 2022–2023).
- Çamlıdere: karar başına tarih, sayı, başlık; bağlı PDF'lerin tümü 404, karar metni başlıktan ibaret kalır.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
from collections import Counter
from dataclasses import replace
from datetime import date
from typing import Iterator

from ..metin import bosluk, kucuk, tarih_bul, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor
from .ortak import baglantilar, bol_belgeler, html_metin, konu_cikar
from .ozet_pdf import yil_ay

TARIH = r"\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4}"


def _tarih(s: str | None) -> str | None:
    return tarih_cevir(re.sub(r"\s", "", s)) if s else None


def _duz(s: str) -> str:
    return bosluk(html.unescape(re.sub(r"<[^>]+>", " ", s)))


class BelgeAdaptor(Adaptor):
    """Bir belgede birçok karar. Alt sınıf `belgeler()` ile (adres, başlık, "YYYY-AA" ya da "YYYY") verir."""

    toplu = True
    yeniden_eskiye = False
    BAS = NO = ""
    KONU: str | None = None
    UZAKLIK = 500

    def belgeler(self) -> Iterator[tuple[str, str, str]]:
        raise NotImplementedError

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen: set[str] = set()
        for adres, baslik, ay in self.belgeler():
            if adres in gorulen:
                continue
            gorulen.add(adres)
            yield Karar(belediye=self.belediye, kaynak_id=adres, baslik=baslik, kaynak_url=adres,
                        belgeler=[Belge(url=adres, dosya_adi=baslik)], ham={"belge": baslik, "ay": ay})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ps = bol_belgeler(karar, metin, self.NO, self.BAS, uzaklik=self.UZAKLIK)
        for p in ps:
            p.konu = p.baslik = self.konu(p.metin)
        return ps

    def konu(self, metin: str) -> str:
        m = re.search(self.KONU, metin[:4000]) if self.KONU else None
        return bosluk(m.group(1))[:400] if m else ""


# "vb.", "Dr." gibi kısaltmaların noktası cümle sonu değildir
_KISALTMA_DEGIL = "".join(rf"(?<!\b{x})" for x in "vb vs Dr Av Sn No Doç Prof Mah Cad Sok Ltd Şti San Tic Yrd".split())


class EtimesgutAdaptor(BelgeAdaptor):
    BAS = r"ETİMESGUT\s+BELEDİYE(?:Sİ)?\s+(?:BELEDİYE\s+)?(?:BAŞKANLIĞI|MECLİSİ?)(?!\w)\s*(?:MECLİS\s+KARARI)?"
    NO = r"Karar\s*(?:No|Nu\w*|Sayısı)\s*[:.;]*\s*(?:(?P<yil>\d{4})\s*/\s*)?(?P<no>\d{1,3})\b"

    def belgeler(self):
        taban = "https://www.etimesgut.bel.tr/"
        for sayfa in range(1, 100):
            bs = baglantilar(self.getir_metin(f"{taban}meclis-kararlari/{sayfa}"), taban,
                             r"(?i)storage/app/media.*\.(?:pdf|docx?|rar|zip)$")
            if not bs:
                return
            for adres, ad in bs:
                yil = re.findall(r"20[012]\d", urllib.parse.unquote(adres).rsplit("media", 1)[-1])
                ay = yil_ay(ad)[1] or yil_ay(urllib.parse.unquote(adres.rsplit("/", 1)[-1]))[1]
                yield adres, ad, (yil[0] + (f"-{ay:02d}" if ay else "")) if yil else ""

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ps = super().bol(replace(karar, tarih=None), metin)
        for p in ps:
            # 2009'a kadar başlıkta tarih yok; karar "oybirliği ile karar verildi. 04/01/2008" diye biter
            t = re.search(r"Karar\s*Tarihi\s*[:.]?\s*(" + TARIH + ")", p.metin[:600], re.I) \
                or re.search(r"verildi\w*\s*[.,]?\s*(" + TARIH + ")", p.metin, re.I)
            p.tarih = ayin_gunu(_tarih(t.group(1)) if t else None, p.ham["ay"], p.metin)
            p.konu = p.baslik = self._konu(p.metin)
        return ps

    @staticmethod
    def _konu(metin: str) -> str:
        """Belgede ayrı bir konu satırı yok: ilk paragrafın okunduğu yere kadarı."""
        m = re.search(r"(?s)K\s*A\s*R\s*A\s*R\s*[-–—]*\s*\n(.+)", metin)
        g = bosluk(m.group(1) if m else metin)
        m = re.match(r"(.{30,600}?)(?:,?\s*(?:Belediye(?:miz)?\s+Meclisi\S*\s+)?" + TARIH + r"\s*tarihli|\s+okundu\b|(?<=[a-zçğıöşü’”\"])" + _KISALTMA_DEGIL + r"\.\s)", g)
        return (m.group(1) if m else g[:300])[:400]


def ayin_gunu(t: str | None, ay: str | None, metin: str) -> str | None:
    """Okunan tarihi belgenin ayıyla (`ay`: "2008-01" ya da "2008") denetler; ay tutuyor yıl tutmuyorsa yılı
    düzeltir (ocakta eski yıl yazılması), hiç tutmuyorsa metnin sonundan o aya ait bir tarih arar."""
    if not ay or t and t.startswith(ay):
        return t
    if t and len(ay) == 7 and t[5:7] == ay[5:]:
        return ay[:4] + t[4:]
    uyan = [x for y in re.findall(TARIH, metin) if (x := _tarih(y)) and x.startswith(ay)]
    return uyan[-1] if uyan else t


class AkyurtAdaptor(BelgeAdaptor):
    BAS = r"ANKARA\s+İLİ\s+AKYURT\s+İLÇESİ"
    NO = r"Karar\s*(?:No|Sayısı)\s*[:.;]*\s*(?:(?P<yil>\d{4})\s*/\s*)?(?P<no>\d{1,3})\b"
    KONU = r"(?is)Karar\s*Konusu\s*:?\s*(.+?)\n\s*(?:MECLİSİ\s+TEŞKİL|\d\.\s*BAŞKAN|BAŞKAN|ÜYELER)"

    def belgeler(self):
        for yil in range(date.today().year, 2018, -1):
            u = f"https://www.akyurt.bel.tr/karar/{yil}-yili-meclis-kararlari"
            for adres, ad in baglantilar(self.getir_metin(u), u, r"(?i)uploads/files/.*\.(?:pdf|docx?|rar|zip)$"):
                yield adres, ad, str(yil)


def cankaya_metni(veri: bytes) -> str:
    """Çankaya'nın taranmış sayfalarında tarih ve karar no sağ üstteki kutuda, "sayfa / toplam" altta ortadadır;
    bütün sayfa birden okununca kutu logo ve başlıkla karışıp kayboluyor. Üçü ayrıca okunup sayfanın başına yazılır."""
    import pymupdf

    from .. import metin as M
    if veri[:4] != b"%PDF":
        return M.pdf_metni(veri)
    sayfalar = []
    with pymupdf.open(stream=veri, filetype="pdf") as d:
        for s in d:
            t = s.get_text()
            if (len(t.strip()) < 30 or M.bozuk_katman(t)) and s.get_images() and M.ocr_var():
                def oku(x0, y0, x1, y1, dpi, yalniz=""):
                    r = pymupdf.Rect(s.rect.width * x0, s.rect.height * y0, s.rect.width * x1, s.rect.height * y1)
                    g = s.get_pixmap(dpi=dpi, colorspace="gray", clip=r).tobytes("png")
                    return " ".join((M.goruntu_ocr(g, yalniz=yalniz) if yalniz else M.goruntu_ocr(g)).split())
                kutu = [oku(.74, .035, .955, .175, 300), oku(.80, .062, .985, .112, 400, RAKAM),
                        oku(.80, .03, .985, .066, 400, RAKAM), oku(.42, .955, .68, 1, 300, RAKAM)]
                t = KUTU + "\n".join(kutu) + "\n" + KUTU_SONU + M.sayfa_ocr(s)
            sayfalar.append(t)
    return "\n\f".join(sayfalar)


RAKAM = "0123456789.-/"
KUTU, KUTU_SONU = "[[KUTU]]\n", "[[KUTU SONU]]\n"


def sirali_sec(adaylar: list[dict[int, float]], kesin_artan: bool = True) -> list[int | None]:
    """Her öğe için {değer: puan}; değerlerin sırayla arttığı, toplam puanı en yüksek seçimi bulur.

    Taramadan okunan karar numaraları içindir: "4854, 4805, 487" → 484, 485, 487. Sıraya hiç uymayan öğe
    None kalır. Aynı puanda aradaki boşluğu küçük olan seçim yeğlenir."""
    en_iyi: list[tuple[float, int, int, int | None]] = []   # (puan, öğe, değer, önceki)
    for i, ad in enumerate(adaylar):
        for v, puan in ad.items():
            once, onceki = 0.0, None
            for j, (p, k, w, _) in enumerate(en_iyi):
                if k < i and (w < v or not kesin_artan and w == v):
                    aday = p - min(0.05 * max(v - w - (i - k), 0), 1.0)
                    if aday > once:
                        once, onceki = aday, j
            en_iyi.append((once + puan, i, v, onceki))
    secim: list[int | None] = [None] * len(adaylar)
    j = max(range(len(en_iyi)), key=lambda n: en_iyi[n][0], default=None)
    while j is not None:
        _, i, v, j = en_iyi[j]
        secim[i] = v
    return secim


def _no_adaylari(okunan: list[str], sinir: int = 999) -> dict[int, float]:
    """Okunan rakamlardan olası karar numaraları: aynen 3 puan, fazladan bir rakam okunmuşsa 1,5 puan."""
    puan: Counter = Counter()
    for r in okunan:
        puan[int(r)] += 3
        for v in {r[:i] + r[i + 1:] for i in range(len(r))} if len(r) > 1 else ():
            puan[int(v)] += 1.5 if len(r) > 3 else 0.2
    return {v: p for v, p in puan.items() if 0 < v <= sinir}


class CankayaAdaptor(BelgeAdaptor):
    belge_metni = staticmethod(cankaya_metni)
    KONU = r"(?s)\bK[OU][NM][UÜ]\s*(?:\w\s*)?[:;.»-]+\s*(.+?)(?=\n\s*(?:Konu\s+üzerinde|İNCELEME|TEKLİF|GEREĞİ|KARAR|SONUÇ|RAPOR|ÖNERGE|\S+\s+üzerinde)|\n\s*\n|$)"

    def belgeler(self):
        u = "https://www.cankaya.bel.tr/arsivler/meclis-kararlari"
        for satir in re.findall(r"(?s)<tr.*?</tr>", self.getir_metin(u)):
            ad = re.sub(r"İndir|Görüntüle", "", _duz(satir)).strip()
            for adres, _ in baglantilar(satir, u, r"(?i)\.(?:pdf|docx?)$")[:1]:
                yil, ay = yil_ay(ad)
                yield adres, ad, f"{yil}-{ay:02d}"

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ay = karar.ham["ay"]
        if not ay.startswith("20"):   # adında ay olmayan tek karar ("Belediye Başkan Vekili Seçimi Kararı")
            no = re.search(r"Karar\s+Numarası\s*20\d\d\s*-\s*(\d{1,4})\b", metin)
            return [replace(karar, karar_no=int(no.group(1)) if no else None, tarih=tarih_bul(metin),
                            metin=metin.replace("\f", ""), konu=karar.baslik)]
        parcalar: list[dict] = []
        for sayfa in metin.split("\f"):
            if not sayfa.strip():
                continue
            kutu = sayfa.split(KUTU_SONU)[0].splitlines()[1:] if KUTU in sayfa else []
            govde = sayfa.split(KUTU_SONU)[-1].strip()
            bas = "\n".join(kutu[:3]) if kutu else sayfa[:700]
            nolar = [m for m in re.findall(r"\b\d{1,4}\s*[-–—]\s*(\d{1,4})\b(?!\s*[./]\s*\d)", bas)]
            nolar += re.findall(r"\b" + ay[:4] + r"\s*\.?\s*(\d{2,4})\b(?!\s*[./]\s*\d)", bas) if not nolar else []
            gunler = [int(g) for g, a in re.findall(r"\b(\d\d)\s*[.,]\s*(\d\d)\s*[.,]?\s*\d", bas)
                      if a == ay[5:] and 0 < int(g) < 32]
            # Kararın kendi cümlesi: "Belediye Meclisimizin Mart dönemi 02.03.2026 tarihli birleşiminde"
            gunler += [int(t[8:]) for x in re.findall(r"(?:dönemi|KARAR\W[^\n]*)\s*(" + TARIH + r")\s*tarihli", govde)
                       if (t := _tarih(x)) and t.startswith(ay)]
            gunler += [int(t[8:]) for x in re.findall(r"MECL[İI]S[İI]\W{0,4}(" + TARIH + ")", govde[:300])
                       if not gunler and (t := _tarih(x)) and t.startswith(ay)]
            sayfa_no = re.search(r"(?<!\d)(\d{1,2})\s*/\s*\d", kutu[3]) if len(kutu) > 3 else None
            sayfa_no = sayfa_no or re.search(r"(?m)^\W*(\d{1,2})\s*/\s*\d{1,2}\W*$", govde[-40:])
            yeni_konu = re.search(r"(?m)^\W*K[OU][NM][UÜ]\s*\S?\s*[:;.»-]", govde[:900])
            onceki = parcalar[-1] if parcalar else None
            yeni = int(sayfa_no.group(1)) == 1 if sayfa_no else bool(yeni_konu) \
                or bool(nolar and onceki and onceki["no"] and not set(nolar) & set(onceki["no"]))
            if onceki and not yeni:
                onceki["metin"] += "\n" + govde
                onceki["no"] += nolar
                onceki["gun"] += gunler
            else:
                parcalar.append({"no": nolar, "gun": gunler, "metin": govde})
        nolar = sirali_sec([_no_adaylari(p["no"]) for p in parcalar])
        # Ne numarası ne konusu ne de "... tarihli birleşiminde" cümlesi olan parça, sayfa no'su okunamamış
        # devam sayfasıdır (yönetmelik, ücret tarifesi): önceki karara eklenir
        for i in range(len(parcalar) - 1, 0, -1):
            p = parcalar[i]
            if nolar[i] is None and not re.search(self.KONU, p["metin"][:900]) \
                    and not re.search(r"(?i)birle\w{0,4}iminde", p["metin"][:2500]):
                parcalar[i - 1]["metin"] += "\n" + p["metin"]
                parcalar[i - 1]["gun"] += p["gun"]
                del parcalar[i], nolar[i]
        gunler = sirali_sec([dict(Counter(p["gun"])) for p in parcalar], kesin_artan=False)
        sonuc = []
        for i, p in enumerate(parcalar):
            # Okunamayan numarayı ve günü iki yanındaki kararlar belirliyorsa oradan alınır
            if nolar[i] is None and 0 < i < len(parcalar) - 1 and nolar[i - 1] and nolar[i + 1] == nolar[i - 1] + 2:
                nolar[i] = nolar[i - 1] + 1
            if gunler[i] is None and i and (i == len(parcalar) - 1 or gunler[i + 1] in (gunler[i - 1], None)):
                gunler[i] = gunler[i - 1]
            konu = self.konu(p["metin"])
            if len(konu) < 12:
                konu = konu_cikar(p["metin"])
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{nolar[i] or f'sıra {i + 1}'}", karar_no=nolar[i],
                                 tarih=f"{ay}-{gunler[i]:02d}" if gunler[i] else None, metin=p["metin"], konu=konu,
                                 baslik=konu, ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc


class PursaklarAdaptor(BelgeAdaptor):
    """Karar başına antet, "Karar No :146", "Karar Tarihi: 04.08.2020", "Kararın Özü: ...". Çok sayfalı kararda
    antet her sayfada yinelenir, numara ve tarih yalnız ilk sayfadadır; o iki satır yeni kararın başıdır."""

    # Numara logoya bitişik: "(o: 068", ":0ll1", "5 15" (ilk rakam logodan), kimi belgede alt satırda, kimi hiç okunmuyor.
    # Tarihin önüne logo lekesi düşebiliyor: "i Karar Tarihi", "© Karar Tarihi", "- Karar Tarihi"
    BAS = r"^.{0,12}\bKarar\s*N[o0](?P<no>[^\n]{0,15}?(?:\s*\n\s*:[^\n]{0,10})?)\s*(?:(?<=\s)[^\d\s]{1,2}\s+)?Karar\s*Tar[iı]h[iı]?(?P<tarih>.{0,25})"
    ANTET = r"(?:\n[^\n]{0,40}(?:T\.C\.?|PURSAKLAR|BELEDİYESİ|MECLİSİ|MECLİS KARAR KA[ĞG]IDI|\d{4})\W*)+$"
    KONU = r"(?is)Karar[ıi]n\s*Özü\s*[:;.]?\s*(.+?)\n\s*KARAR\b"

    def belgeler(self):
        taban = "https://www.pursaklar.bel.tr/"
        for adres, ad in baglantilar(self.getir_metin(taban + "kurumsal/meclis"), taban, r"(?i)/data/.*Kararlar"):
            yil, ay = yil_ay(ad)
            yield adres, ad, f"{yil}-{ay:02d}" if ay else str(yil)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        baslar = list(re.finditer(self.BAS, metin, re.I | re.M))
        nolar = sirali_sec([self._no_adayi(m.group("no")) for m in baslar])
        sonuc: list[Karar] = []
        for i, m in enumerate(baslar):
            if nolar[i] is None and 0 < i < len(baslar) - 1 and nolar[i - 1] and nolar[i + 1] == nolar[i - 1] + 2:
                nolar[i] = nolar[i - 1] + 1
            if nolar[i] is None and (n := re.fullmatch(r"\W*[^\W\d]?\W*(\d{2,3})\W*", m.group("no"))):
                nolar[i] = int(n.group(1))   # taramada sayfalar yer değiştirmiş ya da yinelenmiş: sıraya uymaz ama okunaklı
            parca = metin[m.start():baslar[i + 1].start() if i + 1 < len(baslar) else len(metin)]
            parca = re.sub(self.ANTET, "", parca.rstrip()).strip()
            konu = self.konu(parca) or konu_cikar(parca)
            t = re.search(TARIH, m.group("tarih"))
            kid = f"{karar.kaynak_id}#{nolar[i] or f'sıra {i + 1}'}"
            if any(x.kaynak_id == kid for x in sonuc):
                kid += "-2"
            sonuc.append(replace(karar, kaynak_id=kid, karar_no=nolar[i],
                                 tarih=ayin_gunu(_tarih(t.group(0)) if t else None, karar.ham["ay"], ""),
                                 metin=parca, konu=konu, baslik=konu,
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc

    @staticmethod
    def _no_adayi(s: str) -> dict[int, float]:
        r = re.findall(r"[\dlIO|]+", re.sub(r"^\W*o\b", "", s.strip()))
        if not r:
            return {}
        n = r[-1].translate(str.maketrans("lIO|", "1101"))
        puan = _no_adaylari([n[-4:]])
        return puan


class YenimahalleAdaptor(BelgeAdaptor):
    # Antet mührün üstüne geldiğinden sık sık okunamıyor: tek başına "Karar No: 382" satırı da yeni karardır
    BAS = (r"^.*MAHALLE\s+BELEDİYE(?:Sİ)?\s+MECLİSİ.*$(?:(?:\n.*){0,8}?\n\s*Karar\s*N[o0]\s*[:.;]?\s*[\dlIOo|]{1,4}\b)?"
           r"|^\s*Karar\s*N[o0]\s*[:.;]\s*\d{1,4}\s*$")
    NO = r"Karar\s*N[o0]\s*[:.;]?\s*(?P<no>[\dlIOo|]{1,4})\b"
    SERVIS = "https://yenimahalle-web-api.alsft.com/api/Portal/GetMeclisKararlari/{}"

    def belgeler(self):
        for yil in range(date.today().year, 2021, -1):
            liste = json.loads(self.getir_metin(self.SERVIS.format(yil)))["content"]["meclisList"]
            for k in sorted(liste, key=lambda k: k["month"], reverse=True):
                yield k["fileUrl"], f"{k['year']} {k['month']:02d}", f"{k['year']}-{k['month']:02d}"

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ps = super().bol(replace(karar, tarih=None), metin)
        ay = karar.ham["ay"]
        for p in ps:
            # Metinde anılan tarihler arasında bu birleşiminki: ayı tutan ve "birleşim" ile anılan
            gunler = [_tarih(x) for x in re.findall("(" + TARIH + r")\s*tarihli\s*(?:\w+\s*){0,4}(?:birleşim|toplantı)", p.metin, re.I)]
            tutan = [t for t in gunler if t and t[:7] == ay]
            hepsi = [t for x in re.findall(TARIH, p.metin) if (t := _tarih(x)) and t[:7] == ay]
            p.ham["tarih_kaynagi"] = "metin" if tutan else "ay" if hepsi else None
            # "03.01.2023 tarihli birleşim", mart belgesinde: gün ile ay yer değiştirmiş (01.03.2023)
            ters = [f"{t[:4]}-{t[8:]}-{t[5:7]}" for t in gunler if t and f"{t[:4]}-{t[8:]}" == ay]
            p.tarih = tutan[-1] if tutan else max(hepsi) if hepsi else ters[-1] if ters \
                else f"{ay}-{gunler[-1][8:]}" if gunler and gunler[-1] else None   # önceki ayın adı kalmış
        # Kararlar tarih sırasıyla numaralanır: tarihi okunamayan karar, iki yanındaki aynı günse o gündür
        for i, p in enumerate(ps):
            if p.tarih is None:
                once = next((x.tarih for x in reversed(ps[:i]) if x.tarih), None)
                sonra = next((x.tarih for x in ps[i + 1:] if x.tarih), None)
                if once and (once == sonra or sonra is None):
                    p.tarih, p.ham["tarih_kaynagi"] = once, "komşu kararlar"
        return ps

    def konu(self, metin: str) -> str:
        """Belgede konu satırı yok: önergenin konusu, o yoksa rapor ya da yazının bağlandığı son cümle."""
        g = bosluk(re.sub(r"(?s)^.*?K\s*A\s*R\s*A\s*R\s*-", "", metin, count=1)) or bosluk(metin)
        m = re.search(r"havale edilen\s*,?\s*[“\"]?(.{15,500}?)\s*,?\s*(?:hususunda(?:ki)?|konusunda(?:ki)?|(?<=ilişkin))?\s*"
                      r"(?:yazılı\s+)?önerge", g)
        if m:
            k = m.group(1)
        else:
            m = re.search(r"\s*(?:(?:nin|nın|nun|nün)?\s*oy ?(?:birliği|çokluğu) ile kabulün[ea]\s*)?,?\s*(?:ilişkin|dair)\s*,?\s*"
                          r"(?:\w+\s+){1,10}Komisyon", g) \
                or re.search(r"\s(?:için|hususun[au]\s+dair)[^;]{0,220}?Başkanlık yazısı", g)
            if not m:   # bağlandığı cümle okunamadı: gövdenin başı
                return konu_cikar(re.split(r"Konu üzerinde yapılan|\w+ oylamaya sunuldu|Kabulün[ea] ", g)[0] or g)
            k = g[:m.start()]
            # son cümle; "18. maddesi" gibi sıra sayıları cümle sonu değildir
            k = re.split(r"(?<=[a-zçğıöşü”\")])\s*[.;]\s+(?=[A-ZÇĞİÖŞÜ\d“\"])", k)[-1]
            k = re.sub(r"^.{0,300}?madde(?:si|leri)(?:nin)?\s*(?:\(?\w\)?\s*(?:bendi|fıkrası)\s*)?(?:gereği(?:nce)?|uyarınca|hükmü\w*)\s*[;,]?\s*", "", k) or k
        return bosluk(k).strip(" ,;.“”\"-")[:400]


class OzetTablosuAdaptor(BelgeAdaptor):
    """Nallıhan: "01/12/2026 / 97 / Yapılan görüşmeler sonucunda; ..." satırları."""

    _SATIR = re.compile(r"(?m)^\s*(" + TARIH + r")\s*\n?\s*(\d{1,3})\s*\n?\s*(?=Yapılan|[A-ZÇĞİÖŞÜ0-9“\"'’(])")

    def belgeler(self):
        u = "https://www.nallihan.bel.tr/belediye/meclis-kararlari"
        for satir in re.findall(r"(?s)<tr.*?</tr>", self.getir_metin(u)):
            h = [_duz(x) for x in re.findall(r"(?s)<td.*?</td>", satir)]
            for adres, _ in baglantilar(satir, u, r"(?i)\.pdf$")[:1]:
                yil, ay = yil_ay(h[1])
                yield adres, h[1], f"{yil}-{ay:02d}"

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        bas, sonuc = list(self._SATIR.finditer(metin)), []
        for i, m in enumerate(bas):
            govde = metin[m.end():bas[i + 1].start() if i + 1 < len(bas) else len(metin)].strip()
            govde = re.sub(r"(?<=[.!])\s+\d{1,2}$", "", govde)   # sayfa numarası
            oz = re.sub(r"^Yapılan görüşmeler\w*\s*sonucunda\s*[;:,]?\s*", "", bosluk(govde))
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{m.group(2)}", karar_no=int(m.group(2)),
                                 tarih=_tarih(m.group(1)), konu=oz[:300], baslik=oz[:300], metin=govde,
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc


class GolbasiAdaptor(BelgeAdaptor):
    """Aylık "kesinleşen karar özetleri": her madde "... içeren 01.12.2026 tarih ve 395 sayılı karar." diye biter.
    Aynı sayfadaki komisyon raporları ve gündemler alınmaz."""

    TABAN = "https://www.ankaragolbasi.bel.tr/"
    _SON = re.compile(r"(" + TARIH + r")\s*(?:tarih(?:li)?|gün(?:lü)?)?\s*(?:ve)?\s*(\d{1,4})\s*(?:sayılı|nolu|no\.?lu)\s*karar[ıi]?(?:d[ıi]r)?\b\s*\.?"
                      r"(?=\s*(?:\n|$|\d{1,3}\s*[.)-]))", re.I)

    def belgeler(self):
        gorulen: set[str] = set()
        for sayfa in range(1, 500):
            bs = [(a, ad) for a, ad in baglantilar(self.getir_metin(f"{self.TABAN}komisyon-kararlari?page={sayfa}"),
                                                   self.TABAN, r"/download/\d+") if a.split("-")[0] not in gorulen]
            if not bs:   # son sayfadan sonrası da dolu görünüyor
                return
            gorulen.update(a.split("-")[0] for a, _ in bs)
            for adres, ad in bs:
                if re.search(r"karar\w*\s+özet|özetler", kucuk(ad)):
                    yil, ay = yil_ay(ad)
                    yield adres, ad, f"{yil}-{ay:02d}"

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        sonuc, bas = [], 0
        for m in self._SON.finditer(metin):
            govde = re.sub(r"(?s)^.*?KARAR\s+ÖZETLER\w*", "", metin[bas:m.end()]).strip()
            bas = m.end()
            oz = re.sub(r"^\d{1,3}\s*[.)-]\s*", "", bosluk(govde))
            konu = bosluk(oz[:oz.rfind(m.group(1))]).rstrip(" *(") + " karar" if m.group(1) in oz else oz
            kid = f"{karar.kaynak_id}#{m.group(2)}"
            if any(s.kaynak_id == kid for s in sonuc):
                continue
            sonuc.append(replace(karar, kaynak_id=kid, karar_no=int(m.group(2)), tarih=_tarih(m.group(1)),
                                 konu=konu[:400], baslik=konu[:300], metin=oz,
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc


class KeciorenAdaptor(BelgeAdaptor):
    """Aylık HTML sayfası: "Karar 50 Tarih: 01.02.2023: <özet>"."""

    TABAN = "https://www.kecioren.bel.tr/"
    _BAS = re.compile(r"Karar\s*(?:No)?\s*[:.]?\s*(\d{1,4})\s*[-–,]?\s*Tarih\w*\s*[:.]?\s*(" + TARIH + r")\s*[:.;-]*\s*", re.I)
    # Sayfanın son kararına askı tutanağı, imzalar ve sitenin alt menüsü yapışıyor
    _SON = re.compile(r"\s*(?:İş\s?bu tutana[kğ]|(?:Rıza GÜDÜCÜ\b.{0,80})?Adres:\s*Cumhuriyet Cad).*", re.S)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.belge_metni = lambda veri: html_metin(veri.decode("utf-8", "replace"))

    def belgeler(self):
        for sayfa in range(1, 100):
            bs = baglantilar(self.getir_metin(f"{self.TABAN}meclis-karar-ozetleri.html?page={sayfa}"), self.TABAN,
                             r"-meclis-karar-ozeti\.html")
            if not bs:
                return
            for adres, ad in bs:
                yield adres, ad, ""

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        bas, sonuc = list(self._BAS.finditer(metin)), []
        for i, m in enumerate(bas):
            govde = bosluk(metin[m.end():bas[i + 1].start() if i + 1 < len(bas) else len(metin)])
            govde = self._SON.sub("", govde)
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{m.group(1)}", karar_no=int(m.group(1)),
                                 tarih=_tarih(m.group(2)), konu=govde[:300], baslik=govde[:300], metin=govde,
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc


class CamlidereAdaptor(Adaptor):
    TABAN = "https://www.camlidere.bel.tr"

    def kararlari_listele(self) -> Iterator[Karar]:
        u = self.TABAN + "/kurumsal/belgeler/meclis-kararlari"
        gorulen: Counter = Counter()
        for kutu in re.split(r'<div class="group grid ', self.getir_metin(u))[1:]:
            m = re.search(r'(?s)line-clamp-2">(.*?)</div>', kutu)
            yazi = _duz(kutu)
            no = re.search(r"\b(20\d\d)/(\d+)\b", yazi)
            if not m or not no:
                continue
            baslik, tarih = _duz(m.group(1)), _tarih(re.search(r"\d\d\.\d\d\.\d{4}", yazi).group())
            if tarih and tarih[:4] != no.group(1):   # yılı yanlış yazılmış ("04.04.2005", sayı 2025/30)
                tarih = no.group(1) + tarih[4:]
            kid = f"{no.group(1)}/{no.group(2)}"
            gorulen[kid] += 1
            if gorulen[kid] > 1:
                kid += f"-{gorulen[kid]}"
            yield Karar(belediye=self.belediye, kaynak_id=kid, baslik=baslik, konu=baslik, metin=baslik, tarih=tarih,
                        karar_no=int(no.group(2)), kaynak_url=u, ham={"belge_yok": True})


class MamakAdaptor(Adaptor):
    """Karar listesi servisten; aynı kararın birden çok dosyası (ekler) olabilir, `gundemId` ile birleşir."""

    TABAN = "https://www.mamak.bel.tr/gundem/"

    def _liste(self) -> list[dict]:
        from ..http import post
        yanit = json.loads(post(self.TABAN + "GetKararlar", b"{}", timeout=180, headers={
            "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}))
        return yanit["result"]["result"]

    def kararlari_listele(self) -> Iterator[Karar]:
        kararlar: dict[int, Karar] = {}
        for r in self._liste():
            belge = [Belge(url=f"{self.TABAN}DosyaDownload?guid={r['guid']}", dosya_adi="karar.pdf")] if r.get("guid") else []
            if r["gundemId"] in kararlar:
                kararlar[r["gundemId"]].belgeler += belge
                continue
            ozet = re.sub(r",?\s*Meclis Kararı\s*$", "", bosluk(r["kararOzet"] or ""))
            no = re.search(r"\d+", str(r["kararNo"] or ""))
            kararlar[r["gundemId"]] = Karar(
                belediye=self.belediye, kaynak_id=str(r["gundemId"]), baslik=ozet, konu=ozet,
                tarih=(r["kararTarihi"] or "")[:10] or None, karar_no=int(no.group()) if no else None,
                kaynak_url="https://www.mamak.bel.tr/gundem/kararlar", belgeler=belge, ham={"ozet": ozet})
        yield from sorted(kararlar.values(), key=lambda k: k.tarih or "", reverse=True)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        karar.metin = metin if len(metin.strip()) > 60 else karar.konu
        # Listedeki tarih kimi kararda bir gün önce ya da sonra; belgenin başındaki geçerli: "KARAR: 437  02.09.2020"
        m = re.search(r"(?m)^\s*KARAR\s*(?:NO)?\s*:\s*(\d{1,4})\s+(" + TARIH + ")", metin)
        if m and int(m.group(1)) == karar.karar_no and (t := _tarih(m.group(2))) and t[:4] == (karar.tarih or t)[:4]:
            karar.tarih = t
        return [karar]


class CubukAdaptor(Adaptor):
    """E-belediye arama servisi; uzun aralık yanıtı yarıda kestiği için üç aylık dilimlerle sorulur."""

    TABAN = "https://ebelediyem.cubuk.bel.tr/api/"
    yeniden_eskiye = True

    def _dilimler(self) -> Iterator[tuple[str, str]]:
        for yil in range(date.today().year, 2009, -1):
            for ilk, son in (("10-01", "12-31"), ("07-01", "09-30"), ("04-01", "06-30"), ("01-01", "03-31")):
                yield f"{yil}-{ilk}", f"{yil}-{son}"

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen: set[str] = set()
        for ilk, son in self._dilimler():
            yanit = json.loads(self.getir_metin(f"{self.TABAN}MeclisKararlariListe?ilkTarih={ilk}&sonTarih={son}&kararNo=&Icerik="))
            for r in sorted(yanit["data"] or [], key=lambda r: tarih_cevir(r["kararTarihi"]) or "", reverse=True):
                no = re.search(r"(\d+)\s*$", str(r["kararNumarasi"] or ""))
                tarih = tarih_cevir(r["kararTarihi"])
                dys = r.get("dysId") or ""
                kid = dys.replace("#", "-") or f"{tarih}/{r['kararNumarasi']}"
                if kid in gorulen:
                    continue
                gorulen.add(kid)
                konu = bosluk(r.get("konusu") or "") or bosluk(html_metin(r.get("ozet") or ""))[:300]
                yield Karar(belediye=self.belediye, kaynak_id=kid, tarih=tarih, karar_no=int(no.group(1)) if no else None,
                            baslik=konu, konu=konu, metin=html_metin(r.get("ozet") or ""),
                            ham={"ozet": bosluk(html_metin(r.get("ozet") or ""))},
                            kaynak_url="https://ebelediyem.cubuk.bel.tr/#/meclis-kararlari",
                            belgeler=[Belge(url=self.TABAN + "Dys/download?uuid=" + urllib.parse.quote(dys, safe="") + "&pdf=true",
                                            dosya_adi="karar.pdf")] if dys else [])

    @staticmethod
    def belge_getir(url: str) -> bytes:
        from ..http import post
        return post(url, b"", timeout=120)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        """Servisteki "konusu" çoğu zaman yalnız sınıftır ("BAYINDIRLIK ve İMAR KOMİSYONU RAPORU"); konu, özetten
        ya da belgedeki "ÖZÜ" satırından alınır. Tarih ve sayı da belgedekidir."""
        if len(metin.strip()) > 60:
            karar.metin = metin
        if t := re.search(r"KARAR\s*TAR[İI]H[İI]\s*:?\s*(" + TARIH + ")", metin, re.I):
            belgede = _tarih(t.group(1))
            karar.ham["servis_tarihi"] = karar.tarih
            # Yılı tutmayan tarih yazım hatasıdır (ocakta eski yıl)
            karar.tarih = belgede if belgede and karar.tarih and belgede[:4] == karar.tarih[:4] else karar.tarih
        n = re.search(r"KARAR\s*NOSU\s*:?\s*(?:20\d\d\s*/\s*)?(\d{1,3})\b", metin, re.I)
        if n and (karar.karar_no is None or karar.karar_no > 999):
            karar.karar_no = int(n.group(1))
        ozu = re.search(r"(?s)ÖZÜ\s*:\s*(.+?)\n\s*(?:-?\s*K\s*A\s*R\s*A\s*R|G[üÜ]ndem|GÜNDEM|$)", metin)
        konu = bosluk(karar.ham.get("ozet") or "") or (bosluk(ozu.group(1)) if ozu else "")
        if len(konu) > 15:
            karar.ham["sinif"] = karar.konu
            karar.konu = karar.baslik = konu[:400]
        if self._SINIF.search(karar.konu) and (acik := self._govdeden(metin)):
            karar.ham.setdefault("sinif", karar.konu)
            karar.konu = karar.baslik = f"{karar.konu.rstrip(' .:')}: {acik}"
        return [karar]

    # Tek başına bir şey anlatmayan konular: komisyon raporu, Başkanlık yazısı
    _SINIF = re.compile(r"^(?=.{0,75}$)(?:.*KOM[İI]SYONU?\s+RAPORU?|(?:BA[ŞS]KANLIK|M[ÜU]D[ÜU]RL[ÜU]K)\s+YAZISI|D[İI][ĞG]ER)\W*$", re.I)

    @staticmethod
    def _govdeden(metin: str) -> str:
        """Sınıf adından ibaret konuya eklenecek açıklama: ikinci "KARARIN KONUSU"/"ÖZÜ" satırı, yoksa ilk cümle."""
        bas = r"KARARIN\s+KONUSU\s*:|ÖZÜ\b\s*:?|G[üÜ]ndemin\s+\d+\s*\.?\s*Maddesi(?:ne\s+geçildi)?\s*[:.]?|-?\s*KARAR\s*-(?=\s)|-\s*KARAR\b|^\s*KARAR\s*$"
        for parca in re.split(rf"(?im){bas}", metin)[1:]:
            s = bosluk(parca)
            s = re.sub(r"^.{0,90}?KOM[İIiı]SYONU?\s+RAP(?:ORU?)?\b\s*:?\s*", "", s, flags=re.I)
            s = re.sub(r"^(?:G[üÜ]NDEM\s*DIŞI\s+)?(?:Başkanl[ıI]k|Müdürlük)\s+yaz[ıI]s[ıI]\s*:?\s*", "", s, flags=re.I)
            # "Belediye Meclisi'nde okunan ve … sayılı karar ile Komisyonumuza havale edilen, …"
            s = re.sub(r"^.{0,170}?(?:havale|sevk)\s*edilen\s*[;,]?\s*", "", s)
            s = re.sub(r"^(?:Sayın\s+Başkan\w*\W*)?(?:(?:ve\s+)?(?:Değerli|Sayın)\s+Meclis\s+Üye\w*\W*)", "", s, flags=re.I)
            s = re.sub(r"^.{0,150}?\bönerge\w*\s+(?:komisyon\w+\s+)?(?:görüşül|incelen|değerlendiril)\w+(?:\s+olup)?\W*", "", s)
            if re.match(r"[^a-zçğış]*KOM\b|[^a-zçğış]*KOM[İI]SYON[^a-zçğış]*$", s):
                continue
            # Cümle sonu; "5393 s." ya da "18/e." gibi kısaltmalar ve bir iki sözcükten ibaret girişler sayılmaz
            for cumle in re.split(r"(?<=[a-zçğıöşü]{3})[.;](?=\s|[A-ZÇĞİÖŞÜ]|\d)", s):
                cumle = re.sub(r"\s+(?:komisyon\w+\s+)?(?:görüşülmüş|incelenmiş|araştırılmış|değerlendirilmiş)(?:tir|tır)?(?:\s+olup)?\W*$",
                               "", cumle.strip(" -:.;,"), flags=re.I)
                if len(cumle) >= 25:
                    return cumle if len(cumle) <= 200 else cumle[:200].rsplit(" ", 1)[0].rstrip(" ,;") + "…"
        return ""


class BalaAdaptor(BelgeAdaptor):
    """Ay başına Word dosyasında kararların birer satırlık özeti; karar sayısı ve toplantı günü yazmıyor, yalnız ay
    biliniyor. Uzun özetler birkaç satıra bölünmüş olabilir: satır "kararı" ya da noktayla bitene kadar sürer."""

    def belgeler(self):
        taban = "https://www.bala.bel.tr/"
        for adres, ad in baglantilar(self.getir_metin(taban + "meclis-kararlari"), taban, r"(?i)KARAR-OZET.*\.docx?$"):
            yield adres, ad or urllib.parse.unquote(adres.rsplit("/", 1)[-1]), ""

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        m = re.search(r"BELEDİYESİNİN\s+(20\d\d)\s+MALİ\s+YILI\s+(\w+)\s+AYI", metin)
        if not m:
            return []
        yil, ay = int(m.group(1)), yil_ay(m.group(2))[1]
        govde = re.split(r"ÖZETLERİDİR\s*\.?", metin, maxsplit=1)[-1]
        govde = re.split(r"\n\s*(?:Yukarıda maddeler|Ahmet BURAN|Belediye Başkanı)", govde)[0]
        maddeler: list[str] = []
        acik = False
        for satir in govde.splitlines():
            s = bosluk(satir)
            if not s or re.match(r"GÜNDEM\s*:?$", s):
                continue
            yeni = re.match(r"\d{1,2}\s*[.)-]\s*(?=\D)", s)
            if yeni or not acik:
                maddeler.append(s[yeni.end():] if yeni else s)
            else:
                maddeler[-1] += " " + s
            acik = not re.search(r"(?:karar(?:ı|ları)|[.,])\s*[.,]*$", s)
        sonuc = []
        for i, s in enumerate(maddeler, 1):
            konu = s.strip(" .,")
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{i}", tarih=None, metin=s, konu=konu, baslik=konu,
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id, "tarih_bilinmiyor": True,
                                      "ay": f"{yil}-{ay:02d}"}))
        return sonuc
