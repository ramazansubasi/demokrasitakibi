"""Ankara'nın birçok ilçesinin kullandığı hazır site: `/mecliskararlari` sayfası.

Sayfadaki arama formu (yıl, ay, karar no, konu) boş gönderilince bütün kayıtlar tek sayfada gelir; form çerez
ve `_token` ister. Her kayıt "BAŞLIK - KARAR NO: 12 - TARİH:2026-12-01" başlıklı bir kutudur; içinde karar
metni ve/ya dosyalar (`/upload/mecliskararlari/...`) bulunur. Belediyeler alanları farklı doldurur:

- Kahramankazan, Elmadağ: ay başına RAR, içinde karar başına Word dosyası. Elmadağ'da sayfadaki tarih
  güvenilmez ("2009-5" kaydının tarihi 2013-02-01); tarih ve karar no belgeden okunur.
- Beypazarı: karar metni sayfada, dosya yok. 2018–2020'de girilen kayıtların tarihi siteye giriş tarihidir;
  asıl tarih metnin ilk satırındadır ("2016-03-01"), o da yoksa karar tarihi bilinmiyor sayılır.
- Kalecik: karar başına taranmış sayfa(lar).
- Polatlı: birleşim başına kayıt; form çalışmıyor (500), sayfalama (`?page=2`) kullanılır.
- Ayaş: ay başına Excel tablosu.
- Haymana: başka bir tema; bütün bağlantılar ilk sayfada, form gerekmez.
- Sincan: karar başına Word; Altındağ: ay başına toplantı tutanağı, sayfalama kullanılır.
"""
from __future__ import annotations

import html
import http.cookiejar
import re
import urllib.parse
import urllib.request
from dataclasses import replace
from datetime import date
from typing import Iterator

from ..metin import DOSYA_DESENI, bosluk, kucuk, tarih_bul, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor
from .ortak import bol_belgeler, html_metin, konu_cikar
from .ozet_pdf import yil_ay

_DOSYA = r'href="([^"]*upload/mecliskararlari/[^"]+)"'
TARIH = r"\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4}"
KARAR_NO = (r"(?:KARAR(?:IN)?\s*(?:NO|SAYISI|NUMARASI)|KARAR\s*N)\s*[:;.…=]*\s*"
            r"(?:(?P<yil>\d{4})\s*[/-]\s*)?(?P<no>\d{1,4})\b")


def _duz(s: str) -> str:
    return bosluk(html.unescape(re.sub(r"<[^>]+>", " ", s)))


def kayitlar(sayfa: str, taban: str) -> list[dict]:
    """Sayfadaki kutular: [{baslik, no, tarih, metin, belgeler: [(adres, dosya adı)]}]."""
    sonuc = []
    for kutu in re.split(r'<div class="accordion-item', sayfa)[1:]:
        m = re.search(r"(?s)<button[^>]*>(.*?)</button>", kutu)
        ad = _duz(m.group(1)) if m else ""
        b = re.match(r"(.*?)\s*- KARAR NO: ?(.*?) ?- TARİH: ?(\S*)", ad)
        govde = kutu.split("accordion-body", 1)[1].split(">", 1)[1] if "accordion-body" in kutu else ""
        dosyalar = {}
        for x in re.finditer(r"(?s)" + _DOSYA + r"[^>]*>(.*?)</a>", kutu):
            adres = urllib.parse.urljoin(taban, html.unescape(x.group(1)))
            dosyalar.setdefault(adres, _duz(x.group(2)))
        sonuc.append({"baslik": b.group(1) if b else ad, "no": b.group(2) if b else "",
                      "tarih": tarih_cevir(b.group(3)) if b else None,
                      "metin": html_metin(govde.split("<hr>")[0]).strip(" \n×"), "belgeler": list(dosyalar.items())})
    return sonuc


class MeclisCmsAdaptor(Adaptor):
    toplu = True

    def _sayfa(self) -> str:
        """Formu boş gönderip bütün kayıtları alır (testlerde `getir_metin` ile değiştirilir)."""
        from ..http import USER_AGENT, ssl_baglami
        adres = self.ayarlar["site"] + "/mecliskararlari"
        acici = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_baglami()),
                                            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        acici.addheaders = [("User-Agent", USER_AGENT)]
        ilk = acici.open(adres, timeout=90).read().decode("utf-8", "replace")
        belirtec = re.search(r'name="_token" value="([^"]+)"', ilk).group(1)
        govde = urllib.parse.urlencode({"_token": belirtec, "yil": "", "ay": "", "kararno": "", "kararkonu": ""})
        return acici.open(adres, govde.encode(), timeout=180).read().decode("utf-8", "replace")

    def kayit_listesi(self) -> list[dict]:
        ks = kayitlar(self._sayfa(), self.ayarlar["site"] + "/")
        return sorted(ks, key=lambda k: k["tarih"] or "", reverse=True)

    def _karar(self, kid: str, k: dict, **ek) -> Karar:
        if (k["tarih"] or "").startswith("0000"):   # sitede tarih girilmemiş
            k = {**k, "tarih": None}
        return Karar(**{**dict(belediye=self.belediye, kaynak_id=kid, baslik=k["baslik"], tarih=k["tarih"],
                               kaynak_url=self.ayarlar["site"] + "/mecliskararlari", metin=k["metin"]), **ek})


