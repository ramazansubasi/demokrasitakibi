"""Büyükçekmece Belediyesi: tek HTML tablosunda tüm meclis kararları.

Kaynak: https://www.bcekmece.bel.tr/kurumsal/liste/meclis-kararlari
Alan adı bcekmece.bel.tr'dir (buyukcekmece.bel.tr diye bir alan adı yok).
3 Aralık 2026'da incelendi: yılsız sayfa 1.828 kararın hepsini (2009–2026)
yeniden eskiye listeliyor; ?yil=2026 gibi süzgeçler aynı verinin parçası.
Her satır:
    <tr><td><p>04 Kasım, 2026</p><h5>BAHÇE DÜZENLEME PROJELERİ-04.11.2026-(112)</h5></td>
        <td><a href="/upload/files/....pdf">İndir</a></td></tr>
Başlığın sonundaki parantezli sayı karar numarasıdır, başlıktaki son tarih karar
tarihidir (ikisi de her başlıkta yok; "17.06.2004 ONAYLI ...-06.04.2016-60" gibi
başlıklarda ilk tarih eski bir planın onay tarihidir).

Satırdaki tarih kararın tarihi DEĞİLDİR: site 2009–2012 kararlarını 2002–2012 arası
rastgele "yayın" tarihleriyle listeliyor (ör. 07.04.2009 tarihli 20 sayılı karar
"03 Ekim, 2002"). Bu yüzden asıl kaynak PDF'in başlık kutusudur:
    Karar Tarihi Karar No Kararın- <konu>; 07 / 04 /2009 ( 20 ) Konusu
Kutudaki tarih başlıktakinden önce gelir (başlıklarda yıl hataları daha sık);
kutudaki karar no başlıktakiyle uyuşmuyorsa PDF başka karara aittir ve kutu
kullanılmaz. Kutuda yazım hatası olan birkaç karar data/tarih_duzeltme.json'da.
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

SATIR = re.compile(r"<tr>(.*?)</tr>", re.S)
TARIH = re.compile(r"<p>([^<]+)</p>")
BASLIK = re.compile(r"<h5>(.*?)</h5>", re.S)
PDF = re.compile(r'href="([^"]+\.pdf)"', re.I)
NO = re.compile(r"\((\d{1,4})\)\s*$")
BASLIK_TARIH = re.compile(r"\d{1,2}[./]\d{1,2}[./]\d{4}")
# PDF başlık kutusu: "Karar Tarihi Karar No Kararın- <konu>; 07 / 04 /2009 ( 20 )"
KUTU = re.compile(r"Karar\s+Tarihi\s+Karar\s+No\b.{0,600}?(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})"
                  r"\s*\(\s*(\d{1,4})\s*\)", re.S | re.I)


def kutu_tarihi(metin: str) -> tuple[str, int] | None:
    """PDF'in başlık kutusundaki (karar tarihi, karar no)."""
    m = KUTU.search(metin or "")
    if not m:
        return None
    g, a, y, no = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    if not (1 <= g <= 31 and 1 <= a <= 12 and 2000 <= y <= 2100):
        return None
    return f"{y}-{a:02d}-{g:02d}", no


def baslik_tarihi(baslik: str) -> str | None:
    """Başlıktaki son tarih (ilk tarih anılan eski bir planınki olabilir)."""
    t = BASLIK_TARIH.findall(baslik or "")
    return tarih_cevir(t[-1]) if t else None


class BuyukcekmeceAdaptor(Adaptor):
    SAYFA = "https://www.bcekmece.bel.tr/kurumsal/liste/meclis-kararlari"
    yeniden_eskiye = True

    def kararlari_listele(self) -> Iterator[Karar]:
        sayfa = self.ayarlar.get("sayfa", self.SAYFA)
        taban = re.match(r"https?://[^/]+", sayfa).group(0)
        for satir in SATIR.findall(self.getir_metin(sayfa)):
            pdf = PDF.search(satir)
            baslik = BASLIK.search(satir)
            if not pdf or not baslik:
                continue
            url = pdf.group(1)
            url = url if url.startswith("http") else taban + url
            konu = bosluk(html.unescape(re.sub(r"<[^>]+>", " ", baslik.group(1))))
            t = TARIH.search(satir)
            no = NO.search(konu)
            yield Karar(
                belediye=self.belediye,
                kaynak_id=url,
                baslik=konu,
                konu=konu,
                tarih=baslik_tarihi(konu),
                karar_no=int(no.group(1)) if no else None,
                ham={"yayin_tarihi": tarih_cevir(html.unescape(t.group(1))) if t else None,
                     "pdf": url},
                kaynak_url=sayfa,
                belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
            )

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        karar.metin = metin
        self.tarih_duzelt(karar)
        return [karar]

    @staticmethod
    def tarih_duzelt(k: Karar) -> None:
        """Karar tarihini (ve eksik karar no'yu) PDF'in başlık kutusundan alır.

        Toplarken (bol) ve havuzdaki eski kararlar için (topla.eslestir) çağrılır.
        """
        kutu = kutu_tarihi(k.metin)
        baslik_no = NO.search(k.baslik or "")
        if baslik_no is None:  # "...SEÇİMİ-20" gibi parantezsiz numara
            baslik_no = re.search(r"-(\d{1,3})\s*$", k.baslik or "")
        if kutu:
            tarih, no = kutu
            if baslik_no and int(baslik_no.group(1)) != no:
                kutu = None  # PDF başka bir karara ait (ör. 2016/118 başlıklı kayıtta 2016/87'nin PDF'i)
            else:
                k.tarih = tarih
                k.karar_no = no  # başlıktakiyle aynı ya da başlıkta yok (metinden bulunan "2008" gibi sayılardan iyi)
        if not kutu:
            k.tarih = baslik_tarihi(k.baslik) or k.tarih
            if k.karar_no is None and baslik_no:
                k.karar_no = int(baslik_no.group(1))
