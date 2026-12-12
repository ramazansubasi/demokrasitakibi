"""Beşiktaş Belediyesi: sitenin kullandığı açık JSON API.

Kaynak: https://webbackend.besiktasplus.app/api/councilDecisions/list
(www.besiktas.bel.tr/kurumsal/belediye-meclisi/meclis-kararlari/ sayfası bunu okur).
2 Aralık 2026'da incelendi: 1.145 karar, 2006–2026, her karar için bir PDF.

Kayıt biçimi (alan adındaki yazım hatası kaynağın kendisinde):
    {"data": [{"year": 2026, "months": [{"month": 1, "monthName": "Ocak",
      "decinions": [{"id": 1188, "title": "2026-1", "fileUrl": "https://...pdf"}]}]}]}

Listede gün yok; tarih ve konu PDF metninden çıkarılır (topla.py).

2006–2015 aylarında PDF yok (`fileUrl` boş): o ayın bütün kararları `content` alanında,
HTML olarak, "2015/1 SAYILI KARAR:", "KARAR 2014/8 :", "2011 / 11 Karar" gibi kalın
başlıklarla art arda duruyor. Bunlar başlıklardan karar karar bölünür
(`kaynak_id` = "<ay kaydının id'si>#<yıl>/<no>"). Önceden bu ay kayıtları metinsiz,
tek kayıt olarak havuza giriyordu (90 kayıt); tohum/istanbul-besiktas.json.gz onları
siler ve yerlerine bölünmüş kararları koyar.
"""
from __future__ import annotations

import re
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor
from .ortak import html_metin

AYLAR = {"ocak": 1, "0cak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "mayis": 5,
         "haziran": 6, "temmuz": 7, "ağustos": 8, "agustos": 8, "eylül": 9, "eylul": 9, "ekim": 10,
         "kasım": 11, "kasim": 11, "aralık": 12, "aralik": 12}
_AY = "|".join(sorted(AYLAR, key=len, reverse=True))
# "05 OCAK 2015", "02. 0CAK.2008", "10. NİSAN .2008", "08.09.2006", "11.05.2007"
TARIH = re.compile(rf"(\d{{1,2}})\s*\.?\s*(?:({_AY})|(\d{{1,2}}))\s*\.?\s*(\d{{4}})", re.I)
GUCLU = re.compile(r"<strong\b[^>]*>(.*?)</strong>", re.S | re.I)
BASLIK_NO = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*/\s*(\d{1,4})(?!\d)")


