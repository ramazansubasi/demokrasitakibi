"""CityPlus e-Belediye (Beyaz Bilgisayar) meclis kararları modülü.

Kadıköy, Maltepe ve Beylikdüzü kararlarını `…/ebelediye?cid=cp0204` sayfasında
tam metin olarak yayımlıyor. Sayfanın istekleri oturumda üretilen şifreli
parametreler taşıdığı için kaynak doğrudan çağrılmaz: sayfa gerçek bir
tarayıcıda (Playwright) açılır, karar listesindeki satırlara sırayla tıklanır ve
sayfanın kendi yüklediği karar formundan (`KARAR_METIN`) tam metin okunur.

Liste yeniden eskiye sıralı ve sunucu en fazla 1000 satır veriyor (Kadıköy'de
2019'a kadar). Kurulum: `pip install -e .[tarayici]` ve
`python -m playwright install chromium`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Iterator

from ..metin import tarih_cevir
from ..models import Karar
from .base import Adaptor
from .ortak import html_metin

log = logging.getLogger(__name__)

FORM_ISTEGI = re.compile(r"epa\.egr\.doms")


def form_coz(govde: str) -> dict | None:
    """Karar formu yanıtı: {"meta": ["KARAR-KARAR_NO", ...], "item": [[...]]}."""
    try:
        j = json.loads(govde, strict=False)  # büyük kararlarda metinde ham sekme/satır sonu var
        meta, satir = j["meta"], j["item"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    alanlar = {m.split("-", 1)[-1]: v for m, v in zip(meta, satir)}
    return alanlar if "KARAR_METIN" in alanlar else None


def satir_coz(metin: str) -> tuple[str, int | None, str] | None:
    """Liste satırı "06.11.2026\\t119\\t1" → (tarih, karar no, birleşim)."""
    parcalar = [x.strip() for x in metin.split("\t")]
    if len(parcalar) < 2 or not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", parcalar[0]):
        return None
    no = int(parcalar[1]) if parcalar[1].isdigit() else None
    return parcalar[0], no, parcalar[2] if len(parcalar) > 2 else ""


class Tarayici:
    """CityPlus sayfasını açan ve satırlara tıklayan ince Playwright katmanı."""

    def __init__(self, adres: str):
        from playwright.sync_api import sync_playwright  # isteğe bağlı bağımlılık

        self._pw = sync_playwright().start()
        yol = os.environ.get("DT_CHROMIUM")  # hazır kurulu bir Chromium kullanmak için
        self._b = self._pw.chromium.launch(executable_path=yol) if yol else self._pw.chromium.launch()
        self.sayfa = self._b.new_page(viewport={"width": 1280, "height": 900})
        self.formlar: dict[str, dict] = {}  # "tarih/no" → karar formu
        self.sayfa.on("response", self._yanit)
        self.sayfa.goto(adres, wait_until="networkidle", timeout=120_000)
        self.sayfa.wait_for_timeout(2000)
        self.cerceve = next((f for f in self.sayfa.frames if "/page?" in f.url), None)
        if self.cerceve is None:
            raise RuntimeError("CityPlus karar listesi açılamadı")
        self.izgara = self.cerceve.locator("div.objbox").first

    def _yanit(self, r) -> None:
        if not FORM_ISTEGI.search(r.url):
            return
        try:
            f = form_coz(r.text())
        except Exception:
            return
        if f:
            self.formlar[f"{f.get('KARAR_TARIH')}/{f.get('KARAR_NO')}"] = f

    def satirlar(self, sabir: float = 20) -> Iterator[tuple[str, object]]:
        """Görünen satırları (metin, tıklanabilir öğe) olarak verir; sonra listeyi kaydırır.

        Izgara satırları kaydırıldıkça sunucudan parça parça gelir (ızgara boyu baştan 1000
        satırlık). Eskiden 3 × 1,5 sn içinde yeni satır gelmeyince liste bitti sayılıyordu;
        sunucu yavaşken tarama 2026'da kalıyor, eski yıllara hiç inilmiyordu (Kadıköy 2019–2025,
        Beylikdüzü). Artık listenin dibine varılmadıkça her kaydırmada `sabir` saniyeye kadar
        yeni satır beklenir.
        """
        goruldu: set[str] = set()
        bos = 0
        while True:
            yeni = 0
            ogeler = self.izgara.locator("table.obj tr:not(:first-child)")
            for i in range(ogeler.count()):
                oge = ogeler.nth(i)
                try:
                    metin = oge.inner_text(timeout=5000)
                except Exception:
                    continue
                if metin.strip() and metin not in goruldu:
                    goruldu.add(metin)
                    yeni += 1
                    yield metin, oge
            dipte = self.izgara.evaluate("e => e.scrollTop + e.clientHeight >= e.scrollHeight - 4")
            if yeni:
                bos = 0
            else:
                bos += 1
                if (dipte and bos >= 3) or bos >= 6:
                    return
            if not dipte:
                self.izgara.evaluate("e => e.scrollTop += e.clientHeight")
            self._yeni_satir_bekle(len(goruldu), sabir)

    def _yeni_satir_bekle(self, bilinen: int, sabir: float) -> None:
        son = time.monotonic() + sabir
        self.sayfa.wait_for_timeout(500)
        while time.monotonic() < son:
            dolu = self.izgara.evaluate(
                "e => Array.from(e.querySelectorAll('table.obj tr')).filter(t => t.innerText.trim()).length")
            if dolu > bilinen + 1:  # +1: başlık satırı
                return
            self.sayfa.wait_for_timeout(500)

    def form(self, anahtar: str, oge, bekle: float = 15) -> dict | None:
        if anahtar not in self.formlar:
            try:
                oge.click(timeout=10_000)
            except Exception as e:
                log.warning("CityPlus satırı tıklanamadı %s: %s", anahtar, e)
                return None
            son = time.monotonic() + bekle
            while anahtar not in self.formlar and time.monotonic() < son:
                self.sayfa.wait_for_timeout(200)
        return self.formlar.pop(anahtar, None)

    def kapat(self) -> None:
        try:
            self._b.close()
        finally:
            self._pw.stop()


class CityPlusAdaptor(Adaptor):
    yeniden_eskiye = True
    tarayici_sinifi = Tarayici  # testlerde sahtesi verilir

    def kararlari_listele(self) -> Iterator[Karar]:
        adres = self.ayarlar["adres"]
        self._t = self.tarayici_sinifi(adres)
        self._ogeler: dict[str, object] = {}
        try:
            for metin, oge in self._t.satirlar():
                s = satir_coz(metin)
                if not s:
                    continue
                tarih, no, birlesim = s
                anahtar = f"{tarih}/{no}"
                self._ogeler = {anahtar: oge}  # yalnızca son satır: ızgara kaydıkça eskiler geçersizleşir
                yield Karar(belediye=self.belediye, kaynak_id=anahtar, tarih=tarih_cevir(tarih),
                            karar_no=no, kaynak_url=adres,
                            ham={"karar_tarihi": tarih, "karar_no": no, "birlesim": birlesim})
        finally:
            self._t.kapat()

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        f = self._t.form(karar.kaynak_id, self._ogeler.get(karar.kaynak_id))
        if not f or not (f.get("KARAR_METIN") or "").strip():
            return []  # okunamadı: kaydedilmez, sonraki çalıştırmada yeniden denenir
        karar.metin = html_metin(f["KARAR_METIN"])
        karar.ham.update({"karar_id": f.get("KARAR_ID"), "tur": f.get("TEXT_KARAR_TUR"),
                          "gundem": f.get("KARAR_GUNDEM")})
        karar.baslik = f"{karar.ham['karar_tarihi']} tarihli {karar.karar_no} sayılı meclis kararı"
        return [karar]