def _dosya_karar_no(ad: str) -> int | None:
    m = re.match(r"(?i)\s*(?:karar)?\s*(?:no|numarası|sayısı)?[\s.:_-]*(?:20[012]\d\s*[-_./]\s*(?=\d))?(\d{1,3})(?!\d)", ad)
    return int(m.group(1)) if m else None


def arsiv_bol(karar: Karar, metin: str) -> list[Karar]:
    """Arşivdeki her Word dosyasını karara çevirir. Gündem ve tutanak dosyaları karar değildir; "237-3.doc"
    gibi numarası olan ama kendisi karar başlığı taşımayan dosyalar o kararın ekidir, metnine eklenir."""
    parca = re.split(DOSYA_DESENI, metin)
    sonuc: list[Karar] = []
    ekler: list[tuple[int, str]] = []
    for ad, govde in zip(parca[1::2], parca[2::2]):
        govde = govde.strip()
        if not govde or re.match(r"(?i)~\$|MEC\s*(?:G[ÜU]NDEM|TUTANAK)", ad) \
                or re.search(r"(?m)^\s*GÜNDEM\s*:|TOPLANTI TUTANAĞI", govde[:600]):
            continue
        # Başlık bölgesi: metinde anılan başka kararların numarası karıştırılmasın
        m = re.search(KARAR_NO, govde[:1200], re.I)
        dosyadan = _dosya_karar_no(ad)
        # Dosya adındaki sayı belediyenin arşiv düzenidir; belgenin içinde önceki kararın numarası unutulabiliyor
        no = dosyadan if dosyadan is not None else int(m.group("no")) if m else None
        if no is None:   # komisyon raporu, ilan, tebliğ: karar değil
            continue
        if not m and re.match(r"\s*\d+\s*-\s*\d+\b", ad):
            ekler.append((no, govde))
            continue
        t = re.search(r"KARAR(?:IN)?\s*TAR[İI]H[İI]?\W*(" + TARIH + ")", govde[:1500], re.I) \
            or re.search(TARIH, govde[:m.end() + 250 if m else 400])
        konu = re.search(r"(?m)^\s*(?:ÖZÜ|KONUSU|KARAR(?:IN)?\s+(?:KONUSU|ÖZÜ))\s*:\s*(.+(?:\n(?!\s*(?:KARAR|MEC\.|ÜYE|TOPLANTI|“|\"))"
                         r"\s*[A-ZÇĞİÖŞÜ0-9][^a-zçğıöşü\n]{3,}$)*)", govde[:2500])
        ad_konu = re.sub(r"(?i)^\s*karar\s*(?:no|numarası)?[\s.:_-]*\d+[\s._-]*|\.\w{3,4}$|\d+\.\w+$", "", ad).strip(" .-")
        konu_yazi = bosluk(konu.group(1)) if konu else ad_konu
        kid = f"{karar.kaynak_id}#{no}"
        if any(s.karar_no == no and s.metin == govde for s in sonuc):
            continue
        if any(s.kaynak_id == kid for s in sonuc):
            kid += "-" + ad
        belgede = tarih_cevir(re.sub(r"\s", "", t.group(t.lastindex or 0))) if t else None
        sonuc.append(replace(
            karar, kaynak_id=kid, karar_no=no, tarih=ayin_tarihi(belgede, karar.ham.get("ay"), govde),
            konu=konu_yazi[:400], baslik=(konu_yazi or ad)[:300], metin=govde,
            ham={**karar.ham, "dosya": ad, "belge_no": int(m.group("no")) if m else None,
                                    "belge_tarihi": belgede, "toplu_kaynak": karar.kaynak_id}))
    for no, govde in ekler:
        asil = next((s for s in sonuc if s.karar_no == no), None)
        if asil:
            asil.metin += "\n" + govde
    return sonuc


def ayin_tarihi(belgede: str | None, ay: str | None, metin: str) -> str | None:
    """Belgedeki tarihi kararın ait olduğu ayla (`ay`, "2009-05") denetler: yılı yanlış yazılmış tarih (ocakta
    eski yıl) düzeltilir; okunan tarih başka bir belgenin (komisyon raporu) tarihiyse metindeki "Meclisimizin
    03.11.2008 tarihli" ifadesine bakılır. Ay bilinmiyorsa ya da tutan tarih yoksa belgedeki kalır."""
    if not ay or belgede and belgede[:7] == ay:
        return belgede
    if belgede and belgede[5:7] == ay[5:]:
        return ay[:4] + belgede[4:]
    for m in re.finditer(r"(?i)MECL[İI]S\w*[^.\d]{0,80}(" + TARIH + r")|(" + TARIH + r")\s*tarihli?\s*(?:meclis|toplantı|olağan|birleşim)", metin):
        t = tarih_cevir(re.sub(r"\s", "", m.group(1) or m.group(2)))
        if t and t[:7] == ay:
            return t
    return belgede


