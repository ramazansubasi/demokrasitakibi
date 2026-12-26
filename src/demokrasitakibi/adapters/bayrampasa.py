"""Bayrampaşa Belediyesi: "Meclis Karar Özetleri", oturum başına bir Word (.docx) belgesi.

Kaynak: https://www.bayrampasa.bel.tr/kurumsal/meclis-karar-ozetleri
Sayfa kendi JSON servisinden okunuyor:

    /sunucu/genel/icerikler/meclis-karar-ozetleri   → {"veri": {"alt_sayfalar": [{"id": 299, "baslik": "... 2026"}, ...]}}
    /sunucu/genel/icerikler/299                     → {"veri": {"belgeler": [{"ad": "05.01.2026", "url": ".../is_1394.docx"}]}}

21 Aralık 2026'da 6 yıl sayfasında 185 belge, 1.045 karar vardı (Ocak 2017'den bugüne;
"2021 ve Öncesi" sayfası 2017'ye iner). Her belgede
kararlar "01 NOLU KARAR ÖZETİ:" başlıklarıyla art arda durur; belge adı oturum tarihidir.

Site Cloudflare arkasında: veri merkezi ağlarını (Google, Microsoft) ve tarayıcı olmayan
istemcileri geri çeviriyor, Türkiye'deki bir bilgisayarda tarayıcıyla normal açılıyor. Bu
yüzden kayıt defterinde "erisim": "türkiye" (Türkiye runner'ında toplanır) ve sayfa bir
ziyaretçi gibi gerçek tarayıcıda açılır; JSON ve belgeler sayfanın içinden istenir.
"""
from __future__ import annotations

import base64
import re
from typing import Iterator

from ..metin import bosluk, tarih_cevir
from ..models import Belge, Karar
from .base import Adaptor

TABAN = "https://www.bayrampasa.bel.tr"
SAYFA = f"{TABAN}/kurumsal/meclis-karar-ozetleri"
SERVIS = f"{TABAN}/sunucu/genel/icerikler/"
BASLIK = re.compile(r"(?m)^[ \t]*(?P<no>\d{1,3})?[ \t]*NOLU[ \t]+KARAR[ \t]+ÖZET[İI][ \t]*:?", re.I)

# Kararın konusu: müdürlük yazısının künyesinden ("... Müdürlüğünün 28.09.2022 tarih ve E.71318 sayılı,")
# sonra, ilk "ile ilgili"ye kadar. Bazı belgelerde tarih ve sayı hiç yok ya da "sayılı" unutulmuş.
KUNYE = re.compile(r"^.{0,90}?Müdürlüğü(?:['’]?nün|nü|\s*,[^,]{3,60}?Birimi['’]?nin)\s*,?\s*"
                   r"(?:[\d.]+\s+tarih(?:li)?\s*(?:ve\s+)?(?:E\.\s+)?[\w.\-]+\s*(?:sayılı)?\s*,?\s*)?", re.I)
ILE_ILGILI = re.compile(r",?\s*(?:\s(?:ile|le)|ile)\s+ilgili", re.I)
HAVALE = re.compile(r"^(?:Meclise\s+havale\s*)?(?:Başkanlık\s+Onaylı\s*,?\s*)?", re.I)

_HAZIR_JS = """u => fetch(u, {credentials: 'same-origin'})
  .then(r => r.ok && (r.headers.get('content-type') || '').includes('json')).catch(() => false)"""
_JSON_JS = "u => fetch(u, {credentials: 'same-origin'}).then(r => r.json())"
_BELGE_JS = """async u => {
  const r = await fetch(u, {credentials: 'same-origin'});
  if (!r.ok) throw new Error(u + ': ' + r.status);
  const b = new Uint8Array(await r.arrayBuffer());
  let s = '';
  for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
  return btoa(s);
}"""


class BayrampasaTarayici:
    def __init__(self, adres: str = SAYFA):
        from .tarayici import TarayiciOturumu

        self._o = TarayiciOturumu()
        self.sayfa = self._o.sayfa
        try:
            # "networkidle" bu sitede gelmeyebiliyor (17 Aralık 2026, Türkiye runner'ında 120 sn
            # zaman aşımı). Sayfa açılınca kendi JSON servisinin yanıt vermesini bekle.
            self.sayfa.goto(adres, wait_until="domcontentloaded", timeout=120_000)
            self.sayfa.wait_for_function(_HAZIR_JS, arg=f"{SERVIS}meclis-karar-ozetleri",
                                         timeout=120_000, polling=3_000)
        except Exception as e:
            baslik = ""
            try:
                baslik = self.sayfa.title()
            except Exception:
                pass
            self._o.kapat()
            raise RuntimeError(f"JSON servisi yanıt vermedi (sayfa başlığı: {baslik!r}); "
                               "site otomatik tarayıcıyı doğrulama sayfasında tutuyor olabilir") from e

    def json(self, url: str) -> dict:
        # Ardışık isteklerde servis ara sıra JSON yerine HTML sayfası döndürüyor: biraz bekleyip yeniden dene
        for deneme in range(3):
            try:
                return self.sayfa.evaluate(_JSON_JS, url)
            except Exception:
                if deneme == 2:
                    raise
                self.sayfa.wait_for_timeout(10_000 * (deneme + 1))

    def indir(self, url: str) -> bytes:
        return base64.b64decode(self.sayfa.evaluate(_BELGE_JS, url))

    def kapat(self) -> None:
        self._o.kapat()


