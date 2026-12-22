"""Beykoz: belediye meclis kararlarını yayımlamıyor, yalnız gündemleri yayımlıyor.

"Meclis Gündemi" sayfası (Haziran 2025'ten bugüne) toplantı başına bir Word belgesine bağlanır.
Belgede bölümler (SEÇİMLER, TEKLİFLER, RAPORLAR, GÜNDEMDE OLMAYAN MÜDÜRLÜK TEKLİFLERİ) altında
"1-Görev ve Çalışma Yönetmeliği hakkındaki …" biçiminde numaralı maddeler bulunur.
Sonuç (kabul/ret) belgelerde yazmaz; bu yüzden maddeler karar değil, gündem maddesi olarak okunur.
"""
from __future__ import annotations

import re
import time
from typing import Callable

from ..gundem import GundemMaddesi
from ..kayit import mahalleler
from ..mahalle import mahalle_bul
from ..metin import bosluk, docx_metni, tarih_cevir
from .ortak import baglantilar

KAYNAK = "https://www.beykoz.bel.tr/kurumsal/meclis/meclis-gundemi"

_TARIH = re.compile(r"TOPLANTI TARİH VE GÜNÜ\s*:\s*(\d{1,2}\s+\S+\s+\d{4})")
# "TEKLİFLER:", "2-KOMİSYON SEÇİMLERİ:" — tek satırda, büyük harf, iki noktayla biter
_BOLUM = re.compile(r"^(?:\d{1,2}\s*-\s*)?([A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ ]+?)\s*:$")
_MADDE = re.compile(r"^(?:(\d{1,3})\s*[-.)]|([a-zçğıöşü])\))\s*(\S.*)$")
_ACILIS = re.compile(r"(?i)^(?:açılış ve yoklama|.*tutana(?:ğı|kları)n[ıi]n oylanması)\W*$")


def maddeler(metin: str, kaynak_url: str = "") -> list[GundemMaddesi]:
    """Gündem belgesinin maddeleri; açılış, yoklama ve tutanak oylaması alınmaz.

    `sira` belge içindeki sıradır (belgedeki numaralar her bölümde 1'den başlar).
    """
    m = _TARIH.search(metin)
    tarih = tarih_cevir(m.group(1)) if m else None
    if not tarih:
        raise ValueError(f"Gündemin toplantı tarihi okunamadı: {kaynak_url}")
    sonuc: list[GundemMaddesi] = []
    bolum, basladi = "", False
    for satir in metin[m.end():].splitlines():
        satir = bosluk(satir)
        if b := _BOLUM.match(satir):
            bolum, basladi = b.group(1), True
        elif e := _MADDE.match(satir):
            govde, basladi = e.group(3), True
            sonuc.append(GundemMaddesi(tarih=tarih, sira=len(sonuc) + 1, metin=govde,
                                       kaynak_url=kaynak_url, bolum=bolum))
        elif satir.startswith("-"):
            govde = satir.lstrip("- ")
            if govde and not _ACILIS.match(govde):
                sonuc.append(GundemMaddesi(tarih=tarih, sira=len(sonuc) + 1, metin=govde,
                                           kaynak_url=kaynak_url, bolum=bolum))
        elif satir and basladi and sonuc:  # satıra bölünmüş maddenin devamı
            sonuc[-1].metin += " " + satir
    return sonuc


# "… hakkındaki Fen İşleri Müdürlüğünün teklifi. (2025-38769)", "… hakkındaki Hukuk Komisyonu Raporu."
_TEKLIF = re.compile(r"^(.+)\s+hakk[ıi]ndaki\s+(.+?Müdürlüğü)n[üu]n\s+teklifi\W*(?:\([\d\s-]+\))?\W*$", re.I)
_RAPOR = re.compile(r"^(.+)\s+hakk[ıi]ndaki\s+(.+?)\s+raporu\W*$", re.I)
# Belediyenin gündemlerde kullandığı eski/yanlış yazımlar → bugünkü mahalle adı (yalnız Beykoz için)
_YAZIM = [(re.compile(r"\bMahalll"), "Mahall"), (re.compile(r"\bCumhuriyetköy\b"), "Cumhuriyet"),
          (re.compile(r"\bPoyraz(?= Mah)"), "Poyrazköy"), (re.compile(r"\bİsaklı\b"), "İshaklı")]


def _kayit(m: GundemMaddesi) -> dict:
    """tohum/gundem/ biçimindeki madde: tür, birim, konu, mahalleler."""
    if e := _TEKLIF.match(m.metin):
        tur, (konu, birim) = "teklif", e.groups()
    elif e := _RAPOR.match(m.metin):
        tur, (konu, birim) = "rapor", e.groups()
    else:
        tur, konu, birim = ("seçim" if "SEÇİM" in m.bolum else "teklif"), m.metin.rstrip(" ."), ""
    metin = m.metin
    for rx, yeni in _YAZIM:
        metin = rx.sub(yeni, metin)
    mah = mahalle_bul(metin, mahalleler("istanbul-beykoz"))
    # Belgedeki numaralar her bölümde yeniden başladığı için `sira` yazılmaz
    return {"tur": tur, "birim": birim, "konu": konu, **({"mahalleler": mah} if mah else {})}


def gundemler(getir_metin: Callable[[str], str] | None = None, getir: Callable[[str], bytes] | None = None,
              kaynak: str = KAYNAK, bekleme: float = 0.5) -> list[dict]:
    """Sayfadaki bütün toplantı gündemleri, tohum/gundem/ biçiminde (yeniden eskiye)."""
    from .. import http
    getir_metin, getir = getir_metin or http.get_text, getir or http.get
    toplantilar = []
    for adres, _ in baglantilar(getir_metin(kaynak), kaynak, r"MECLIS-GUNDEMI[^/]*\.docx"):
        ms = maddeler(docx_metni(getir(adres)), adres)
        if ms:
            toplantilar.append({"tarih": ms[0].tarih, "kaynak_url": kaynak, "belge": adres,
                                "maddeler": [_kayit(m) for m in ms]})
        time.sleep(bekleme)
    return sorted(toplantilar, key=lambda t: t["tarih"], reverse=True)