class ArsivAdaptor(MeclisCmsAdaptor):
    """Kahramankazan ve Elmadağ: ay başına RAR."""

    yeniden_eskiye = False

    def kararlari_listele(self) -> Iterator[Karar]:
        for k in self.kayit_listesi():
            for adres, ad in k["belgeler"]:
                yield self._karar(adres, k, metin="", belgeler=[Belge(url=adres, dosya_adi=ad)],
                                  ham={"belge": k["baslik"], "liste_tarihi": k["tarih"], "ay": self._ay(k)})

    def _ay(self, k: dict) -> str | None:
        """Kaydın ayı: başlıkta yazıyorsa ("2009-5", "2025 Temmuz") o, yoksa listedeki tarih. Başlığından ay
        okunamayan Elmadağ kaydında (`ayarlar: liste_tarihi: false`) ay bilinmiyor sayılır."""
        m = re.search(r"\b(20\d\d)\s*[-/. ]\s*(\d{1,2})\b(?!\d)", k["baslik"])
        if m and 1 <= int(m.group(2)) <= 12:
            return f"{m.group(1)}-{int(m.group(2)):02d}"
        if all(ya := yil_ay(k["baslik"])):
            return "%04d-%02d" % ya
        return k["tarih"][:7] if k["tarih"] and self.ayarlar.get("liste_tarihi", True) else None

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        return arsiv_bol(karar, metin)


class BeypazariAdaptor(MeclisCmsAdaptor):
    """Metni sayfada duran kararlar."""

    # Kasım 2018 – Haziran 2020 arasında "TARİH" alanı siteye giriş tarihidir
    GIRIS_ARALIGI = ("2018-11-01", "2020-07-01")
    AYLIK = (r"(?m)^(?:DÖNEM\s*:[^\n]*\n\s*)?TOPLANTI\s*:[^\n]*\n(?:\s*BİRLEŞİM[^\n]*\n)?\s*"
             r"KARAR\s*NO\s*:\s*(?P<no>\d{1,4})[^\n]*")

    # 2021 – Mayıs 2022: ay başına kayıt; ilk kararın başlığı yazılmamış, numarası kaydın "KARAR NO"sudur
    TOPLU_2021 = r"(?m)^\s*TAR[İI]H\s*:?\s*(?P<tarih>" + TARIH + r")\s*\n\s*KARAR\s*NO\s*:?\s*(?P<no>\d{1,3})\s*$"
    # Tarihi yayımlanmayan kararlardan, sonraki kararlarda tarih ve sayısıyla anılanlar: (giriş, ilk no, son no)
    ANILAN = (("2018-11-01", "2019-05-01", 49, 49, "2018-04-02"), ("2018-11-01", "2019-05-01", 90, 90, "2018-06-01"),
              ("2018-11-01", "2019-05-01", 109, 109, "2018-07-02"), ("2018-11-01", "2019-05-01", 170, 170, "2018-11-01"),
              ("2019-05-01", "2020-07-01", 63, 72, "2019-09-02"), ("2019-05-01", "2020-07-01", 111, 120, "2019-12-02"),
              ("2019-05-01", "2020-07-01", 130, 130, "2020-01-02"), ("2019-05-01", "2020-07-01", 154, 154, "2020-02-03"),
              ("2019-05-01", "2020-07-01", 172, 172, "2020-03-03"))

    def kararlari_listele(self) -> Iterator[Karar]:
        sayac: dict[str, int] = {}
        gorulen: set[tuple] = set()
        # Tarihsiz yinelenen kayıt atılsın diye tarihliler önce gelir (liste yeniden eskiye sıralı)
        for k in self.kayit_listesi():
            if len(k["metin"]) > 60:
                imza = (k["no"] if len(k["metin"]) < 4000 else "", k["baslik"] if len(k["metin"]) < 4000 else "", k["metin"])
                if imza in gorulen:   # aynı kayıt iki kez girilmiş
                    continue
                gorulen.add(imza)
            giris = k["tarih"] or ""
            m = re.match(r"(\d{4}-\d\d-\d\d)\n", k["metin"])
            if m:
                k["metin"] = k["metin"][m.end():]
                k["tarih"] = None if m.group(1).startswith("0000") else m.group(1)
            elif self.GIRIS_ARALIGI[0] <= giris < self.GIRIS_ARALIGI[1]:
                k["tarih"] = None
            else:
                m = None
            b = re.match(r"\s*(\d{1,4})\s*[-–.]+\s*(?=\D)", k["baslik"])
            aylik = re.fullmatch(r"\s*\d+\s*-\s*\d+\s*", k["no"]) \
                or re.search(r"(?i)tarihli meclis kararlar", k["baslik"])
            no = int(k["no"]) if k["no"].isdigit() else int(b.group(1)) if b else None
            no = no or None   # "0": numarası girilmemiş
            if k["tarih"] is None and no:
                k["tarih"] = next((t for b1, b2, n1, n2, t in self.ANILAN if b1 <= giris < b2 and n1 <= no <= n2), None)
            konu = k["baslik"][b.end():] if b else k["baslik"]
            anahtar = f"{k['tarih'] or giris}/{k['no'] if aylik else no or ''}/{_kisa(konu)}"
            sayac[anahtar] = sayac.get(anahtar, 0) + 1
            if sayac[anahtar] > 1:
                anahtar += f"-{sayac[anahtar]}"
            yield self._karar(anahtar, k, karar_no=None if aylik else no, konu="" if aylik else konu,
                              baslik=k["baslik"], ham={"giris_tarihi": giris, "aylik": bool(aylik), "ilk_no": no,
                                   "tarih_bilinmiyor": k["tarih"] is None,
                                   # 2019'un sayı dizisi 2020 başında sıfırlanmamış: 130 sayılı karar 02.01.2020 tarihli
                                   "yil": None if k["tarih"] or not no or not giris else 2018 if giris < "2019-05-01"
                                   else 2019 if no < 130 else 2020})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        karar.metin = metin
        if not karar.ham.get("aylik"):
            return [karar]
        sonuc: list[Karar] = []
        bas = list(re.finditer(self.TOPLU_2021, metin))
        if bas:
            t0 = tarih_cevir(re.sub(r"\s", "", bas[0].group("tarih")))
            parcalar = [(karar.ham["ilk_no"], t0, metin[:bas[0].start()])] if karar.ham["ilk_no"] else []
            parcalar += [(int(m.group("no")), tarih_cevir(re.sub(r"\s", "", m.group("tarih"))),
                          metin[m.end():bas[i + 1].start() if i + 1 < len(bas) else len(metin)]) for i, m in enumerate(bas)]
            for no, t, govde in parcalar:
                satirlar = govde.strip().split("\n")
                konu = bosluk(satirlar[0])
                if len(govde.strip()) > 20:
                    sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{no}", karar_no=no, tarih=t, konu=konu,
                                         baslik=konu, metin=govde.strip()))
            return sonuc
        bas = list(re.finditer(self.AYLIK, metin))
        for i, m in enumerate(bas):
            govde = metin[m.start():bas[i + 1].start() if i + 1 < len(bas) else len(metin)].strip()
            t = re.search(TARIH, m.group(0))
            konu = re.search(r"(?s)ÖZÜ\s*:\s*(.+?)(?:\n(?=[^\n]*[a-zçğıöşü]{3})|$)", govde)
            konu = bosluk(konu.group(1)) if konu else ""
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{m.group('no')}", karar_no=int(m.group("no")),
                                 tarih=tarih_cevir(re.sub(r"\s", "", t.group(0))) if t else karar.tarih,
                                 konu=konu, baslik=konu, metin=govde))
        return sonuc or [karar]


