"""Ankara Büyükşehir Belediyesi: karar listesi (HTML tablo) ve karar başına Word belgesi.

Kaynak: https://www.ankara.bel.tr/meclis/kararlar?page=1 (24.12.2026: 1.218 sayfa, 24.211 karar,
yeniden eskiye). Sütunlar: tarih, karar no, sonucu da içeren tek cümlelik özet, belge bağlantısı.

Tarih ve karar no belgenin başındaki "Karar No: 967 ... 13.08.2020" satırından denetlenir. Her birleşimin
ilk kararı önceki birleşimin tutanak özetini onaylar; belgeye eklenen tutanak özeti (o günkü bütün
gündem) kararın metni değildir, alınmaz: yoksa karar onlarca ilgisiz mahalleye bağlanırdı.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, norm, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

_HUCRE = re.compile(r"(?is)<td\b[^>]*>(.*?)</td>")
TARIH = r"\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4}"
BASLIK = re.compile(r"Karar\s*No\s*[:.]?\s*(\d{1,4})\b\s*(\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4})?", re.I)
_TUTANAK = re.compile(r"ANKARA\s+BÜYÜKŞEHİR\s+BELEDİYE(?:Sİ)?\s+MECLİSİ\s+(?:OLAĞAN\s*ÜSTÜ|OLAĞANÜSTÜ|OLAĞAN)\s+TOPLANTISI\s+"
                      r"BİRLEŞİM|TUTANAK\s+ÖZETİ\s*\n")


def _tarih(s: str | None) -> str | None:
    return tarih_cevir(re.sub(r"\s", "", s)) if s else None


def _yazi(s: str) -> str:
    return bosluk(html.unescape(re.sub(r"<[^>]+>", " ", s)))


class AnkaraBBAdaptor(Adaptor):
    LISTE = "https://www.ankara.bel.tr/meclis/kararlar?page={}"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen: dict[str, str] = {}
        sayfa = son = 1
        while sayfa <= son:
            s = self.getir_metin(self.LISTE.format(sayfa))
            son = max([son, *(int(x) for x in re.findall(r"[?&](?:amp;)?page=(\d+)", s))])
            satirlar = [(h, x) for x in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", s) if len(h := _HUCRE.findall(x)) >= 3]
            if not satirlar:   # hata sayfası: atlanırsa 20 karar sessizce eksik kalırdı
                raise RuntimeError(f"{self.LISTE.format(sayfa)}: karar tablosu yok")
            for h, satir in satirlar:
                if not (tarih := tarih_cevir(_yazi(h[0]))):
                    continue
                no, ozet = _yazi(h[1]), _yazi(h[2])
                url = re.search(r'href="([^"]+)"', satir)
                url = html.unescape(url.group(1)).strip() if url else ""
                dosya = url.rsplit("/", 1)[-1]
                kid = f"{tarih}/{no or dosya}"
                if kid in gorulen:
                    if gorulen[kid] == ozet:   # aynı karar iki kez girilmiş ya da toplama sırasında liste kaymış
                        continue
                    kid += "/" + (dosya or str(len(gorulen)))   # iki ayrı karara aynı numara verilmiş
                    if kid in gorulen:
                        continue
                gorulen[kid] = ozet
                yield Karar(belediye=self.belediye, kaynak_id=kid, tarih=tarih,
                            karar_no=int(no) if no.isdigit() else None, baslik=ozet, konu=ozet,
                            metin=ozet,   # belgesi silinmiş (404) kararlar da özetiyle kaydedilsin
                            kaynak_url=url or self.LISTE.format(sayfa),
                            belgeler=[Belge(url=url, dosya_adi=dosya)] if url else [], ham={"ozet": ozet})
            sayfa += 1

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        ozet = karar.ham["ozet"]
        metin = metin.removeprefix(norm(ozet)).lstrip()
        if re.search(r"tutanak\s+özet", karar.konu, re.I) and (m := _TUTANAK.search(metin, 200)):
            metin = metin[:m.start()]
        if len(metin.strip()) < 60:   # belgesi olmayan (12) ya da siteden silinmiş (32) kararlar
            karar.metin = ozet
            return [karar]
        m = BASLIK.search(metin[:900])
        if m:
            karar.ham["belge_no"] = no = int(m.group(1))
            karar.ham["belge_tarihi"] = t = _tarih(m.group(2))
            uyuyor = ozet_uyumu(ozet, metin) >= 0.6
            if no != karar.karar_no and not uyuyor and len(ozet) > 20:   # listede başka kararın belgesi bağlı
                karar.metin = ozet
                karar.ham["yanlis_belge"] = True
                return [karar]
            karar.karar_no = no
            if not uyuyor and not re.search(r"tutanak", ozet, re.I):   # listeye başka kararın özeti yazılmış
                govde = bosluk(re.split(r"K\s*A\s*R\s*A\s*R\b\W*", metin, maxsplit=1)[-1])
                if g := re.match(r"(.{20,500}?)\s*,?\s*(?:Ankara\s+)?Büyükşehir\s+Belediye(?:si)?\s+Meclisi", govde):
                    karar.konu = karar.baslik = g.group(1)
            # Birleşim tarihi üç yerde yazar: liste, belge başlığı, metin. Başlık, diğer ikisi birleşmedikçe geçerlidir
            g = re.search(r"Meclisinin\s*(" + TARIH + r")\s*tarih\w*\s+(?:\w+\s+)?(?:toplantı|birleşim)", metin)
            if t and not (g and _tarih(g.group(1)) == karar.tarih):
                karar.tarih = t
        karar.metin = metin
        return [karar]


def _kucuk(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def ozet_uyumu(ozet: str, metin: str) -> float:
    """Listedeki özetin sözcük ve sayılarının belgede geçme oranı: liste satırına yanlış belge bağlanmış mı?"""
    s = set(re.findall(r"\w{4,}|\d+", _kucuk(re.split(r"oylan|oybirli|oy ?çok", ozet)[0])))
    s -= {"ilişkin", "komisyonu", "raporu", "önceki"}
    m = _kucuk(metin)
    return sum((x if x.isdigit() else x[:6]) in m for x in s) / len(s) if s else 1.0