def _kucuk(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def tarih_oku(s: str) -> str | None:
    """Metindeki ilk gün-ay-yıl tarihini ISO biçiminde döndürür."""
    for m in TARIH.finditer(s or ""):
        gun, ay_ad, ay_no, yil = m.groups()
        ay = AYLAR.get(_kucuk(ay_ad)) if ay_ad else int(ay_no)
        if ay and 1 <= ay <= 12 and 1 <= int(gun) <= 31 and 1990 <= int(yil) <= 2100:
            return f"{yil}-{ay:02d}-{int(gun):02d}"
    return None


def toplanti_tarihi(metin: str) -> str | None:
    """"Belediye Meclisimizin 05 OCAK 2015 tarihli …" ifadesindeki toplantı tarihi."""
    m = re.search(r"Meclis\w*\s+(.{4,30}?)\s+(?:tarih|günlü|\w+\s+dönemi)", metin[:400], re.I)
    return tarih_oku(m.group(1)) if m else None


def icerik_bol(icerik: str) -> list[dict]:
    """Bir ayın HTML `content` alanını kararlara böler: [{yil, no, metin, tarih}].

    Karar başlığı, içinde "karar" geçen ve yıl/no taşıyan kısa bir kalın satırdır.
    Yalnızca oturum tarihini veren kalın satırlar ("5 Ekim 2009 Meclis Kararları")
    metne katılmaz; tarihi, metninde tarih bulunmayan kararlar için kullanılır.
    """
    parcalar, simdiki, oturum = [], None, None
    on_metin: list[str] = []
    konum = 0
    for m in list(GUCLU.finditer(icerik or "")) + [None]:
        ara = icerik[konum:m.start() if m else len(icerik)]
        (simdiki["html"] if simdiki else on_metin).append(ara)
        if m is None:
            break
        konum = m.end()
        yazi = html_metin(m.group(1)).replace("\n", " ")
        no = BASLIK_NO.search(yazi)
        if no and len(yazi) <= 90 and "karar" in _kucuk(yazi):
            oturum = tarih_oku(yazi[:no.start()]) or oturum
            simdiki = {"yil": int(no.group(1)), "no": int(no.group(2)), "html": [], "oturum": oturum}
            parcalar.append(simdiki)
        elif len(yazi) <= 60 and "meclis karar" in _kucuk(yazi):
            oturum = tarih_oku(yazi) or oturum
        else:
            (simdiki["html"] if simdiki else on_metin).append(m.group(0))
    # İlk kalın başlıktan önceki metin: numaralar satır başında olabilir ("2009/15 Belediye …")
    metin = html_metin("".join(on_metin))
    ilk = SATIR_NO.match(metin)
    if ilk:
        parcalar.insert(0, {"yil": int(ilk.group(1)), "no": int(ilk.group(2)), "html": [metin[ilk.end():]],
                            "oturum": None, "duz": True})
    elif not parcalar:  # başlıksız, numarasız ay: tek karar
        return [{"yil": None, "no": None, "metin": metin, "tarih": toplanti_tarihi(metin) or tarih_oku(metin)}] if metin else []
    sonuc, onceki, gorulen = [], None, set()
    for p in parcalar:
        # Bazı aylarda sonraki kararların numarası kalın değil, satır başında düz yazı ("2009/16 Belediye …")
        ham = "".join(p["html"]) if p.get("duz") else html_metin("".join(p["html"]))
        for yil, no, metin in _satir_bol(p["yil"], p["no"], ham):
            # Kaynakta aynı karar iki kez yazılmış olabilir (2014/110): aynı numara ve aynı metin
            imza = (yil, no, re.sub(r"\W", "", _kucuk(metin)))
            if not metin or imza in gorulen:
                continue
            gorulen.add(imza)
            # Tarihi yazmayan karar, aynı oturumda önceki kararla aynı gün alınmıştır
            onceki = toplanti_tarihi(metin) or p["oturum"] or onceki
            sonuc.append({"yil": yil, "no": no, "metin": metin, "tarih": onceki})
    return sonuc


SATIR_NO = re.compile(r"^(?:KARAR\s*)?((?:19|20)\d{2})\s*/\s*(\d{1,4})\b\s*(?:Nolu|NOLU|SAYILI|Sayılı|KARAR|Karar)?\s*:?\s*", re.M)


def _satir_bol(yil: int, no: int, metin: str) -> list[tuple[int, int, str]]:
    """Metni, satır başındaki aynı yıla ait karar numaralarından böler."""
    parca, bas, simdiki = [], 0, (yil, no)
    for m in SATIR_NO.finditer(metin):
        y, n = int(m.group(1)), int(m.group(2))
        if y != yil or (y, n) == simdiki and m.start() == 0:
            continue
        parca.append((*simdiki, metin[bas:m.start()].strip()))
        simdiki, bas = (y, n), m.end()
    parca.append((*simdiki, metin[bas:].strip()))
    return parca


class BesiktasAdaptor(Adaptor):
    API = "https://webbackend.besiktasplus.app/api/councilDecisions/list"
    SAYFA = "https://www.besiktas.bel.tr/kurumsal/belediye-meclisi/meclis-kararlari/"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        d = self.getir(self.ayarlar.get("api", self.API))
        self._imzalar: set = set()  # iki ayda birden yazılmış aynı karar (2014/110) bir kez alınır
        # Kaynak yılları yeniden eskiye, ayları ve kararları eskiden yeniye veriyor;
        # artımlı toplama için hepsini yeniden eskiye çeviriyoruz.
        for yil in sorted(d.get("data", []), key=lambda y: y.get("year") or 0, reverse=True):
            for ay in sorted(yil.get("months", []), key=lambda a: a.get("month") or 0, reverse=True):
                kararlar = ay.get("decinions") or ay.get("decisions") or []
                for r in sorted(kararlar, key=lambda r: r.get("id") or 0, reverse=True):
                    if not r.get("fileUrl") and r.get("content"):
                        yield from self.ay_kararlari(yil.get("year"), ay.get("month"), r)
                        continue
                    baslik = (r.get("title") or "").strip()
                    m = re.search(r"-\s*(\d+)\s*$", baslik)
                    url = r.get("fileUrl") or ""
                    yield Karar(
                        belediye=self.belediye,
                        kaynak_id=str(r["id"]),
                        baslik=f"Meclis Kararı {baslik}",
                        karar_no=int(m.group(1)) if m else None,
                        kaynak_url=self.SAYFA,
                        belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])] if url else [],
                        ham={"yil": yil.get("year"), "ay": ay.get("month"), **r},
                    )

    def ay_kararlari(self, yil, ay, r: dict) -> Iterator[Karar]:
        """PDF'siz ay kaydı: `content` içindeki kararlar ayrı ayrı (yeniden eskiye)."""
        gorulen: dict[str, int] = {}
        kararlar = []
        for n, p in enumerate(icerik_bol(r["content"]), 1):
            imza = (p["yil"], p["no"], re.sub(r"\W", "", _kucuk(p["metin"])))
            if p["no"] is not None and imza in self._imzalar:
                continue
            self._imzalar.add(imza)
            anahtar = f"{p['yil']}/{p['no']}" if p["no"] is not None else str(n)
            gorulen[anahtar] = gorulen.get(anahtar, 0) + 1
            if gorulen[anahtar] > 1:
                anahtar += f"-{gorulen[anahtar]}"
            kararlar.append(Karar(
                belediye=self.belediye,
                kaynak_id=f"{r['id']}#{anahtar}",
                baslik=f"Meclis Kararı {p['yil']}-{p['no']}" if p["no"] is not None else "Meclis Kararı",
                tarih=p["tarih"],
                karar_no=p["no"],
                metin=p["metin"],
                kaynak_url=self.SAYFA,
                ham={"yil": yil, "ay": ay, "id": r["id"]},
            ))
        yield from reversed(kararlar)