def _kisa(s: str) -> str:
    import hashlib
    return hashlib.sha1(kucuk(bosluk(s)).encode()).hexdigest()[:10]


class KalecikAdaptor(MeclisCmsAdaptor):
    """Karar başına kayıt; belge(ler) taranmış sayfa. Konu, tarih ve sayı listedekidir."""

    toplu = False

    def kararlari_listele(self) -> Iterator[Karar]:
        for k in self.kayit_listesi():
            if not (k["no"].isdigit() or k["belgeler"]):
                continue
            yield self._karar(k["belgeler"][0][0] if k["belgeler"] else f"{k['tarih']}/{k['no']}", k, metin="",
                              karar_no=int(k["no"]) if k["no"].isdigit() else None, konu=k["baslik"],
                              belgeler=[Belge(url=a, dosya_adi=ad) for a, ad in k["belgeler"]])

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        karar.metin = metin if len(metin.strip()) > 60 else karar.konu
        t = tarih_bul(metin)   # listedeki günle ay içinde çelişirse belgedeki geçerli
        if t and karar.tarih and t[:7] == karar.tarih[:7]:
            karar.tarih = t
        return [karar]


def sirali_pdf_metni(veri: bytes) -> str:
    """Polatlı'nın PDF'lerinde karar no kutusu metin akışının başka yerinde duruyor; sözcükler sayfadaki
    yerlerine göre sıralanınca "2026/7  06.01.2026 / Karar No" yan yana gelir."""
    import pymupdf

    from ..metin import bozuk_katman, ocr_var, pdf_metni, sayfa_ocr
    if veri[:4] != b"%PDF":
        return pdf_metni(veri)
    with pymupdf.open(stream=veri, filetype="pdf") as d:
        return "\n\f".join(sayfa_ocr(s) if (len(t := s.get_text(sort=True)) < 60 or bozuk_katman(t)) and s.get_images() and ocr_var()
                           else re.sub(r"[ \t]{2,}", "  ", t) for s in d)


