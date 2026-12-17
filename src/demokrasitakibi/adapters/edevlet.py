"""e-Devlet "Encümen / Meclis Gündem ve Karar Sorgulama" hizmeti (girişsiz).

Kaynak, ör. Silivri: https://www.turkiye.gov.tr/silivri-belediyesi-meclis-karari-sorgulama

Bazı belediyeler (Silivri) meclis kararlarını kendi sitelerinde yayımlamıyor ama
e-Devlet'teki bu herkese açık hizmet onları tam metinle veriyor. Akış, sayfanın
kendi istekleriyle aynı:

1. ``?karar=Sorgula`` sayfası açılır, gövdedeki ``data-token`` okunur.
2. ``?karar=Sorgula&submit`` adresine ``islem=kararYili`` / ``islem=kararTarihi``
   ile yıl ve o yılın oturum tarihleri alınır (JSON).
3. Form (Meclis Kararı, yıl, tarih) gönderilir; sonuç sırada beklerse
   ``?karar=Listesi&submit`` "FINISHED" diyene dek sorulur, ardından
   ``?karar=Listesi`` tablosu (karar no, özet) okunur.
4. Her yeni kararın tam metni ``?karar=Detay&index=N`` sayfasından (Teklif +
   Karar bölümleri) okunur. Detay sırası son sorgunun listesine bağlı olduğu için
   metin, karar listelendikten hemen sonra ``hazirla`` kancasında alınır.

e-Devlet kısa aralıklı otomatik istekleri kesiyor; istekler arasında birkaç saniye
beklenir (ayarlar.bekleme). İlk tarama birkaç geceye yayılır: kaldığı oturum
tarihi ``devam_noktasi`` ile saklanır.
"""
from __future__ import annotations

import html
import http.cookiejar
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Karar
from .base import Adaptor

log = logging.getLogger(__name__)

TABAN = "https://www.turkiye.gov.tr/"
MECLIS = "2"  # kararSorguTuru: 1 = Encümen, 2 = Meclis
# e-Devlet tarayıcı olmayan istemcilere ana sayfayı döndürüyor; sıradan bir tarayıcı gibi tanıtılır
TARAYICI_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 demokrasitakibi")

