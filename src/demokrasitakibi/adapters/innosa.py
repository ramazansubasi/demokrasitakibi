"""Innosa e-belediye: kararları JSON arayüzüyle, tam metniyle veren belediyeler (İzmir: Konak, Karabağlar).

`<kaynak>/api/SorgulamaIslemleri/` altında `KararTarihBilgileri` toplantı günlerini, `KararBilgileri` (POST) bir
günün kararlarını, `KararBilgileriDetay` tek kararın HTML metnini verir. Bergama (2012-2024) ve Çeşme (1997-2012)
aynı yazılımı artık güncellemiyor; onların kayıtları `kayit_karari` ile bir kez tohuma alındı.
"""
from __future__ import annotations

import json
import re
from typing import Iterator

from ..http import post_json
from ..metin import bosluk
from ..models import Karar
from .base import Adaptor
from .izmir_ilceler import imzasiz, madde_konu
from .ortak import html_metin

_YOKLAMA = re.compile(r"görüşülmesine\s+geçil{1,2}di\s*\.?|(?:toplandı|toplanmıştır)\s*\.")
_BASLIK = re.compile(r"(?i)Karar\s*No\s*[:;.]*\s*[\d./-]+\s*")


_SORU = re.compile(r"(?i)(?:\b(?:m[iıuü]|m[iıuü]y[iıuü]z|m[iıuü]s[iıuü]n[iıuü]z|m[iıuü]d[iıuü]r|nedir|ne|kim|nerede|nasıl|kaç|var|olacak|neden|niye|niçin)|yor(?:uz|sunuz)?)$")


def isaret_duzelt(s: str) -> str:
    """Kaynağın veritabanında tırnak, kesme ve tire "?" olmuş ya da Windows-1252 kodunda kalmış."""
    s = re.sub("[\x80-\x9f]", lambda m: m.group().encode("latin-1").decode("cp1252", "ignore"), s)
    s = re.sub(r"(?<=\d)(\s?)m\?|(?<=\bbeher )m\?", r"\1m²", s)
    s = s.replace("Ba?kan", "Başkan").replace(" ?dare", " İdare")
    s = re.sub(r"(?<=[^\W\d_])\?\s(?=(?:n[iıuü]n|n?[dt][ae]n?|n[aeiıuü]|y[aeiıuü])\b)", "'", s)
    sonuc, son = [], 0
    for m in re.finditer(r"\?", s):
        i = m.start()
        once, sonra = s[i - 1:i] or " ", s[i + 1:i + 2] or " "
        if once == "?" or sonra == "?" or once.isspace() and sonra.isspace():
            yeni = "-" if once != "?" and sonra != "?" else '"'
        elif once.isspace() or once in "(:;,\"'":
            yeni = '"'
        elif sonra.isalpha():
            ek = re.match(r"(?i)[nydtlsaeıiuüâ]\w{0,8}\b", s[i + 1:]) and s[i + 1:i + 3] != "ER"
            yeni = ("'" if ek else "?") if once.isalnum() or once == "²" else '"'
        else:
            yeni = "?" if _SORU.search(s[max(0, i - 12):i]) else '"'
        sonuc += [s[son:i], yeni]
        son = i + 1
    return "".join(sonuc) + s[son:]


def karar_no(kayit: dict) -> tuple[int | None, int | None]:
    """(yıl, numara): "138", "73/2010", "2004/3-35" (birleşim-karar)."""
    s = kayit.get("KararNoTumu") or kayit.get("KararNo") or ""
    s = re.sub(r"/(20[012]\d)\d$", r"/\1", s)   # "64/20140"
    yil = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", s)
    if yil and "/" in s:
        s = s.replace(yil.group(1), "", 1)
    nolar = re.findall(r"\d+", s)
    return (int(yil.group(1)) if yil else None), (int(nolar[-1]) if nolar else None)


def govde(metin: str) -> str:
    """Karar metnini başlık kutusu, yoklama listesi ve imzalar olmadan döndürür."""
    bas = max([m.end() for m in _YOKLAMA.finditer(metin[:6000])][:2] + [m.end() for m in _BASLIK.finditer(metin[:900])], default=0)
    kalan = imzasiz(metin[bas:]) if bas < len(metin) - 60 else ""
    return kalan if len(kalan) > 60 else imzasiz(metin)