class PolatliAdaptor(MeclisCmsAdaptor):
    """Birleşim başına kayıt. 2025'e kadar bir belgede birleşimin bütün kararları, sonra karar başına belge."""

    yeniden_eskiye = True
    _NO = re.compile(r"(?P<no1>\d{1,3})(?:\s+" + TARIH + r")?\s*\n\s*Karar\s*No\b"
                     r"|Karar\s*No\s*[:;]?\s*(?:\d{4}\s*/\s*)?(?P<no2>\d{1,3})\b", re.I)
    belge_metni = staticmethod(sirali_pdf_metni)

    def kararlari_listele(self) -> Iterator[Karar]:
        for sayfa in range(1, 200):
            ks = kayitlar(self.getir_metin(f"{self.ayarlar['site']}/mecliskararlari?page={sayfa}"),
                          self.ayarlar["site"] + "/")
            if not ks:
                return
            for k in ks:
                k["tarih"] = k["tarih"] or tarih_cevir(k["baslik"])
                for adres, ad in k["belgeler"]:
                    if adres.endswith(".") or re.search(r"(?i)gündem", ad):
                        continue  # siteye yüklenmemiş (boş) belge ya da gündem
                    yield self._karar(adres, k, metin="", belgeler=[Belge(url=adres, dosya_adi=ad)],
                                      ham={"belge": k["baslik"], "dosya": ad})

    @staticmethod
    def _tutanak(karar: Karar, metin: str) -> list[Karar]:
        """Karar belgesi yerine toplantı tutanağı ("ZAPTI SABIK") yüklenmiş birleşim: karara bağlanan her madde."""
        sonuc = []
        for i, s in enumerate(re.split(r"GÜNDEMİN\s+[\w ]+?\s+MADDESİNİN\s+MÜZAKERESİNE\s+GEÇİLDİ\.?", metin)[1:], 1):
            if i == 1 or not re.search(r"KARAR\s+VERİLDİ", s):   # ilk madde mazeretler; "çalışmalarımız devam ediyor"
                continue
            konu = re.search(r"KONU(?:SU)?\s*:[\s:]*(.+)", s) or re.search(r":\s*(.+?)\s*(?:ile ilgili|konu)", s)
            konu = bosluk(konu.group(1))[:300] if konu else konu_cikar(s)
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#madde-{i}", karar_no=None, konu=konu, baslik=konu,
                                 metin=s.strip(), ham={**karar.ham, "tutanak": True}))
        return sonuc

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        if re.search(r"MECLİS\s+TOPLANTISI\s+ZAPTI", metin[:400]):
            return self._tutanak(karar, metin)
        sayfalar = re.split(r"\f|(?=T\.C\.\s*\n\s*POLATLI BELEDİYE BAŞKANLIĞI)", metin)
        parcalar: list[list] = []
        for s in sayfalar:
            m = self._NO.search(s[:900])
            no = int(m.group("no1") or m.group("no2")) if m else None
            if not s.strip():
                continue
            if no is None and parcalar or parcalar and parcalar[-1][0] == no:
                parcalar[-1][1] += "\n" + s
            else:
                parcalar.append([no, s])
        dosyadan = re.match(r"(?:20\d\d)-(\d{1,3})(?:-|\.)", karar.ham.get("dosya", ""))
        if len(parcalar) == 1 and dosyadan:
            parcalar[0][0] = int(dosyadan.group(1))
        sonuc = []
        for no, s in parcalar:
            if no is None:
                continue
            o = re.search(r"K\s*A\s*R\s*A\s*R\s+Ö\s*Z\s*E\s*T\s*İ\s*\n\s*(.+?)\s*\n\s*(?:M\s*E\s*C\s*L\s*İ\s*S\s+)?K\s*A\s*R\s*A\s*R",
                          s, re.S) or re.search(r"KONUSU\s*:?\s*(.+)", s, re.I)
            konu = bosluk(o.group(1))[:400] if o else ""
            if len(konu) < 25:   # "Bütçe", "Müşterek Önerge": konunun türü; ne olduğu gövdedeki "KONU:" satırında
                g = re.search(r"(?m)^\s*KONU(?:SU)?\s*:[\s:]*(.+)", s[len(konu) + 700:], re.I) \
                    or re.search(r"(?s)(?:havale\s+(?:olunan|edilen)|:)\s*([^:]{12,250}?)\s+ile\s+ilgili", s[600:])
                g = bosluk(g.group(1)).strip(" .:") if g else ""
                konu = g if kucuk(konu) in kucuk(g) else f"{konu}: {g}" if konu and g else konu or g
            belgede = self._belge_tarihi(s)
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{no}", karar_no=no,
                                 tarih=self._tarih_sec(karar.tarih, belgede, s), konu=konu, baslik=konu or karar.baslik,
                                 metin=s, ham={**karar.ham, "belge_tarihi": belgede}))
        return sonuc

    @staticmethod
    def _belge_tarihi(metin: str) -> str | None:
        t = re.search(r"Karar\s*Tarihi\W*(" + TARIH + ")", metin[:1500], re.I)
        return tarih_cevir(re.sub(r"\s", "", t.group(1))) if t else None

    @staticmethod
    def _tarih_sec(listede: str | None, belgede: str | None, metin: str) -> str | None:
        """Sitedeki kayda başka yılın belgesi bağlanabiliyor (05.04.2021 kaydında 05.04.2022 kararları) ve bir belge
        ayın birkaç birleşimini içerebiliyor. Belgedeki tarih, karar numarasının yılını tutuyorsa ya da listedekine
        yakınsa geçerlidir; değilse yazım hatası sayılır."""
        if not listede or not belgede:
            return listede or belgede
        yil = re.search(r"Karar\s*No\s*[:;]?\s*(20\d\d)\s*/", metin[:1500], re.I)
        yakin = abs((date.fromisoformat(belgede) - date.fromisoformat(listede)).days) <= 12
        return belgede if yakin or yil and yil.group(1) == belgede[:4] and yil.group(1) != listede[:4] else listede


