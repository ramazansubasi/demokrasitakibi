"""Karar metinlerinden kişilerin cep telefonu numaralarını siler.

Bilirkişi, muhtarlık ve komisyon listelerinde kişilerin cep telefonu yazabiliyor. Numara ve hemen
önündeki "Tel", "Gsm" gibi etiketi silinir; ad, adres ve kararın geri kalanı aynen kalır:

    "1. Ali VELİ 0532 000 00 00 2. Ayşe CAN" → "1. Ali VELİ 2. Ayşe CAN"
    "1- Ali VELİ - Tel 532 000 00 00"        → "1- Ali VELİ"

Sabit hatlara, belediyelerin kendi hatlarına ve evrak, adres, bütçe numaralarına dokunulmaz. Bu
yüzden başında 0 ya da +90 olmayan sayı ancak telefon etiketi taşıyorsa cep telefonu sayılır. Telefon
sütunlu isim listelerinde etiket yalnız başlıktadır; orada, ardından bir ad gelen bitişik 10 haneli
sayılar da (metinde en az üç taneyse) silinir.
"""
from __future__ import annotations

import re

_IZ = "\x00"
_KURUM = {"5524100600"}  # Bağcılar Belediyesi'nin internet sitesindeki kendi hattı

_GOVDE = r"5[0345]\d\s?\)?[\s./-]{0,3}\d{3}[\s.-]{0,3}\d{2}[\s.-]{0,3}\d{2}(?!\d)(?!\s*say[ıi]l[ıi])"
_ETIKET = (r"(?<![^\W\d_])(?:(?:cep|gsm|[iİıI]rt[iİıI]bat|[iİıI]let[iİıI][sşSŞ][iİıI]m)\s*)?(?:tel(?:efon)?(?:u|lar[ıi])?|gsm|cep|"
           r"[iİıI]let[iİıI][sşSŞ][iİıI]m)(?:\s*[-/]\s*faks)?(?:\s*(?:no|numaras[ıi]))?\s*[.:]*\s*")
_ON = r"(?:(?:\+\s?|00)?90[\s.-]{0,3})?\(?\s?0[\s.-]{0,2}\(?\s?|\+\s?90[\s.-]{0,3}\(?\s?"
_ON_SECIMLI = rf"\(?\s?(?:{_ON})?"
# "İletişim: 0532 … & 0216 …": yalnız cep silinir, etiket sabit hatta kalır
_CEP_SABIT = re.compile(rf"(?i)({_ETIKET}){_ON_SECIMLI}{_GOVDE}\s*[&,/;-]\s*(?=\(?0\s?\(?[234])")
_CEP = re.compile(rf"(?i)\(\s*(?:{_ETIKET})?(?:{_ON})(?P<c>{_GOVDE})\s*\)|(?:[-–,/]\s*)?{_ETIKET}\(?\s?(?:{_ON})?(?P<a>{_GOVDE})"
                  rf"|(?<![\w.,/])(?<!\d-)(?:{_ON})(?P<b>{_GOVDE})"
                  # "(539) 000 00 00": alan kodu ayraç içinde, başında 0 yok, etiket üst satırlarda (Urla)
                  r"|(?<![\w.,/])\((?P<d>5[0345]\d\)\s?\d{3}[\s.-]?\d{2}[\s.-]?\d{2})(?!\d)")
_ON_ELEME = re.compile(_GOVDE)  # kararların çoğunda yok; pahalı desen onlarda hiç çalışmaz
_BASLIK = re.compile(r"(?i)(?<=soyad[ıi])\s+(?:[iİıI]rt[iİıI]bat\s+)?telefon\s*(?:no|numaras[ıi])(?![^\W\d_])")
_SABIT = re.compile(r"(?<!\d)\(?0\s?\(?[234]\d\d\)?[\s-]?\d{3}[\s-]?\d\d[\s-]?\d\d(?!\d)")

_SUTUN = re.compile(r"(?i)(?<![^\W\d_])(?:telefon|gsm)")
_LISTEDE = re.compile(r"(?<![\w.,/:(-])(?<!no )(?<!No )(?<!NO )(?<!: )5[0345]\d{8}(?=\s+[^\W\d_]{2}|\s*$)")


def telefon_sil(s: str) -> str:
    """Metindeki cep telefonu numaralarını siler; numara yoksa metni aynen döndürür."""
    if not s or not _ON_ELEME.search(s):
        return s

    def sil(m: re.Match) -> str:
        return m[0] if re.sub(r"\D", "", m["a"] or m["b"] or m["c"] or m["d"]) in _KURUM else _IZ

    yeni = _CEP.sub(sil, _CEP_SABIT.sub(r"\1", s))
    if _SUTUN.search(s) and len(_LISTEDE.findall(yeni)) >= 3:
        yeni = _LISTEDE.sub(_IZ, yeni)
    if yeni == s:
        return s
    if not _SABIT.search(yeni):
        yeni = _BASLIK.sub("", yeni)  # sütunu boşalan liste başlığı
    z = _IZ
    yeni = re.sub(rf"[ \t]*{z}[ \t]*(?=[\n.,;:)]|$)", "", yeni)
    yeni = re.sub(rf"(^|\n){z}[ \t]*", r"\1", yeni)
    return re.sub(rf"[ \t]*{z}[ \t]*", " ", yeni)