_TOKEN = re.compile(r'data-token="([^"]+)"')
_SATIR = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_HUCRE = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_DETAY = re.compile(r"karar=Detay&(?:amp;)?index=(\d+)")
_DL = re.compile(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", re.S | re.I)
_BOLUM = re.compile(r'<h3 class="definitionHeader">(.*?)</h3>\s*<div class="richText">(.*?)</div>', re.S | re.I)


def _duz(s: str) -> str:
    s = re.sub(r"<br\s*/?>|</p>", "\n", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    # Kaynakta kesme işareti "?" olarak geliyor: "A.Ş.?nin", "UYSAL?ın" → ’
    return re.sub(r"(?<=[\w.])\?(?=[a-zçğıöşü])", "’", s)


def liste_coz(sayfa: str) -> list[dict]:
    """Karar listesi: [{"no": 141, "ozet": "...", "index": 0}]."""
    sonuc = []
    for satir in _SATIR.findall(sayfa):
        hucre = _HUCRE.findall(satir)  # Karar Numarası, Karar Özeti, Karar Sonucu, İşlem
        d = _DETAY.search(satir)
        if not d or len(hucre) < 2:
            continue
        no = bosluk(_duz(hucre[0]))
        sonuc.append({"no": int(no) if no.isdigit() else None, "ozet": bosluk(_duz(hucre[1])),
                      "index": int(d.group(1))})
    return sonuc


def detay_coz(sayfa: str) -> dict:
    """Detay sayfası: dl alanları (Karar Tarihi, Karar Numarası, ...) + Teklif / Karar metinleri."""
    alanlar = {bosluk(_duz(k)): bosluk(_duz(v)) for k, v in _DL.findall(sayfa)}
    for baslik, govde in _BOLUM.findall(sayfa):
        metin = "\n".join(bosluk(x) for x in _duz(govde).splitlines() if x.strip())
        alanlar[bosluk(_duz(baslik))] = metin
    return alanlar


def _gun(t: str) -> str:
    """'07/12/2026' → '2026-12-07' (sıralama ve devam noktası için)."""
    return tarih_cevir(t.replace("/", ".")) or ""


class EDevletOturumu:
    """Çerezli, yavaş ve sayfanın kendi isteklerini taklit eden HTTP oturumu."""

    def __init__(self, hizmet: str, bekleme: float = 3.0):
        from ..http import ssl_baglami

        self.adres = TABAN + hizmet
        self.bekleme = bekleme
        self._son = 0.0
        self._acici = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl_baglami()),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self._acici.addheaders = [("User-Agent", TARAYICI_UA), ("Accept-Language", "tr-TR,tr;q=0.9")]
        self.token = ""

    def _istek(self, sorgu: str, veri: dict | None = None, tries: int = 4) -> str:
        hata: Exception | None = None
        for i in range(tries):
            bekle = self._son + self.bekleme - time.monotonic()
            if bekle > 0:
                time.sleep(bekle)
            try:
                govde = urllib.parse.urlencode(veri).encode() if veri is not None else None
                istek = urllib.request.Request(f"{self.adres}?{sorgu}", data=govde,
                                               headers={"Referer": f"{self.adres}?karar=Sorgula"})
                metin = self._acici.open(istek, timeout=60).read().decode("utf-8", "replace")
                self._son = time.monotonic()
                if (m := _TOKEN.search(metin)) is not None:
                    self.token = m.group(1)
                return metin
            except Exception as e:  # bağlantı kesildiyse biraz daha uzun bekleyip yeniden dene
                hata = e
                self._son = time.monotonic() + self.bekleme * 5 * (i + 1)
        raise RuntimeError(f"{self.adres}?{sorgu} alınamadı: {hata}")

    def _ajax(self, veri: dict) -> object:
        cevap = json.loads(self._istek("karar=Sorgula&submit", dict(veri, token=self.token, ajax="1")))
        return ((cevap.get("data") or {}).get("dataArr")) or []

    def yillar(self) -> list[int]:
        self._istek("karar=Sorgula")
        return sorted((int(x["id"]) for x in self._ajax({"islem": "kararYili", "id": MECLIS})), reverse=True)

    def tarihler(self, yil: int) -> list[str]:
        return [x["id"] for x in self._ajax({"islem": "kararTarihi", "id": str(yil), "kararSorguTuru": MECLIS})]

    def liste(self, yil: int, tarih: str, deneme: int = 4, ara: float = 20.0) -> list[dict]:
        """O oturumun kararları.

        e-Devlet bazen sorguyu sıraya alıp "FAILED" ile bitiriyor ya da boş liste dönüyor;
        aynı sorgu biraz sonra sorunsuz geliyor (17.12.2026'da 04/01/2021 ve 16/10/2026).
        Bu yüzden boş sonuç da hata sayılır ve sorgu araya bekleme konarak yinelenir."""
        for i in range(deneme):
            if i:
                time.sleep(ara * i)
                self.tarihler(yil)  # sunucu oturumunda seçili yılı tazele
            self._istek("karar=Sorgula")
            sayfa = self._istek("karar=Sorgula&submit", {
                "kararSorguTuru": MECLIS, "yil": str(yil), "tarih": tarih, "kararNo": "", "aramaMetni": "",
                "token": self.token, "btn": "Sorgula"})
            for _ in range(12):  # sonuç sıraya alındıysa sayfanın yaptığı gibi bitmesini bekle
                if "asyncRequired" not in sayfa:
                    break
                yon = re.search(r"var redirectURL = '([^']*)'", sayfa)
                durum = json.loads(self._istek("karar=Listesi&submit", {
                    "ajax": "1", "token": self.token, "asyncQueue": "", "redirectURL": yon.group(1) if yon else ""}))
                if durum.get("requestStatus") == "FINISHED":
                    sayfa = self._istek("karar=Listesi")
                elif durum.get("requestStatus") != "RESUMING":
                    break
            if satirlar := liste_coz(sayfa):
                return satirlar
        log.warning("%s: %s oturumunun kararları alınamadı", self.adres, tarih)
        return []

    def detay(self, index: int) -> dict:
        return detay_coz(self._istek(f"karar=Detay&index={index}"))


class EDevletAdaptor(Adaptor):
    """ayarlar: {"hizmet": "silivri-belediyesi-meclis-karari-sorgulama", "bekleme": 3}."""

    yeniden_eskiye = True
    oturum_sinifi = EDevletOturumu

    def kararlari_listele(self) -> Iterator[Karar]:
        hizmet = self.ayarlar["hizmet"]
        self._o = self.oturum_sinifi(hizmet, float(self.ayarlar.get("bekleme", 3)))
        sayfa = TABAN + hizmet
        sinir = _gun(self.devam) if self.devam else None
        for yil in self._o.yillar():
            if sinir and yil > int(sinir[:4]):
                continue
            tarihler = sorted(self._o.tarihler(yil), key=_gun, reverse=True)
            for tarih in tarihler:
                gun = _gun(tarih)
                if sinir and gun > sinir:
                    continue
                satirlar = self._o.liste(yil, tarih)
                for s in sorted(satirlar, key=lambda x: x["no"] or 0, reverse=True):
                    yield Karar(belediye=self.belediye, kaynak_id=f"{gun}/{s['no'] or s['index']}",
                                kaynak_url=sayfa, tarih=gun or None, karar_no=s["no"],
                                baslik=s["ozet"], konu=s["ozet"],
                                ham={"oturum": tarih, "index": s["index"]})

    def hazirla(self, karar: Karar) -> None:
        d = self._o.detay(karar.ham["index"])
        if d.get("Karar Numarası") and karar.karar_no is not None and d["Karar Numarası"] != str(karar.karar_no):
            raise RuntimeError(f"detay sırası kaydı: {karar.kaynak_id} ≠ {d['Karar Numarası']}")
        karar.metin = d.get("Karar") or d.get("Karar Özeti") or karar.baslik
        if d.get("Teklif"):
            karar.ham["teklif"] = d["Teklif"]
        if d.get("Karar Sonucu") and d["Karar Sonucu"] != "-":
            karar.ham["sonuc"] = d["Karar Sonucu"]

    def devam_noktasi(self, karar: Karar) -> str | None:
        # Süre dolduğunda bu oturum tarihinden (dahil) devam edilir; bilinen kararlar atlanır
        return karar.ham.get("oturum")