def tablo_pdf_metni(veri: bytes) -> str:
    """Ayaş'ın ilk aylardaki PDF'leri: geniş Excel tablosu kâğıda sığmamış, son sütunun taşan kısmı ayrı
    sayfalara basılmış (önce bütün sayfaların sol yarısı, sonra sağ yarısı). Satır yükseklikleri aynı olduğu
    için taşan parçalar yerine eklenir. Excel dosyalarındaki gibi sekmeyle ayrılmış satırlar döner."""
    import pymupdf

    from ..metin import pdf_metni
    if veri[:4] != b"%PDF":
        return pdf_metni(veri)
    satirlar = []
    with pymupdf.open(stream=veri, filetype="pdf") as d:
        tablolar = [(s, t) for s in d for t in s.find_tables().tables[:1] if t.col_count >= 9]
        tasan = [s for s in d if s.number not in {x.number for x, _ in tablolar} and s.get_text().strip()]
        for i, (s, t) in enumerate(tablolar):
            ek = _sayfa_satirlari(tasan[i]) if len(tasan) == len(tablolar) else []
            son = _sayfa_satirlari(s)
            for r, hucreler in zip(t.rows, t.extract()):
                kutu = r.cells[-1]
                if kutu and ek:
                    parcalar = []
                    for y, x, yazi in son:
                        if kutu[1] <= y <= kutu[3] and x >= kutu[0] - 2:
                            parcalar.append(yazi + "".join(z for y2, _, z in ek if abs(y2 - y) < 3))
                    hucreler[-1] = " ".join(p.strip() for p in parcalar)
                satirlar.append("\t".join(bosluk(h or "") for h in hucreler))
    return "\n".join(satirlar) or pdf_metni(veri)


def _sayfa_satirlari(sayfa) -> list[tuple[float, float, str]]:
    return [((ln["bbox"][1] + ln["bbox"][3]) / 2, ln["bbox"][0], "".join(p["text"] for p in ln["spans"]))
            for b in sayfa.get_text("dict")["blocks"] if b["type"] == 0 for ln in b["lines"]]


class AyasAdaptor(MeclisCmsAdaptor):
    """Ay başına Excel (ilk aylarda PDF) tablosu: sıra, dönem, toplantı, birleşim, oturum, tarih, sayı, öz, açıklama."""

    belge_metni = staticmethod(tablo_pdf_metni)
    _SATIR = re.compile(r"(?m)^(?:\d+\s+){4,5}(?P<tarih>\d{1,2}[./]\d{1,2}[./]\d{4})\s+(?P<no>\d{1,4})\s+(?=\S)")

    def kararlari_listele(self) -> Iterator[Karar]:
        for k in self.kayit_listesi():
            for adres, ad in k["belgeler"]:
                yield self._karar(adres, k, metin="", belgeler=[Belge(url=adres, dosya_adi=ad)],
                                  ham={"belge": k["baslik"]})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        bas = list(self._SATIR.finditer(metin))
        sonuc = []
        for i, m in enumerate(bas):
            govde = metin[m.end():bas[i + 1].start() if i + 1 < len(bas) else len(metin)].strip()
            oz, _, aciklama = govde.partition("\t")
            if not aciklama:   # PDF: sütunlar satır satır; öz ile açıklamanın sınırı bilinmiyor
                oz, aciklama = bosluk(govde)[:200], govde
            sonuc.append(replace(karar, kaynak_id=f"{karar.kaynak_id}#{m.group('no')}", karar_no=int(m.group("no")),
                                 tarih=tarih_cevir(m.group("tarih")), konu=bosluk(oz), baslik=bosluk(oz),
                                 metin=oz + "\n" + aciklama if aciklama is not govde else govde))
        return sonuc


