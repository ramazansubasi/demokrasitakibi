"""Sarıyer Belediyesi: meclis kararları sayfası (Angular) + karar başına PDF.

Kaynak: https://sariyer.bel.tr/meclis-kararlari
3 Aralık 2026'da 748 karar vardı (2000–2026), sayfa başına 10 karar, yeniden eskiye.
Sayfanın listeyi aldığı API (`/api/parliament-decision/public-list`) yalnızca sitenin
kendi ön yüzünden gelen istekleri kabul ediyor. Bu yüzden API doğrudan çağrılmaz:
sayfa gerçek tarayıcıda açılır, "Sonraki sayfa" düğmesine basılır ve sayfanın kendi
yüklediği liste yanıtları okunur. Her kaydın PDF'i (`/Uploads/ParliamentDecision/…`)
herkese açık, doğrudan indirilir.
"""
from __future__ import annotations

import logging
from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor

log = logging.getLogger(__name__)

SAYFA = "https://sariyer.bel.tr/meclis-kararlari"
DOSYA_TABANI = "https://sariyer.bel.tr/"
LISTE_ISTEGI = "/api/parliament-decision/public-list"


class SariyerTarayici:
    """Liste sayfalarını (sayfanın yüklediği JSON) sırayla veren tarayıcı katmanı."""

    def __init__(self, adres: str = SAYFA):
        from .tarayici import TarayiciOturumu

        self._o = TarayiciOturumu()
        self.sayfa = self._o.sayfa
        self.adres = adres

    def _liste(self, tetik) -> dict | None:
        try:
            with self.sayfa.expect_response(lambda r: LISTE_ISTEGI in r.url, timeout=60_000) as y:
                tetik()
            return y.value.json()
        except Exception as e:
            log.warning("Sarıyer listesi alınamadı: %s", e)
            return None

    def sayfalar(self) -> Iterator[list[dict]]:
        j = self._liste(lambda: self.sayfa.goto(self.adres, wait_until="domcontentloaded", timeout=120_000))
        goruldu: set = set()
        while j and j.get("items"):
            yeni = [x for x in j["items"] if x.get("parliamentDecisionId") not in goruldu]
            if not yeni:
                break
            goruldu.update(x.get("parliamentDecisionId") for x in yeni)
            yield yeni
            ileri = self.sayfa.locator('a[aria-label="Sonraki sayfaya git"]')
            if ileri.count() == 0:
                break  # son sayfa: düğme gösterilmiyor
            j = self._liste(lambda: ileri.first.click(timeout=30_000))

    def kapat(self) -> None:
        self._o.kapat()


def kayit_karar(belediye: str, x: dict) -> Karar | None:
    if not x.get("parliamentDecisionId"):
        return None
    no = str(x.get("decisionNo") or "").strip()
    baslik = (x.get("title") or "").strip()
    belgeler = []
    if x.get("filePath"):
        url = DOSYA_TABANI + x["filePath"].lstrip("/")
        belgeler.append(Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1]))
    return Karar(
        belediye=belediye,
        kaynak_id=str(x["parliamentDecisionId"]),
        baslik=baslik,
        konu=baslik,
        tarih=(x.get("decisionDate") or "")[:10] or None,
        karar_no=int(no) if no.isdigit() else None,
        kaynak_url=SAYFA,
        belgeler=belgeler,
        # Liste ayrıca kısa açıklama verebiliyor; belge yoksa metin olarak kullanılır
        metin="" if belgeler else (x.get("summary") or x.get("description") or ""),
        ham={"slug": x.get("slug"), "eklenme": x.get("insertedDate")},
    )


class SariyerAdaptor(Adaptor):
    yeniden_eskiye = True
    tarayici_sinifi = SariyerTarayici  # testlerde sahtesi verilir

    def kararlari_listele(self) -> Iterator[Karar]:
        t = self.tarayici_sinifi(self.ayarlar.get("adres", SAYFA))
        try:
            for sayfa in t.sayfalar():
                for x in sayfa:
                    k = kayit_karar(self.belediye, x)
                    if k:
                        yield k
        finally:
            t.kapat()