def kayit_karari(kayit: dict, belediye: str, kaynak_url: str) -> Karar:
    """Listedeki kaydı karara çevirir; metin ayrıntı kaydı eklenmişse (`Karar`) dolar."""
    kayit = {a: isaret_duzelt(d) if isinstance(d, str) else d for a, d in kayit.items()}
    yil, no = karar_no(kayit)
    tarih = (kayit.get("KararTarihi") or "")[:10]
    ham = {"no": kayit.get("KararNoTumu")}
    if tarih < "1950":     # kaynakta girilmemiş: 0001-01-01
        tarih = None
        ham |= {"tarih_bilinmiyor": True, "ay": str(yil)} if yil else {"tarih_bilinmiyor": True}
    metin = govde(re.sub(r"[ \t\xa0]+", " ", html_metin(kayit.get("Karar") or "")).strip())
    ozler = [bosluk(re.sub(r"<[^>]+>", " ", kayit.get(a) or "")).strip(" .-") for a in ("TeklifinOzu", "KararinOzu", "KonuAdi")]
    konu = max(ozler[:2], key=len) if max(map(len, ozler[:2])) > 12 else ozler[2] or madde_konu(metin)
    return Karar(belediye=belediye, kaynak_id=str(int(kayit["Id"])), tarih=tarih, karar_no=no, baslik=konu[:300], konu=konu[:400],
                 metin=metin or konu, kaynak_url=kaynak_url, ham=ham)


class InnosaAdaptor(Adaptor):
    yeniden_eskiye = True

    def __init__(self, *a, gonder=post_json, **kw):
        super().__init__(*a, **kw)
        self.gonder = gonder   # testlerde sahte fonksiyon
        self.api = self.ayarlar["kaynak"].rstrip("/") + "/api/SorgulamaIslemleri/"

    def gunler(self) -> list[str]:
        """Toplantı günleri, yeniden eskiye. Konak ayı önce yazıyor (12/3/2026), Karabağlar günü (3.12.2026)."""
        veri = [x["Tarih"] for x in self.getir(self.api + "KararTarihBilgileri?TurId=2")["Data"] if re.match(r"\d+[./]\d+[./]\d+", x["Tarih"])]
        uclu = [[int(x) for x in re.split(r"[./]", t.split()[0])] for t in veri]
        ay_once = any("/" in t for t in veri) and any(u[1] > 12 for u in uclu)
        return sorted({f"{u[2]:04d}-{u[0] if ay_once else u[1]:02d}-{u[1] if ay_once else u[0]:02d}" for u in uclu}, reverse=True)

    def kararlari_listele(self) -> Iterator[Karar]:
        for gun in self.gunler():
            model = json.dumps({"KararTarihi": gun, "KararNo": -1, "TurId": 2})
            gorulen: set[int] = set()
            for atla in range(0, 5000, 100):
                d = self.gonder(self.api + "KararBilgileri", {"Skip": atla, "Take": 100, "RequireTotalCount": True, "CustomModel": model})
                if d["Data"] is None:
                    raise RuntimeError(f"{self.api} {gun}: {d.get('Mesaj')}")
                for x in sorted(d["Data"], key=lambda x: -(karar_no(x)[1] or 0)):
                    if x["Id"] not in gorulen:
                        gorulen.add(x["Id"])
                        yield kayit_karari(x, self.belediye, self.ayarlar.get("sayfa") or self.ayarlar["kaynak"])
                if len(d["Data"]) < 100:
                    break

    def hazirla(self, karar: Karar) -> None:
        d = self.getir(self.api + f"KararBilgileriDetay?Id={karar.kaynak_id}")["Data"]
        dolu = kayit_karari({**d, "Id": karar.kaynak_id, "KararTarihi": karar.tarih, "KararNoTumu": karar.ham["no"]},
                            self.belediye, karar.kaynak_url)
        karar.metin, karar.konu, karar.baslik = dolu.metin, dolu.konu or karar.konu, dolu.baslik or karar.baslik
