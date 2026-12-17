"""Çekmeköy Belediyesi: Saysis "Kararlar Takip Sistemi" portalı.

Kaynak: https://webportal.cekmekoy.bel.tr/engine/index.php?param=kararlar
Portalın bütün istekleri oturumda üretilen şifreli parametrelerle (`szbrtys=…`)
yapılıyor, bu yüzden sayfa gerçek tarayıcıda açılır ve form bir ziyaretçi gibi
doldurulur: Karar Türü = MECLİS, Yıl, Ay → "Sorgula". Sonuç tablosunda yıl, karar
no, tarih, özet ve "Kararı yazdır" (PDF) simgesi var. PDF, simgeye tıklanınca
indirilen dosyadan okunur.

Sunucu sertifika zincirindeki Sectigo ara sertifikasını göndermiyor; portal
istekleri `TarayiciOturumu` üzerinden Python'un doğrulayan bağlantısından geçer.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import date
from typing import Iterator

from ..metin import bosluk, pdf_metni, tarih_cevir
from ..models import Karar
from .base import Adaptor

log = logging.getLogger(__name__)

PORTAL = "https://webportal.cekmekoy.bel.tr/"
SAYFA = PORTAL + "engine/index.php?param=kararlar"
FORM = "saysis_webp_61"  # menüdeki "Kararlar Takip Sistemi"
MECLIS = "2"             # Karar Türü seçeneği

_SATIR = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_HUCRE = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
# "Kararı yazdır" simgesi: yeni kayıtlarda dok_pdf(17217,''), eskilerde webp_karar_dok('15936',…)
_PDF = re.compile(r"(?:dok_pdf\(|webp_karar_dok\(')(\d+)")


def _duz(s: str) -> str:
    return bosluk(html.unescape(re.sub(r"<[^>]+>", " ", s)))


def sonuc_satirlari(tablo_html: str) -> list[dict]:
    """Sonuç tablosu satırları: YILI, KARAR NO, TARİHİ, ÖZET, KARAR (PDF), EKLER."""
    sonuc = []
    for satir in _SATIR.findall(tablo_html):
        h = _HUCRE.findall(satir)
        if len(h) < 5:
            continue
        yil, no, tarih, ozet = (_duz(x) for x in h[:4])
        pdf = _PDF.search(h[4])
        if not (yil.isdigit() and no.isdigit() and pdf):
            continue
        sonuc.append({"yil": int(yil), "no": int(no), "tarih": tarih_cevir(tarih.replace("-", ".")),
                      "ozet": ozet, "dok": pdf.group(1)})
    return sonuc


class CekmekoyTarayici:
    def __init__(self, adres: str = SAYFA):
        from .tarayici import TarayiciOturumu

        self._o = TarayiciOturumu(aracili=(PORTAL,))
        s = self.sayfa = self._o.sayfa
        s.goto(adres, wait_until="load", timeout=120_000)
        s.wait_for_function("typeof saysis_programsec === 'function'", timeout=120_000)
        s.wait_for_timeout(2000)
        s.evaluate(f"document.getElementById('{FORM}').click()")
        self.cerceve = None
        for _ in range(60):
            s.wait_for_timeout(1000)
            f = s.frame(name="MainFrame")
            if f is not None and f.query_selector("#ne__w") is not None:
                self.cerceve = f
                break
        if self.cerceve is None:
            raise RuntimeError("Çekmeköy karar sorgulama formu açılamadı")

    def _uyari_kapat(self) -> None:
        """Formu örten portal pencerelerini kapatır: boş sonuçta "Aranan Limitlerde Kayıt
        Bulunamadı" uyarısı, karar yazdırılınca açılan "KARAR" penceresi."""
        self.cerceve.evaluate("""() => {
            const a = document.getElementById('alert_box');
            if (!a || getComputedStyle(a).display === 'none') return;
            try { if (typeof xreqalert !== 'undefined') xreqalert.close(); } catch (e) {}
            if (getComputedStyle(a).display !== 'none') {
                a.style.display = 'none';
                const o = document.getElementById('alert_overlaydiv');
                if (o) o.style.display = 'none';
            }
        }""")

    def sorgula(self, yil: int, ay: int) -> list[dict]:
        f = self.cerceve
        self._uyari_kapat()
        f.select_option("#ne__w", MECLIS)
        f.fill("#yil", str(yil))
        f.select_option("#ay__w", str(ay))
        # Önceki sonucu temizle ki yeni tablo bekleyebilelim
        f.evaluate("""() => { document.querySelectorAll('span[onclick^="dok_pdf"], span[onclick^="webp_karar_dok"]')
                              .forEach(e => e.removeAttribute('onclick')); }""")
        f.click("#sorgu")
        onceki, sabit = None, 0
        for _ in range(40):  # en çok ~20 sn
            self.sayfa.wait_for_timeout(500)
            govde = f.content()
            n = len(_PDF.findall(govde))
            if n and n == onceki:
                sabit += 1
                if sabit >= 2:
                    break
            elif not n and re.search(r"(?i)kay[ıi]t\s+bulunama", govde):
                self._uyari_kapat()
                return []
            onceki = n
        return [x for x in sonuc_satirlari(f.content()) if x["yil"] == yil]

    def pdf(self, dok: str) -> bytes:
        """Kararın "yazdır" simgesinin işini yapar ve PDF'i indirme olarak alır.

        Yeni kayıtlarda simge (dok_pdf) PDF'i doğrudan indiriyor. Eski kayıtlarda
        (webp_karar_dok) PDF tarayıcının görüntüleyicisinde açılıyor; portalın aynı
        işlevi "indir" bayrağıyla (7. bağımsız değişken, xxindir='E') çağrılınca dosya
        indirme olarak geliyor.
        """
        self._uyari_kapat()
        with self.sayfa.expect_download(timeout=60_000) as d:
            tamam = self.cerceve.evaluate(r"""(dok) => {
                const e = document.querySelector(`span[onclick^="webp_karar_dok('${dok}'"]`);
                if (e) {
                    const m = e.getAttribute('onclick').match(/^webp_karar_dok\((.*)\)\s*;?\s*$/s);
                    const a = JSON.parse('[' + m[1].replace(/'/g, '"') + ']');
                    a[6] = 'E';
                    webp_karar_dok(...a);
                    return true;
                }
                const p = document.querySelector(`span[onclick^="dok_pdf(${dok},"]`);
                if (p) { p.click(); return true; }
                return false;
            }""", dok)
            if not tamam:
                raise RuntimeError(f"karar {dok}: yazdır simgesi bulunamadı")
        self._uyari_kapat()
        with open(d.value.path(), "rb") as fp:
            veri = fp.read()
        if not veri.startswith(b"%PDF"):
            raise RuntimeError(f"karar {dok}: indirilen dosya PDF değil")
        return veri

    def kapat(self) -> None:
        self._o.kapat()