class HaymanaAdaptor(MeclisCmsAdaptor):
    """Karar başına Word/tarama ya da ay başına taranmış PDF; bağlantı adı kimi zaman karar no, kimi zaman ay."""

    # taramada iki noktanın yerine "3", "b" gibi bir harf okunabilir ("Karar Sayısı 3 2022/41")
    NO = r"(?:KARAR\s*(?:NO|SAY\w*)|BELEDİYESİ)\W*(?:\w\W{0,3})?(?P<yil>202\d|202(?=/))\s*[/il|1]?\s*(?P<no>[\dl]{1,3})\b"
    BAS = r"HAYMANA\s+BELED[İI]YE\s+BA[ŞS]KANLI[ĞG]I"

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = self.getir_metin(self.ayarlar["site"] + "/mecliskararlari")
        gorulen = set()
        for m in re.finditer(r"(?s)" + _DOSYA + r"[^>]*>(.*?)</a>(?:\s*<span[^>]*>\s*-?\s*([\d.]+)\s*</span>)?", sayfa):
            adres = urllib.parse.urljoin(self.ayarlar["site"] + "/", html.unescape(m.group(1)))
            if adres in gorulen:
                continue
            gorulen.add(adres)
            ad = _duz(m.group(2))
            yield Karar(belediye=self.belediye, kaynak_id=adres, baslik=ad, tarih=tarih_cevir(m.group(3)),
                        kaynak_url=self.ayarlar["site"] + "/mecliskararlari", belgeler=[Belge(url=adres, dosya_adi=ad)],
                        ham={"belge": ad, "liste_tarihi": tarih_cevir(m.group(3)), "ay": yil_ay(ad)})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ps = bol_belgeler(replace(karar, tarih=None), metin, self.NO, self.BAS, uzaklik=1500)
        for p in ps:
            yil, ay = karar.ham.get("ay") or (0, 0)
            if yil and p.tarih and p.tarih[5:7] == f"{ay:02d}" and p.tarih[:4] != str(yil):
                p.tarih = f"{yil}{p.tarih[4:]}"   # başlıkta yanlış yazılmış yıl
            p.tarih = self._yila_uydur(p.tarih, p.ham.get("belge_yil"), karar.ham.get("liste_tarihi"))
            konu = re.search(r"(?s)\bKON[UÜ]\s*[:;.]?\s*(.+?)\n\s*(?:[İI]NCELEME|T\W?[EF]\W?K\W?L|KOM[İI]SYON|KARAR\b)", p.metin, re.I)
            konu = bosluk(konu.group(1)).strip(" :;.")[:400] if konu else ""
            p.konu = p.baslik = konu if len(konu) > 15 and not re.match(r"karar\s+tarihi", konu, re.I) else konu_cikar(p.metin)
        # Tarihi okunamayan karar, iki yanındaki kararlar aynı gündeyse o gündür
        for i, p in enumerate(ps):
            if p.tarih is None and 0 < i < len(ps) - 1 and ps[i - 1].tarih == ps[i + 1].tarih:
                p.tarih = ps[i - 1].tarih
        return ps

    @staticmethod
    def _yila_uydur(t: str | None, yil: int | None, liste: str | None) -> str | None:
        """Karar no yılıyla ("2026/3") tutmayan tarih, başlıktaki tarih okunamayınca metinden alınmış başka bir
        tarihtir: listedeki tarih o yıldansa o, değilse bilinmiyor."""
        if not yil or int(yil) < 2000 or (t and t[:4] == str(yil)):   # "202/88": yılın son hanesi okunamamış
            return t
        return liste if liste and liste[:4] == str(yil) else None


class SincanAdaptor(MeclisCmsAdaptor):
    """Karar başına Word/PDF. Sayı dosya adında ("KARAR_166-..."), tarih metnin sonunda ("... oy birliğiyle
    05.07.2026 tarihli toplantıda karar verildi"); listedeki tarih çoğu kez ayın ilk toplantısınınkidir."""

    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        for k in self.kayit_listesi():
            no = re.fullmatch(r"(?:20\d\d\s*/\s*)?(\d{1,4})", k["no"].strip())
            for adres, ad in k["belgeler"][:1]:
                m = re.match(r"(?i)(?:karar)?[\s_-]*(?:no)?[\s_:-]*(\d{1,4})(?!\d)", ad)
                yield self._karar(adres, k, metin="", konu=k["baslik"],
                                  karar_no=int(m.group(1)) if m else int(no.group(1)) if no else None,
                                  belgeler=[Belge(url=adres, dosya_adi=ad)], ham={"liste_tarihi": k["tarih"], "dosya": ad})
            if not k["belgeler"] and k["baslik"].strip():   # belgesi yüklenmemiş karar: başlığı kalır
                yield self._karar(f"{k['tarih']}/{_kisa(k['baslik'])}", k, metin=k["baslik"], konu=k["baslik"],
                                  karar_no=int(no.group(1)) if no else None, ham={"belge_yok": True})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        if len(metin.strip()) < 60 or "disallowed characters" in metin[:200]:   # sitenin belge yerine verdiği hata sayfası
            karar.metin = karar.konu
            return [karar]
        karar.metin = metin
        # Metinde önceki birleşimler de anılır ("04.05.2026 tarihinde ... havale edilen"): sondaki geçerlidir
        gunler = re.findall("(" + TARIH + r")\s*tarihli\s+(?:olağan\w*\s+)?(?:toplantı|birleşim)\w*\s+karar", metin, re.I)
        t = tarih_cevir(re.sub(r"\s", "", gunler[-1])) if gunler else None
        if t and (not karar.tarih or t[:4] == karar.tarih[:4]):   # yılı tutmayan, eski karardan kalmış cümledir
            karar.tarih = t
        return [karar]


