"""Beyoğlu: meclis gündemleri ("Beyoğlu Belediyesi … Ayı Meclis Toplantısına Ait Çağrı").

Belediye kararlarını düzenli yayımlamıyor: e-Belediye formunda (esenyurt.BeyogluAdaptor) 22 Aralık 2026'da
yalnız 2026'dan 6 karar vardı. Toplantı çağrıları ise Mayıs 2022'den beri sitenin Duyurular'ında;
gündem maddeleri yazının içinde, 2022 Aralık ve 2023 Ocak'ta yazıya bağlı PDF'te.
Yazılar WordPress'in herkese açık JSON servisinden okunur.
"""
from __future__ import annotations

import re
import unicodedata
import urllib.parse
from typing import Callable

from ..kayit import mahalleler
from ..mahalle import mahalle_bul
from ..metin import bosluk, pdf_metni, tarih_cevir
from .ortak import html_metin

API = "https://beyoglu.bel.tr/wp-json/wp/v2/posts?search={}&per_page=100&page={}&_fields=id,date,link,title,content"
ARAMALAR = ("meclis", "mesclisi")  # altı çağrının başlığı "Belediye Mesclisi Toplanıyor"

_TARIH = re.compile(r"Toplantısı,\s*(\d ?\d?)\s*([A-Za-zÇĞİÖŞÜçğıöşü]+(?: n)?)\s+(2 ?0 ?\d ?\d)")
_NUMARA = re.compile(r"^\d{1,2}\s*[-–]+\s*")
_SON = re.compile(r"(?i)^(?:meclis çağrısı dosyası|çağrıya ulaşmak)")
_PDF_EKI = re.compile(r'href="(https://beyoglu\.bel\.tr/[^"]+\.pdf)"', re.I)
# PDF'te sayfa sonundaki doğrulama/adres dipnotu, sonraki sayfanın sayfa numarasına kadar
_PDF_DIPNOT = re.compile(r"\n\s*Bu belge, güvenli.*?(?:\n\s*\d\s*/\s*\d\s*(?=\n|$)|\Z)", re.S)
# "… hususunda karar alınmasına dair Fen İşleri Müdürlüğünün teklifi."
_TEKLIF = re.compile(
    r"^(.+?)(?:\s+hususunda)?(?:\s+(?:ilgili\s+|için\s+)?karar\s+alınmasına)?(?:\s+dair|\s+ile ilgili|\s+üzere)?\s+"
    r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşüâîû]*,?\s+(?:ve\s+|işleri\s+)?){1,8}Müdürlüğü)(?:n[üu]n|n)?(?:\s+teklifi)?\W*$", re.S)
# Baştaki kanun dayanağı ("5393 sayılı Belediye Kanununun 18. maddesi gereğince; ") konu değildir
# "dair"/"ile" atılınca kalan hâl eki: "belirlenmesine" → "belirlenmesi", "Tarifelerine" → "Tarifeleri"
_EK = re.compile(r"(?<=\w{4})(s[ıi]|l[ae]r[ıi])n[ae]$")
# PDF'te son maddeden sonra gelen imzalar
_IMZA = re.compile(r"(?<=teklifi\.)\s.*$", re.S)
# Çağrılarda geçen yazım → mahalle listesindeki ad (yalnız Beyoğlu için)
_YAZIM = [(re.compile(r"\bK[aâ]tip Mustafa Çelebi\b"), "Katipmustafa Çelebi"),
          (re.compile(r"\bKemankeş(?: Karamustafa Paşa)?(?= Mah)"), "Kemankeş Karamustafapaşa")]
_DAYANAK = re.compile(r"^(?=[^;:]*(?:sayılı|Yönetmeli|Kanun))[^;:]{10,400}?(?:gereğince|istinaden|uyarınca|kapsamında|doğrultusunda|göre)\s*[;:]\s*")


def _tarih(metin: str) -> str | None:
    if m := _TARIH.search(metin):
        gun, ay, yil = (x.replace(" ", "") for x in m.groups())
        return tarih_cevir(f"{gun} {ay} {yil}")
    return None