class CekmekoyAdaptor(Adaptor):
    yeniden_eskiye = True
    tarayici_sinifi = CekmekoyTarayici
    # Bu kadar art arda boş yıl görülünce daha eskiye bakılmaz
    BOS_YIL_SINIRI = 3

    def kararlari_listele(self) -> Iterator[Karar]:
        self._t = self.tarayici_sinifi(self.ayarlar.get("adres", SAYFA))
        try:
            # Yarıda kalan ilk tam taramada kalınan yıldan: portal ay ay sorgulanıyor, 2026'dan
            # geriye yalnızca listelemek bile gece işinin kaynak başına 20 dakikasını dolduruyordu.
            bos_yil, yil = 0, int(self.devam or self.ayarlar.get("son_yil") or date.today().year)
            en_eski = int(self.ayarlar.get("ilk_yil") or 2000)
            while yil >= en_eski and bos_yil < self.BOS_YIL_SINIRI:
                bulundu = False
                for ay in range(12, 0, -1):
                    try:
                        satirlar = self._t.sorgula(yil, ay)
                    except Exception as e:
                        log.warning("Çekmeköy %d/%d sorgulanamadı: %s", yil, ay, e)
                        continue
                    for x in sorted(satirlar, key=lambda x: x["no"], reverse=True):
                        bulundu = True
                        yield Karar(belediye=self.belediye, kaynak_id=f"{x['yil']}/{x['no']}",
                                    baslik=x["ozet"], konu=x["ozet"], tarih=x["tarih"], karar_no=x["no"],
                                    kaynak_url=SAYFA, ham={"dok": x["dok"], "yil": x["yil"], "ay": ay})
                bos_yil = 0 if bulundu else bos_yil + 1
                yil -= 1
        finally:
            self._t.kapat()

    def devam_noktasi(self, karar: Karar) -> str | None:
        return str(karar.ham["yil"])

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        try:
            metin = pdf_metni(self._t.pdf(karar.ham["dok"]))
        except Exception as e:
            log.warning("Çekmeköy kararı %s indirilemedi: %s", karar.kaynak_id, e)
            return []  # kaydedilmez, sonraki çalıştırmada yeniden denenir
        if not metin.strip():
            return []
        karar.metin = metin
        return [karar]