def konu_basligi(ozet: str) -> str:
    """"... Müdürlüğünün 28.09.2022 tarih ve E.71318 sayılı, 330 Ada, 23 Parselin satışı ile ilgili Hukuk
    Komisyonunun 115 Nolu Raporu" → "330 Ada, 23 Parselin satışı"."""
    govde = HAVALE.sub("", KUNYE.sub("", bosluk(ozet), count=1))
    baslik = ILE_ILGILI.split(govde, maxsplit=1)[0]
    # Ücret tarifelerinde başlıktan sonra "; 5393 sayılı Kanunun..." ya da tablonun kendisi gelir
    baslik = re.split(r"(?<=tarifesi);|(?<=tarifeleri);|(?<=ücreti);|(?<=tablosu);|(?<=belirlenmesi);|(?<=\));", baslik, maxsplit=1, flags=re.I)[0]
    baslik = baslik.strip(" ,;:.'\"“”") or bosluk(ozet)
    if len(baslik) > 250:
        baslik = baslik[:250].rsplit(" ", 1)[0] + "…"
    return ("İ" if baslik[0] == "i" else baslik[0].upper()) + baslik[1:]


def belgeler(ana: dict, json) -> list[tuple[str, str]]:
    """[(oturum tarihi YYYY-AA-GG, docx adresi)], yeniden eskiye."""
    sonuc = []
    for alt in (ana.get("veri") or {}).get("alt_sayfalar") or []:
        for b in ((json(f"{SERVIS}{alt['id']}") or {}).get("veri") or {}).get("belgeler") or []:
            url, tarih = b.get("url") or "", tarih_cevir(b.get("ad"))
            if url.lower().endswith((".docx", ".doc", ".pdf")):
                sonuc.append((tarih or "", url))
    return sorted(set(sonuc), reverse=True)


class BayrampasaAdaptor(Adaptor):
    yeniden_eskiye = True
    toplu = True
    tarayici_sinifi = BayrampasaTarayici

    def kararlari_listele(self) -> Iterator[Karar]:
        self._t = self.tarayici_sinifi(SAYFA)
        try:
            for tarih, url in belgeler(self._t.json(f"{SERVIS}meclis-karar-ozetleri"), self._t.json):
                yield Karar(belediye=self.belediye, kaynak_id=url, kaynak_url=SAYFA, tarih=tarih or None,
                            baslik=f"{tarih} meclis karar özeti",
                            belgeler=[Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1])],
                            ham={"oturum_tarihi": tarih})
        finally:
            self._t.kapat()
            self._t = None

    def belge_getir(self, url: str) -> bytes:
        if getattr(self, "_t", None) is None:
            raise RuntimeError("Bayrampaşa belgeleri yalnızca açık tarayıcı oturumuyla indirilebilir")
        return self._t.indir(url)

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        eslesmeler = list(BASLIK.finditer(metin))
        if not eslesmeler:
            karar.metin = metin
            return [karar]
        parcalar = []
        for i, m in enumerate(eslesmeler):
            son = eslesmeler[i + 1].start() if i + 1 < len(eslesmeler) else len(metin)
            govde = metin[m.end():son].strip()
            # 2017'nin iki belgesinde başlıktaki sayı unutulmuş ("NOLU KARAR ÖZETİ:"): öncekinden sonraki sayı
            no = int(m.group("no")) if m.group("no") else (parcalar[-1].karar_no + 1 if parcalar else None)
            ozet = re.split(r"(?m)^\s*KARAR\s*:", govde, maxsplit=1)[0]
            baslik = konu_basligi(ozet)
            kid = f"{karar.kaynak_id}#{no}"
            if any(p.kaynak_id == kid for p in parcalar):
                kid = f"{kid}-{i}"
            parcalar.append(Karar(belediye=karar.belediye, kaynak_id=kid, kaynak_url=karar.kaynak_url,
                                  tarih=karar.tarih, karar_no=no, baslik=baslik, konu=baslik,
                                  belgeler=karar.belgeler, metin=bosluk(govde), ham=dict(karar.ham)))
        return parcalar
