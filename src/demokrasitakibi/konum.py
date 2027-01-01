"""Kararlardaki yerlerin geometrisi: yer adı ve mahalle sınırı (OpenStreetMap), eldeki ada/parseller.

Parsel sınırları artık sorgulanmaz. TKGM Aralık 2026'da Parsel Sorgu'yu yeniledi: eski servis
(megsiswebapi.v3) parsel sorgusuna 403 "Uygulamayı güncelleyiniz!!!" dönüyor, yenisi e-Devlet girişi
istiyor. Kullanım koşulları da (md. 3) web servislerine TKGM izni olmadan erişimi yasaklıyor. Daha önce
alınmış parseller dosyalarda durur ve gösterilir; yeni parsel ancak TKGM izniyle eklenebilir.

    python -m demokrasitakibi konum --sure 15            # havuzdaki kararlar için eksik konumları sorgula
    python -m demokrasitakibi konum --ilce istanbul-tuzla

Sonuçlar ilçe başına küçük JSON dosyalarında birikir:

    tohum/konum/<ilçe kodu>.json   depoda duran hazır konumlar (ör. Tuzla)
    tohum/konum/ilceler.json       ilçe sınırları: {"istanbul-fatih": {"g": [...]}} (`konum --ilce-sinirlari`)
    tohum/konum/tkgm-mahalle.json  tapu mahallesi → TKGM Parsel Sorgu numarası (yalnız sayfa bağlantısı için)
    veri/konum/<ilçe kodu>.json    toplama iş akışının önbelleği (havuzla birlikte saklanır)

Dosya biçimi:

    {"parsel":  {"8068/1": {"m": "Aydınlı", "a": "118,00", "n": "Arsa", "g": [[[lon, lat], ...]]}
                 "9999/1": {"yok": "2026-12-16"}},          # bulunamadı
     "mahalle": {"Aydınlı": {"g": [...]}},          # bulunamayan ("yok") bir süre sonra yeniden denenir
     "yer":     {"Kömürcü Sokak Parkı": {"g": [...], "c": [lon, lat]}}}

`g` bir ya da daha çok halkadan (dış sınır) oluşur; koordinatlar 6 haneye yuvarlanır,
mahalle sınırları sadeleştirilir. `"s": "abb"` taşıyan Ankara mahalle sınırları OSM'den değil, Ankara
Büyükşehir Belediyesi Şeffaf Ankara'dandır (CC BY 4.0); `"s": "thv"` taşıyan
8 İstanbul mahallesi github.com/ttezer/turkiye-harita-verisi'nden (araclar/eksik_sinirlar.py). Sitede yalnız kararı olan yerler yayımlanır.

Geometri sırası (site.py _konum_yaz): parsel → yer adı → mahalle sınırları (en çok EN_COK_SINIR mahalle)
→ mahalle anmayan il kararında adıyla sayılan ilçelerin sınırları (ilce.py).
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

from .http import get as _get
from .kayit import belediyeler, mahalleler
from .metin import kucuk

log = logging.getLogger(__name__)
NOMINATIM = "https://nominatim.openstreetmap.org/search"
TOHUM = Path(__file__).resolve().parents[2] / "tohum" / "konum"
ONBELLEK = Path("veri/konum")
ILCE_DOSYASI = "ilceler.json"
TKGM_DOSYASI = "tkgm-mahalle.json"
YENIDEN_DENE = timedelta(days=180)   # bulunamayanlar bu kadar sonra yeniden sorgulanır
EN_COK_SINIR = 15                    # bundan çok mahalle anan kararda sınırlar çizilmez (ilçenin tümüne yakın)

# "Kömürcü Sokak Parkı", "Şehit Ahmet Yılmaz Parkı'nın" (büyük harfle başlayan 1-4 sözcük + Parkı)
_YER = re.compile(r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşü.'’]*\s+){1,4}Park)[ıi](?:n[ae]|n[ıi]n|nda|ndaki)?(?![\wçğıöşü])")

_MAHALLE_ONCE = re.compile(r"((?:[\wçğıöşüâîû.()'’-]+\s+){1,3})(?:mahalle\w*|mah\.?|mh\.?|köy\w*)(?!\w)")


# ---------------------------------------------------------------- dosyalar

def bos() -> dict:
    return {"parsel": {}, "mahalle": {}, "yer": {}}


def _oku(yol: Path) -> dict:
    try:
        return {**bos(), **json.loads(yol.read_text("utf-8"))}
    except (OSError, ValueError):
        return bos()


def yukle(kod: str, onbellek: Path = ONBELLEK, tohum: Path = TOHUM) -> dict:
    """Bir ilçenin konumları: depodaki hazır dosya + önbellek (geometrisi olan kayıt üstün)."""
    t, o = _oku(tohum / f"{kod}.json"), _oku(onbellek / f"{kod}.json")
    out = bos()
    for tur in ("parsel", "mahalle", "yer"):
        out[tur] = dict(t[tur])
        for k, v in o[tur].items():
            if "g" in v or k not in out[tur]:
                out[tur][k] = v
    return out


def yaz(kod: str, veri: dict, dizin: Path = ONBELLEK) -> None:
    dizin.mkdir(parents=True, exist_ok=True)
    (dizin / f"{kod}.json").write_text(
        json.dumps(veri, ensure_ascii=False, separators=(",", ":"), sort_keys=True), "utf-8")


def _bitisik(s: str) -> str:
    return re.sub(r"[^a-zçğıöşü0-9]", "", kucuk(s).translate(str.maketrans("âîû", "aiu")))


def tkgm_mahalleleri(tohum: Path = TOHUM) -> dict[str, dict[str, int]]:
    """İlçe kodu → {sadeleştirilmiş tapu mahallesi adı: TKGM Parsel Sorgu numarası}."""
    try:
        d = json.loads((tohum / TKGM_DOSYASI).read_text("utf-8"))["ilceler"]
    except (OSError, ValueError, KeyError):
        return {}
    return {ilce: {_bitisik(ad): no for ad, no in m.items()} for ilce, m in d.items()}


def tkgm_no(p, numaralar: dict[str, int], tapu: str | None = None) -> int:
    """Parselin tapu mahallesinin TKGM numarası; güvenle bulunamıyorsa 0.

    Sıra: parselin bilinen tapu mahallesi (`tapu`) → künyenin hemen önünde yazan mahalle. Kararın
    eşleştiği mahalleden tahmin yapılmaz: 2.461 parselde sınandı, 296'sı yanlış çıktı (Kartal'da üçte biri)."""
    if tapu:
        return numaralar.get(_bitisik(tapu), 0)
    for m in reversed(list(_MAHALLE_ONCE.finditer(p.ipucu))):
        w = m.group(1).split()
        return next((no for n in range(len(w)) if (no := numaralar.get(_bitisik(" ".join(w[n:]))))), 0)
    return 0


def ilce_sinirlari(tohum: Path = TOHUM) -> dict[str, dict]:
    """İlçe kodu → {"g": halkalar}."""
    try:
        return json.loads((tohum / ILCE_DOSYASI).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def yer_adlari(k: dict) -> list[str]:
    """Başlık ve konuda adıyla geçen parklar."""
    metin = " ".join(x for x in (k.get("baslik"), k.get("konu")) if x)
    out = []
    for m in _YER.finditer(metin):
        ad = re.sub(r"\s+", " ", m.group(1)).strip() + "ı"
        if ad not in out and not re.match(r"(?:Ve|İle|Bir|Bu|Söz|Konu)\s", ad):
            out.append(ad)
    return out[:3]


# ---------------------------------------------------------------- geometri

def _yuvarla(halka) -> list[list[float]]:
    return [[round(x, 6), round(y, 6)] for x, y in halka]


def _sadelestir(h: list, tol: float) -> list:
    """Douglas–Peucker (derece cinsinden tolerans)."""
    if len(h) < 4:
        return h

    def uz(p, a, b):
        (x, y), (x1, y1), (x2, y2) = p, a, b
        dx, dy = x2 - x1, y2 - y1
        if dx == dy == 0:
            return ((x - x1) ** 2 + (y - y1) ** 2) ** .5
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        return ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** .5

    def dp(a, b):
        i, d = max(((i, uz(h[i], h[a], h[b])) for i in range(a + 1, b)), key=lambda x: x[1], default=(0, 0))
        return dp(a, i)[:-1] + dp(i, b) if d > tol else [h[a], h[b]]

    return dp(0, len(h) - 1)


def halkalar(geo: dict, tol: float = 0) -> list:
    """GeoJSON Polygon/MultiPolygon → dış halkalar."""
    t, c = geo.get("type"), geo.get("coordinates") or []
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    out = []
    for p in polys:
        if p and len(p[0]) >= 4:
            h = _sadelestir(p[0], tol) if tol else p[0]
            out.append(_yuvarla(h))
    return out


def _icinde(x: float, y: float, halka: list) -> bool:
    """Nokta halkanın içinde mi (ışın yöntemi)."""
    ic = False
    for (x1, y1), (x2, y2) in zip(halka, halka[1:] + halka[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            ic = not ic
    return ic


def parsel_mahalleleri(veri: dict, anahtarlar) -> list[str]:
    """Parsellerin bugünkü mahalleleri: parselin ağırlık noktası hangi mahalle sınırının içindeyse.

    Kararlar parseli çoğu kez tapu (kadastro) mahallesiyle anar ("Merkez Mahallesi 9308 ada 1 parsel");
    tapu mahallesi birkaç bugünkü mahalleyi kapsayabildiği için ad değil, konum esas alınır.
    `veri`: yukle() çıktısı; geometrisi olmayan parsel ve mahalleler atlanır."""
    sinirlar = [(ad, v["g"]) for ad, v in veri.get("mahalle", {}).items() if v.get("g")]
    out = set()
    for a in anahtarlar:
        g = (veri.get("parsel", {}).get(a) or {}).get("g")
        if not g or not g[0]:
            continue
        h = g[0][:-1] if len(g[0]) > 1 and g[0][0] == g[0][-1] else g[0]
        x, y = sum(p[0] for p in h) / len(h), sum(p[1] for p in h) / len(h)
        for ad, halkalar_ in sinirlar:
            if any(_icinde(x, y, hk) for hk in halkalar_):
                out.add(ad)
                break
    return sorted(out)


# ---------------------------------------------------------------- OpenStreetMap

_SON_NOMINATIM = [0.0]


def _nominatim(q: str) -> list | None:
    """Arama sonuçları; ağ hatasında None (bulunamadı sayılmaz)."""
    bekle = 1.1 - (time.monotonic() - _SON_NOMINATIM[0])   # kullanım koşulu: saniyede en çok 1 istek
    if bekle > 0:
        time.sleep(bekle)
    _SON_NOMINATIM[0] = time.monotonic()
    url = NOMINATIM + "?" + urllib.parse.urlencode(
        {"q": q, "format": "jsonv2", "polygon_geojson": 1, "polygon_threshold": 0.00005, "limit": 5,
         "countrycodes": "tr", "accept-language": "tr"})
    try:
        return json.loads(_get(url, tries=2, timeout=40, wait=5))
    except Exception as e:
        log.warning("nominatim %s: %s", q, e)
        return None


def _sade(ad: str) -> str:
    """Karşılaştırma için: küçük harf, şapkasız (OSM "Kâğıthane" yazıyor)."""
    return kucuk(ad).translate(str.maketrans("âîû", "aiu"))


def mahalle_sorgula(mahalle: str, ilce: str, il: str) -> dict | None:
    if (sonuc := _nominatim(f"{mahalle} Mahallesi, {ilce}, {il}")) is None:
        return None
    for r in sonuc:
        if r.get("category") in ("boundary", "place") and _sade(ilce) in _sade(r.get("display_name", "")):
            g = halkalar(r.get("geojson") or {}, tol=0.00008)
            if g:
                return {"g": g}
    return {"yok": date.today().isoformat()}


def ilce_sorgula(ilce: str, il: str) -> dict | None:
    for r in _nominatim(f"{ilce}, {il}") or []:
        if r.get("category") == "boundary" and _sade(r.get("name", "")) == _sade(ilce):
            # İlçe mahalleden çok büyük: daha kaba sadeleştirme (yaklaşık 20 m) ekranda fark edilmez
            # Bu ölçekte çizgiye dönüşen küçük kayalıklar atılır
            if g := [h for h in halkalar(r.get("geojson") or {}, tol=0.0002) if len(h) >= 4]:
                return {"g": g}
    return None


def ilce_sinirlari_topla(dizin: Path = TOHUM) -> list[str]:
    """Bütün ilçelerin sınırlarını yeniden sorgular; bulunamayanın eldeki sınırı korunur. Dönen: eksikler."""
    veri = ilce_sinirlari(dizin)
    for kod, b in belediyeler().items():
        if b.get("ilce") and (r := ilce_sorgula(b["ilce"], b["il"])):
            veri[kod] = r
    (dizin / ILCE_DOSYASI).write_text(
        json.dumps(veri, ensure_ascii=False, separators=(",", ":"), sort_keys=True), "utf-8")
    return [k for k, b in belediyeler().items() if b.get("ilce") and k not in veri]


def yer_sorgula(ad: str, ilce: str, il: str) -> dict | None:
    if (sonuc := _nominatim(f"{ad}, {ilce}, {il}")) is None:
        return None
    for r in sonuc:
        if r.get("category") in ("leisure", "landuse", "amenity") and _sade(ilce) in _sade(r.get("display_name", "")):
            g = halkalar(r.get("geojson") or {}, tol=0.00001)
            return {"g": g, "c": [round(float(r["lon"]), 6), round(float(r["lat"]), 6)]} if g else \
                {"c": [round(float(r["lon"]), 6), round(float(r["lat"]), 6)]}
    return {"yok": date.today().isoformat()}


# ---------------------------------------------------------------- toplu sorgu

def _eskimis(v: dict | None) -> bool:
    if v is None:
        return True
    if "yok" in v:
        try:
            return date.fromisoformat(v["yok"]) + YENIDEN_DENE < date.today()
        except ValueError:
            return True
    return False


def ihtiyaclar(kararlar, eslesme: dict[str, list[tuple[str, str]]]):
    """Havuzdaki kararlardan sorgulanacak yerler, yeni kararlar önce.

    `kararlar`: karar sözlükleri; `eslesme`: karar id → [(ilçe kodu, mahalle)].
    Dönen: {ilçe kodu: {"mahalle": {ad: tarih}, "yer": {ad: tarih}}}"""
    from .parsel import parseller
    out: dict[str, dict] = {}
    for k in kararlar:
        es = eslesme.get(k["id"], [])
        ps = parseller(k, [b for b, _ in es])
        t = k.get("tarih") or ""
        for p in ps:
            if not es and p.ilce == k["belediye"]:
                # Mahalle anmayan (ya da tapu mahallesiyle anan) karar: mahallesi parselin konumundan
                # bulunur (parsel_mahalleleri), bunun için ilçenin bütün mahalle sınırları gerekir
                d = out.setdefault(p.ilce, {"mahalle": {}, "yer": {}})
                for m in mahalleler(p.ilce):
                    d["mahalle"][m] = max(t, d["mahalle"].get(m, ""))
        if len(es) <= EN_COK_SINIR:   # parseli/yeri bulunamayan kararda da mahalle sınırları çizilir
            for b, m in es:
                d = out.setdefault(b, {"mahalle": {}, "yer": {}})
                d["mahalle"][m] = max(t, d["mahalle"].get(m, ""))
        if ps:
            continue
        ilce = k["belediye"] if belediyeler().get(k["belediye"], {}).get("ilce") else (es[0][0] if es else None)
        if ilce and (yerler := yer_adlari(k)):
            d = out.setdefault(ilce, {"mahalle": {}, "yer": {}})
            for y in yerler:
                d["yer"][y] = max(t, d["yer"].get(y, ""))
    return out


def topla(ihtiyac: dict, sure: float | None = None, ilceler: list[str] | None = None,
          onbellek: Path = ONBELLEK) -> dict[str, int]:
    """Eksik yer ve mahalle sınırlarını sorgular, ilçe dosyalarına yazar. `sure` saniye dolunca durur."""
    bitis = time.monotonic() + sure if sure else None
    bel = belediyeler()
    sayac: dict[str, int] = {}
    kodlar = [k for k in ilceler or sorted(ihtiyac, key=lambda k: -len(ihtiyac[k]["mahalle"]))
              if k in ihtiyac and k in bel]

    def doldu():
        return bitis is not None and time.monotonic() > bitis

    for kod in kodlar:
        veri, hazir = _oku(onbellek / f"{kod}.json"), yukle(kod, onbellek)
        n = 0
        for tur, fn in (("mahalle", mahalle_sorgula), ("yer", yer_sorgula)):
            for ad, _ in sorted(ihtiyac[kod][tur].items(), key=lambda x: x[1], reverse=True):
                if doldu():
                    break
                if _eskimis(hazir[tur].get(ad)) and (r := fn(ad, bel[kod]["ilce"], bel[kod]["il"])) is not None:
                    veri[tur][ad] = r
                    n += 1
        if n:
            yaz(kod, veri, onbellek)
        sayac[kod] = n
    return sayac
