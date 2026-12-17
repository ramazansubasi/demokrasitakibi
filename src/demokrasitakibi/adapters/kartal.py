"""Kartal Belediyesi: e-belediye "Meclis Kararları" tablosu + karar başına PDF.

Kaynak: https://e-belediye.kartal.bel.tr/BilgiSorgulama/MeclisKarar
Site bir web uygulaması güvenlik duvarının arkasında: tarayıcı olmayan istemciler
"Request Rejected" alıyor, gerçek tarayıcıda sayfa normal açılıyor. Sayfa bir
ziyaretçi gibi tarayıcıda açılır, tablonun "Hepsi" seçeneğiyle bütün satırlar
gösterilir ve tablodan okunur. PDF'ler (yonsis.kartal.bel.tr) de aynı korumanın
arkasında olduğu için aynı tarayıcı oturumuyla indirilir.
3 Aralık 2026'da tabloda 2.567 karar vardı (Karar tarihi, esas no "2026/111",
başlık, belge bağlantısı). 2009–2015 kararlarının belgesi PDF değil Word/RTF/HTM'dir.
"""
from __future__ import annotations

import logging
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

log = logging.getLogger(__name__)

SAYFA = "https://e-belediye.kartal.bel.tr/BilgiSorgulama/MeclisKarar"

_SATIRLAR_JS = """() => Array.from(document.querySelectorAll('#TableGrid tbody tr')).map(tr => {
  const td = Array.from(tr.querySelectorAll('td')).map(x => x.innerText.trim());
  const a = tr.querySelector('a[href]');
  return {tarih: td[0] || '', no: td[1] || '', baslik: td[2] || '', dosya: a ? a.href : ''};
})"""


class KartalTarayici:
    def __init__(self, adres: str = SAYFA):
        from .tarayici import TarayiciOturumu

        self._o = TarayiciOturumu()
        self.sayfa = self._o.sayfa
        self.adres = adres

    def satirlar(self) -> list[dict]:
        s = self.sayfa
        s.goto(self.adres, wait_until="networkidle", timeout=120_000)
        s.wait_for_selector("#TableGrid tbody tr", timeout=60_000)
        s.select_option("select[name=TableGrid_length]", "-1")  # "Hepsi"
        s.wait_for_timeout(3000)
        return s.evaluate(_SATIRLAR_JS)

    def indir(self, url: str) -> bytes:
        r = self.sayfa.request.get(url, timeout=120_000)
        govde = r.body()
        if r.status != 200 or not belge_mi(govde, r.headers.get("content-type", "")):
            raise RuntimeError(f"{url}: {r.status} {r.headers.get('content-type')}")
        return govde

    def kapat(self) -> None:
        self._o.kapat()


def belge_mi(govde: bytes, tur: str) -> bool:
    """Karar belgesi mi, yoksa güvenlik duvarının ret sayfası mı? 2016'dan önceki kararlar
    PDF değil .docx, .rtf, .doc (çoğu RTF) ya da Word'den kaydedilmiş .htm."""
    if govde.startswith((b"%PDF", b"PK\x03\x04", b"{\\rtf", b"\xd0\xcf\x11\xe0")):
        return True
    # Güvenlik duvarının ret sayfası ya da JavaScript sınaması (<APM_DO_NOT_TOUCH>) belge değildir
    bas = govde[:4000]
    return ("html" in tur.lower() and b"Request Rejected" not in bas and b"APM_DO_NOT_TOUCH" not in bas
            and b"<body" in govde.lower() and len(govde) > 2000)


def satir_karar(belediye: str, x: dict) -> Karar | None:
    m = re.fullmatch(r"(\d{4})\s*/\s*(\d{1,5})", (x.get("no") or "").strip())
    if not x.get("dosya") and not m:
        return None
    baslik = bosluk(x.get("baslik") or "")
    url = x.get("dosya") or ""
    return Karar(
        belediye=belediye,
        kaynak_id=url or f"{m.group(1)}/{m.group(2)}",
        baslik=baslik,
        konu=baslik,
        tarih=tarih_cevir(x.get("tarih")),
        karar_no=int(m.group(2)) if m else None,
        kaynak_url=SAYFA,
        belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])] if url else [],
        metin="" if url else baslik,
        ham={"esas_no": x.get("no")},
    )


class KartalAdaptor(Adaptor):
    yeniden_eskiye = True
    tarayici_sinifi = KartalTarayici

    def kararlari_listele(self) -> Iterator[Karar]:
        self._t = self.tarayici_sinifi(self.ayarlar.get("adres", SAYFA))
        try:
            for x in self._t.satirlar():
                k = satir_karar(self.belediye, x)
                if k:
                    yield k
        finally:
            self._t.kapat()
            self._t = None

    def belge_getir(self, url: str) -> bytes:
        if getattr(self, "_t", None) is None:
            raise RuntimeError("Kartal belgeleri yalnızca açık tarayıcı oturumuyla indirilebilir")
        return self._t.indir(url)
