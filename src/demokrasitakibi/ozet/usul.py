"""Özetten toplantı usulüne ait adları çıkarma: toplantıyı yöneten, kâtipler, imzalar, oy listesi.

Bu adlar kararın ne olduğunu anlatmaz; metnin sonundaki imza bloğundan özete sızabiliyor.
"""
from __future__ import annotations

import re

from .denetim import cumleler

_AD = r"[A-ZÇĞİÖŞÜ][\w'’.çğıöşüâîû-]*"
_KATIP = r"(?:[Dd]ivan |[Mm]eclis )?[Kk][aâ]tip"
# Tümüyle usulden ibaret cümle (özetin ilk cümlesi hiç atılmaz)
_CUMLE = [re.compile(p) for p in (
    r"^(?:Toplantıyı|Meclisi|Oturumu|Görüşmeyi|Görüşmeleri|Meclis toplantısını)\s[^;:]*\syönetti\.$",
    r"^(?:Toplantıya|Meclise|Oturuma)\s[^;:]*\sbaşkanlık (?:etti|yaptı)\.$",
    rf"^(?:Toplantının|Meclisin|Oturumun|Toplantıda|Oturumda|Mecliste) (?:{_KATIP})\w*\s[^;:]*\.$",
    rf"^(?:Toplantıda|Oturumda|Mecliste)\s[^;:]*\s{_KATIP}\w*(?: olarak)?(?: (?:görev yaptı|yer aldı|bulundu))?\.$",
    rf"^Karar(?:da|ı|ın altında)\s[^;:]*{_KATIP}[^;:]*\.$",
    r"^Karar(?:da|ın altında)\s[^;:]*\s(?:imza\w*|ad(?:ı|ları)) (?:da )?(?:var|yer alıyor|bulunuyor|geçiyor)\.$",
    r"^Kararı\s[^;:]*\simzaladı\.$",
    r"^(?:Kararı alan meclis|Karara katılan\w*|Toplantıya katılan\w*)[^.]*\.$",
    r"^(?:Ret|Kabul|Karşı) oyu? (?:veren|kullanan)\w*\b.*\.$",
    rf"^(?:(?:Bu|Karara|Bu karara|Bu sonuca|Teklife|Üyeler|Meclis üyeleri|Meclis üyesi|{_AD}|ve|ile)[,\s]+)+"
    r"(?:bu sonuca |bu karara |karara |buna |teklife )?(?:da )?(?:ret oyu|karşı oy|kabul oyu) (?:verdi|kullandı)\.$",
)]
# "Belediye Başkanı Gazi Şahin": kesme işaretli sözcük (önceki sözcüğün eki) ada dahil değildir
_YONETEN = (r"(?:(?:Belediye |Meclis )?(?:1\. |2\. )?Başkan(?:ı|vekili)?(?: [Vv]ekili)? )?"
            r"(?:[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]*\.? ){1,2}[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]+")
_YONETTIGI = rf"{_YONETEN}(?: başkanlığındaki|['’]\w+ (?:başkanlık ettiği|yönettiği|başkanlığındaki))"
_EK = [(re.compile(p), y) for p, y in (
    (r"[;,] ?(?:[Rr]et|[Kk]arşı|[Kk]abul) oyu? (?:veren|kullanan)\w*:[^;]*?\.$", "."),
    (rf"; (?:(?:toplantının|oturumun|kararın) [^;]*)?{_KATIP}[^;]*\.$", "."),
    (rf", kararı {_KATIP}[^;,]*\simzaladı\.$", "."),
    (rf", kararda [^;,]*{_KATIP}[^;,]*\.$", "."),
    (r"[;,] (?:meclise|toplantıya)\s[^;:,]*\sbaşkanlık etti\.$", "."),
    (r"[;,] (?:toplantıyı|meclisi|görüşmeyi|oturumu)\s[^;:,]*\syönetti\.$", "."),
    (rf",? ?{_YONETTIGI} (?:toplantıda|oturumda|(?:belediye )?mecliste),? ", " "),
    (r"^ ?Karar,? (?:alındı|kabul edildi); (?=\w)", ""),
    (rf"{_YONETTIGI} (?=(?:belediye )?meclis)", ""),
)]


def usul_temizle(ozet: str) -> str:
    """Toplantıyı yöneten, kâtip, imza ve oy listesi adlarını özetten çıkarır; başka bir şeye dokunmaz."""
    cs = cumleler(ozet)
    if not cs or " ".join(cs) != ozet:
        return ozet
    kalan = [cs[0]] + [c for c in cs[1:] if not any(p.search(c) for p in _CUMLE)]
    yeni = []
    for c in kalan:
        for p, y in _EK:
            c = p.sub(y, c)
        c = c.strip()
        if yeni and c in ("Karar alındı.", "Karar kabul edildi."):
            continue
        yeni.append(c[:1].replace("i", "İ").replace("ı", "I").upper() + c[1:])
    return " ".join(yeni)
