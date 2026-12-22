"""Esenyurt Belediyesi: e-Belediye "Meclis Kararları" formu.

Kaynak: https://ebelediye.esenyurt.bel.tr/MeclisEncumenKararlari/Index/
Sunucu zincirdeki Sectigo ara sertifikasını göndermediği için önceki envanterde
"yurt dışı IP engeli" sanılmıştı; ara sertifika http.ssl_baglami'nda tamamlanıyor.

ASP.NET formu: önce sayfa açılıp çerez ve __RequestVerificationToken alınır,
sonra yıl → dönem (JSON) → GetirMeclisEncumenKararlari (HTML tablo) POST edilir.
Tabloda Karar No, Karar Tarihi, Konu ve kararın kısa metni var; ayrı belge yok,
metin doğrudan bu tablodan alınır.
22 Aralık 2026'da yalnızca 2026 dönemi vardı (Kasım ve Aralık toplantıları, 134–171).
Daha eskilerden belediyenin metinlerinde geçenler tohum/istanbul-esenyurt.json.gz'de.
"""
from __future__ import annotations

import html
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Karar
from .base import Adaptor

TOKEN = re.compile(r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"')
SATIR = re.compile(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>", re.S)


def _duz(s: str) -> str:
    return bosluk(html.unescape(re.sub(r"<[^>]+>", " ", s)))


class EsenyurtAdaptor(Adaptor):
    TABAN = "https://ebelediye.esenyurt.bel.tr"
    SAYFA = TABAN + "/MeclisEncumenKararlari/Index/"
    yeniden_eskiye = True

    def _oturum_ac(self) -> str:
        from ..http import USER_AGENT, ssl_baglami
        self._acici = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl_baglami()),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self._acici.addheaders = [("User-Agent", USER_AGENT)]
        return self._acici.open(self.SAYFA, timeout=60).read().decode("utf-8", "replace")

    def _post(self, yol: str, veri: dict) -> str:
        govde = urllib.parse.urlencode(dict(veri, __RequestVerificationToken=self._token)).encode()
        return self._acici.open(self.TABAN + yol, govde, timeout=60).read().decode("utf-8", "replace")

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = self._oturum_ac()
        self._token = TOKEN.search(sayfa).group(1)
        secim = sayfa[sayfa.find('id="meclisYil"'):]
        secim = secim[:secim.find("</select>")]
        yillar = sorted({int(y) for y in re.findall(r'<option value="(\d{4})"', secim)}, reverse=True)
        for yil in yillar:
            donemler = json.loads(self._post(
                f"/MeclisEncumenKararlari/GetirMeclisEncumenKararDonemler/?id={yil}&donemTuru=MECLIS", {}) or "[]")
            for donem in donemler:
                tablo = self._post("/MeclisEncumenKararlari/GetirMeclisEncumenKararlari", {
                    "KararTuru": "MECLIS", "Yil": str(yil), "Donem": str(donem["Id"]), "idIemBirlesim": ""})
                i = tablo.find('id="detayTablosu"')
                tablo = tablo[i:tablo.find("</table>", i)] if i >= 0 else ""
                for no, tarih, konu, metin in SATIR.findall(tablo):
                    no, tarih, konu, metin = _duz(no), tarih_cevir(_duz(tarih)), _duz(konu), _duz(metin)
                    if not no.isdigit():
                        continue
                    yield Karar(
                        belediye=self.belediye,
                        kaynak_id=f"{yil}/{donem['Id']}/{no}",
                        baslik=konu,
                        konu=konu,
                        tarih=tarih,
                        karar_no=int(no),
                        metin=metin,
                        ham={"donem": donem.get("Value")},
                        kaynak_url=self.SAYFA,
                    )


class BeyogluAdaptor(EsenyurtAdaptor):
    """Beyoğlu: aynı e-Belediye yazılımı (Universal Yazılım). Yurt dışından bağlantı kesiliyor,
    Türkiye runner'ında toplanır. 16 Aralık 2026'da yalnız 2026 dönemi vardı (6 karar);
    tabloda karar metni sütunu boş, kararın konusu metin olarak kullanılır."""
    TABAN = "https://ebelediye.beyoglu.bel.tr"
    SAYFA = TABAN + "/MeclisEncumenKararlari/Index/"

    def kararlari_listele(self) -> Iterator[Karar]:
        for k in super().kararlari_listele():
            k.metin = k.metin or k.konu
            yield k
