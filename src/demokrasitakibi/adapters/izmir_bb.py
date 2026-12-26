"""İzmir Büyükşehir Belediyesi: "Tarihe göre karar getir" JSON listesi, 1999'dan bugüne ~33.500 karar.

2008'e kadar yalnız karar özeti, 2009-2025 arasında özet ve tam metin (HTML), 2025 sonundan beri karar başına PDF
vardır. Sunucu bir kaydı komşu sayfada yineleyebilir; kayıtlar `KararId` ile ayıklanır.
"""
from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .ankara_ilceler import TARIH
from .base import Adaptor
from .izmir_ilceler import garip_harf, ilk_cumle, imzasiz
from .ortak import html_metin

SITE = "https://www.izmir.bel.tr"
_BUYUK = "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ"
_NO = r"Karar\s*No\s*[:;.]*\s*\d{5,}\s*[.-]\s*105\s*[.-]\s*0\d\s*[.,/-]\s*(\d{1,4})\b"
# Kaynağın 2009-2018 metinlerinde "ç" ve "ö" büyük yazılmış: "ilÇesi", "gÖrülen", "1/1000 ÖlÇekli"
_KUCUK_BASLAR = re.compile(r"\b[ÇÖ](?=(?:lçekli|lçek|ngör|nce(?:ki|den|likle)?\b|deme|denek|denme|zellikle|erçeve|ıkarıl|ıkan|eşitli|ok\b|"
                           r"alış|öz[üm]|izgi|evre(?:si|sin|yolu)|rneği|neri(?:len|si|nin)|nem))")


def harf_duzelt(s: str) -> str:
    s = garip_harf(s)
    s = re.sub(r"(?<=[a-zçğıöşü])[ÇÖ]|(?<![A-Za-zÇĞİÖŞÜçğıöşü])(?<=[A-ZÇĞİÖŞÜ])[ÇÖ](?=[a-zçğıöşü])",
               lambda m: m.group(0).lower(), s)
    s = re.sub(rf"\b([{_BUYUK}])([ÇÖ])(?=[a-zçğıöşü])", lambda m: m.group(1) + m.group(2).lower(), s)
    return re.sub(r"(?<=[a-zçğıöşü\d] )" + _KUCUK_BASLAR.pattern, lambda m: m.group(0).lower(), s)


def _imza_kes(metin: str) -> str:
    """PDF'lerin sonundaki başkan ve kâtip adlarını atar: imza unvanından önceki son cümlede biter."""
    bas = max(len(metin) - 2500, 0)
    m = re.search(r"Divan\s+K[âa]tibi|Meclis\s+Başkan(?:ı|\s+Vekili)\s*\n|Başkan\s+Vekili\s*\n", metin[bas:])
    if not m:
        return imzasiz(metin)
    son = max((x.end() for x in re.finditer(r"[.:;)”\"](?=\s*\n)", metin[:bas + m.start()])
               if not re.search(r"\bDr\s*\.$", metin[max(x.end() - 6, 0):x.end()])), default=0)
    return metin[:son].strip() if son > 100 else metin[:bas + m.start()].strip()


def _gun(s: str | None) -> str | None:
    """`/Date(ms)/`, Türkiye saatiyle."""
    m = re.search(r"-?\d+", s or "")
    return (datetime(1970, 1, 1) + timedelta(milliseconds=int(m.group(0)), hours=3)).date().isoformat() if m else None


def bb_konu(metin: str) -> str:
    """Komisyon raporunun girişini ("... tarihli toplantısında incelendi.") atlayıp kararın konusunu verir."""
    t = re.sub(r"(?s)^.{0,200}?MECLİS\s+KARARI\s*", "", metin)
    if m := re.search(r"(?s)Önergesi(?:nde|de)?\s*;\s*[“\"']*(.{40,})", t[:3000]):
        t = m.group(1)
    elif m := re.search(r"(?s)toplantısında\s+incelen(?:di|miştir|miş\s+olup)\s*[.;]\s*(.{40,})", t[:4000]):
        t = m.group(1)
    if re.match(r"\s*İlgi\b", t):   # "İlgi : a) ... tarihli ve ... sayılı yazısı."
        t = re.sub(r"(?si)^\s*İlgi.*(?:yazısı|yazımız|yazı|kararı|dilekçesi?|e-posta)\s*[.;]?\s*\n", "", t[:1500], count=1) + t[1500:]
    c = ilk_cumle(t, 1200)
    c = re.split(r"[;,]\s*(?=(?:söz konusu|bahse konu)\b|[^;,]{0,90}Komisyon\w*ca\b)", c)[0]
    kisa = re.sub(r"^.{10,400}?(?:kabul edilen|uygun (?:görülen|bulunan)|iletilen)\s*[;,]\s*", "", c)
    c = (kisa if len(kisa) > 40 else c).strip(" .;,")
    if len(c) > 320:
        c = c[:320].rsplit(" ", 1)[0] + "…"
    return {"i": "İ", "ı": "I"}.get(c[:1], c[:1].upper()) + c[1:]