class AltindagAdaptor(MeclisCmsAdaptor):
    """Ay başına toplantı tutanağı (2017'den beri, çoğu metinli PDF). Her karar "Gündemin 05. Maddesi: ..." ile
    başlayıp "(Karar No:431)" ile biter; tarih, üstteki "Altındağ Belediye Meclisi 03.09.2018 Pazartesi günü"
    satırındadır. 2017 tutanaklarında karar sayısı yazmaz. Yalnız gündemden oluşan belgede karar yoktur."""

    MADDE = re.compile(r"G[üu]ndemin\s*\d{1,3}\s*[.,]?\s*(?:ve\s+\d+\s*[.,]?\s*)?Madde\w*\s*[:;.]?", re.I)
    SAYI = re.compile(r"\(?\s*Karar\s*(?:No|Nu\w*)\s*[:.;]?\s*(\d{1,4})\s*\)?", re.I)
    GUN = re.compile(r"Meclisi\s+(" + TARIH + r")\s*\w+\s+g[üu]n[üu]", re.I)
    ANTET = re.compile(r"(?:www\.altindag\.bel\.tr\s*)?Tel\s*:?\s*0?312 507 00 00 pbx\s*(?:Sayfa No:\s*\d+\s*)?"
                       r"(?:T\.C\.\s*ALTINDAĞ BELEDİYESİ\s*BELEDİYE MECLİSİ\s*Toplantı Tutanağı\s*)?")

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen: set[str] = set()
        for sayfa in range(1, 200):
            ks = kayitlar(self.getir_metin(f"{self.ayarlar['site']}/tr/meclis-kararlari?page={sayfa}"),
                          self.ayarlar["site"] + "/")
            if not ks:
                return
            for k in ks:
                for adres, ad in k["belgeler"]:
                    if adres not in gorulen:
                        gorulen.add(adres)
                        yield self._karar(adres, k, metin="", tarih=None, kaynak_url=adres,
                                          belgeler=[Belge(url=adres, dosya_adi=ad)], ham={"belge": k["baslik"]})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        gunler = [(m.start(), tarih_cevir(re.sub(r"\s", "", m.group(1)))) for m in self.GUN.finditer(metin)]
        baslar = [m.start() for m in self.MADDE.finditer(metin)]
        sayilar = list(self.SAYI.finditer(metin))
        if sayilar:
            araliklar, onceki = [], 0
            for m, no in zip(sayilar, self._sirala([int(m.group(1)) for m in sayilar])):
                bas = [b for b in baslar if onceki <= b < m.start()]
                araliklar.append((bas[-1] if bas else onceki, m.end(), no))
                onceki = m.end()
        else:   # 2017: karar sayısı yazmıyor; maddenin sonucu bir sonraki maddeye ya da kapanışa kadar sürer
            araliklar = [(b, s, None) for b, s in zip(baslar, baslar[1:] + [len(metin)])]
        sonuc: list[Karar] = []
        for i, (bas, son, no) in enumerate(araliklar, 1):
            parca = bosluk(self.ANTET.sub(" ", metin[bas:son]))
            if no is None:   # son maddeden sonraki kapanış ve imzalar karara ait değil
                parca = re.split(r"\s(?=\S+(?:\s\S+){0,8}\s5393 [Ss]ayılı Kanunun? 20\. madde)", parca)[0]
            kid = f"{karar.kaynak_id}#{no if no is not None else f'madde-{i}'}"
            if any(s.kaynak_id == kid for s in sonuc):
                kid += "-2"
            konu = self._konu(parca)
            sonuc.append(replace(karar, kaynak_id=kid, karar_no=no, metin=parca, konu=konu, baslik=konu,
                                 tarih=next((t for y, t in reversed(gunler) if y < bas), None),
                                 ham={**karar.ham, "toplu_kaynak": karar.kaynak_id}))
        return sonuc

    @staticmethod
    def _sirala(nolar: list[int]) -> list[int]:
        """Tutanaktaki sayılar kesintisiz artar; komşularına uymayan tek sayı yazım hatasıdır (71, 82, 73 → 72)."""
        for i in range(1, len(nolar)):
            if nolar[i] != nolar[i - 1] + 1 and (nolar[i + 1] == nolar[i - 1] + 2 if i + 1 < len(nolar)
                                                 else nolar[i] in nolar[:i]):
                nolar[i] = nolar[i - 1] + 1
        # Sayı değiştirilmeden kopyalanmış maddeler: 634, 634, 634, 637 → 634, 635, 636, 637
        i = 0
        while i < len(nolar):
            j = i
            while j + 1 < len(nolar) and nolar[j + 1] == nolar[i]:
                j += 1
            if j > i and j + 1 < len(nolar) and nolar[j + 1] == nolar[i] + j - i + 1:
                nolar[i:j + 1] = range(nolar[i], nolar[j + 1])
            i = j + 1
        return nolar

    def _konu(self, metin: str) -> str:
        """Maddenin okunan metni: "... ilişkin" ifadesine, o yoksa ilk cümlenin sonuna kadar."""
        g = self.MADDE.sub("", metin, count=1).strip()
        m = re.match(r"(.{15,700}?\s(?:ilişkin|hakkında|dair))(?=\s*,|\s+[A-ZÇĞİÖŞÜ])", g) \
            or re.match(r"(.{15,500}?(?<=[a-zçğıöşü’'”\")])\.)\s", g)
        return (m.group(1) if m else g[:300]).lstrip("(").strip(" ,.")[:500]