def _madde(metin: str) -> dict:
    metin = _IMZA.sub("", bosluk(metin))
    e = _TEKLIF.match(metin)
    konu, birim = (e.group(1), bosluk(e.group(2))) if e else (metin.rstrip(" ."), "")
    kisa = _DAYANAK.sub("", konu)
    if len(kisa) >= 20:
        konu = kisa[0].replace("i", "İ").upper() + kisa[1:]
    if birim:
        konu = _EK.sub(r"\1", re.sub(r"\s+(?:ile|ilgili)$", "", konu))
    for rx, yeni in _YAZIM:
        metin = rx.sub(yeni, metin)
    mah = mahalle_bul(metin, mahalleler("istanbul-beyoglu"))
    return {"tur": "seçim" if re.search(r"(?i)seçilmesi|üye seç", konu) else "teklif", "birim": birim,
            "konu": konu, **({"mahalleler": mah} if mah else {})}


def toplanti(metin: str) -> tuple[str | None, list[dict]]:
    """Çağrı metninden (toplantının ilk günü, gündem maddeleri)."""
    metin = unicodedata.normalize("NFC", metin).replace("\u00ad", "").replace("\xa0", " ")
    tarih = _tarih(bosluk(metin))
    parca = re.split(r"\bGÜNDEM\s*:", metin, maxsplit=1)
    if len(parca) < 2:
        return tarih, []
    satirlar = []
    for s in map(bosluk, parca[1].splitlines()):
        if _SON.match(s):
            break
        if s:
            satirlar.append(s)
    if any(_NUMARA.match(s) for s in satirlar):  # numaralı gündemde satırlar maddenin ortasında bölünebilir
        maddeler: list[str] = []
        for s in satirlar:
            if _NUMARA.match(s) or not maddeler:
                maddeler.append(_NUMARA.sub("", s))
            else:
                maddeler[-1] += " " + s
    else:
        maddeler = satirlar
    return tarih, [_madde(m) for m in maddeler if len(m) > 15]


def gundemler(getir_json: Callable[[str], list] | None = None, getir: Callable[[str], bytes] | None = None) -> list[dict]:
    """Duyurular'daki bütün meclis çağrıları, tohum/gundem/ biçiminde (yeniden eskiye)."""
    from .. import http
    getir_json, getir = getir_json or http.get_json, getir or http.get
    yazilar: dict[int, dict] = {}
    for arama in ARAMALAR:
        sayfa = 1
        while True:
            parca = getir_json(API.format(arama, sayfa))
            yazilar.update({y["id"]: y for y in parca})
            if len(parca) < 100:
                break
            sayfa += 1
    sonuc: dict[str, dict] = {}
    # Aynı toplantının çağrısı iki kez yayımlanmışsa (Ekim 2022) sonraki yazı geçerlidir
    for y in sorted(yazilar.values(), key=lambda y: y["date"]):
        icerik, belge = y["content"]["rendered"], y["link"]
        metin = html_metin(icerik)
        tarih, maddeler = toplanti(metin)
        if not maddeler and (ek := _PDF_EKI.search(icerik)):
            belge = urllib.parse.urljoin(belge, ek.group(1))
            tarih, maddeler = toplanti(_PDF_DIPNOT.sub("\n", pdf_metni(getir(belge))))
        if not maddeler and (m := re.search(r"Başkan Vekilini seçmek üzere.*?(\d{1,2} \w+ \d{4})", bosluk(metin))):
            tarih = tarih_cevir(m.group(1))
            maddeler = [{"tur": "seçim", "birim": "", "konu": "Belediye Başkan Vekili Seçimi"}]
        if tarih and maddeler:
            sonuc[tarih] = {"tarih": tarih, "kaynak_url": y["link"], "belge": belge, "maddeler": maddeler}
    return sorted(sonuc.values(), key=lambda t: t["tarih"], reverse=True)