class IzmirBBAdaptor(Adaptor):
    yeniden_eskiye = True
    LISTE = SITE + "/tr/IbbMeclisi/TariheGoreKararGetirJS?draw=1&start={}&length=100&yil={}&ay=&gun=&txtSozcuk=&txtKararNo="

    def kararlari_listele(self) -> Iterator[Karar]:
        gorulen: set[int] = set()
        for yil in range(date.today().year, 1998, -1):
            bas, toplam, kayitlar = 0, 1, []
            while bas < toplam:
                d = self.getir(self.LISTE.format(bas, yil))
                toplam = int(d.get("recordsFiltered") or d.get("recordsTotal") or 0)
                if not d["data"]:
                    break
                kayitlar += d["data"]
                bas += 100
            for k in sorted(kayitlar, key=lambda k: (_gun(k["KararTarihi"]) or "", k["KararNo"] or 0, k["KararId"]), reverse=True):
                if k["KararId"] not in gorulen:
                    gorulen.add(k["KararId"])
                    if karar := self.kayit(k):
                        yield karar

    def kayit(self, k: dict) -> Karar | None:
        ham_ozet, detay = k["KararOzet"] or "", k["KararDetay"] or ""
        ozet = re.sub(r"^[\s.;,-]+", "", harf_duzelt(bosluk(html_metin(ham_ozet))))
        metin = imzasiz(harf_duzelt(re.sub(r"^\s*MECLİS\s+KARARI\s*", "", html_metin(detay)).strip()))
        belgeler = []
        for u in dict.fromkeys(re.findall(r'(?i)href="([^"]+\.pdf)"', ham_ozet)):
            u = urllib.parse.urljoin(SITE, html.unescape(u))
            belgeler.append(Belge(url=urllib.parse.quote(u, safe=":/%"), dosya_adi=urllib.parse.unquote(u.rsplit("/", 1)[-1])))
        if belgeler:
            ozet = ""
        no = k["KararNo"]
        if not no and (m := re.search(r"0\d\s*[.,]\s*(\d{1,4})", k["MeclisKarariAciklama"] or "")):
            no = m.group(1)
        if not (ozet or metin or belgeler):
            return None
        return Karar(belediye=self.belediye, kaynak_id=str(k["KararId"]), tarih=_gun(k["KararTarihi"]),
                     karar_no=int(no) if no else None, konu=(ozet or bb_konu(metin) if not belgeler else "")[:400],
                     baslik=ozet[:300], metin="\n\n".join(x for x in (ozet, metin) if x),
                     kaynak_url=f"{SITE}/tr/IbbMeclisi/KararDetayiGetir/{k['KararId']}", belgeler=belgeler, ham={})

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        """PDF'li kayıtlar: başlık kutusundaki numara ve tarih geçerlidir; bir dosyada birkaç karar olabilir."""
        metin = garip_harf(metin)
        if not karar.belgeler:
            karar.metin = metin
            return [karar]
        baslar = list(re.finditer(_NO, metin))
        if not baslar:
            karar.metin = _imza_kes(re.sub(r"(?s)^.{0,400}?MECLİS\s+KARARI\s*", "", metin))
            karar.konu = karar.baslik = bb_konu(metin)
            return [karar]
        sonuc: list[Karar] = []
        for i, m in enumerate(baslar):
            p = metin[m.end():baslar[i + 1].start() if i + 1 < len(baslar) else len(metin)]
            no = int(m.group(1))
            t = re.search(r"Karar\s*Tarihi\s*[:;.]*\s*(" + TARIH + ")", p[:600])
            govde = re.sub(r"(?s)^.{0,600}?MECLİS\s+KARARI\s*", "", p) if t else p
            govde = _imza_kes(re.sub(r"\s*T\s*\.\s*C\s*\.?\s*İZMİR BÜYÜKŞEHİR BELEDİYESİ[\s\w/]*$", "", govde))
            if sonuc and sonuc[-1].karar_no == no:
                sonuc[-1].metin += "\n" + govde
                continue
            if len(baslar) == 1 and karar.karar_no and karar.karar_no != no:   # belgede önceki kararın numarası unutulmuş
                karar.ham["belge_no"], no = no, karar.karar_no
            konu = bb_konu(govde)
            sonuc.append(replace(karar, kaynak_id=karar.kaynak_id if len({x.group(1) for x in baslar}) == 1 else f"{karar.kaynak_id}#{no}",
                                 karar_no=no, tarih=tarih_cevir(re.sub(r"\s", "", t.group(1))) if t else karar.tarih,
                                 konu=konu, baslik=konu, metin=govde))
        return sonuc
