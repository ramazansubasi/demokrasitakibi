"""Kararlardaki yerlerin geometrisi: ada/parsel (TKGM), yer adı ve mahalle sınırı (OpenStreetMap).

    python -m demokrasitakibi konum --sure 15            # havuzdaki kararlar için eksik konumları sorgula
    python -m demokrasitakibi konum --ilce istanbul-tuzla

Sonuçlar ilçe başına küçük JSON dosyalarında birikir:

    tohum/konum/<ilçe kodu>.json   depoda duran hazır konumlar (ör. Tuzla)
    veri/konum/<ilçe kodu>.json    toplama iş akışının önbelleği (havuzla birlikte saklanır)

Dosya biçimi:

    {"tkgm": {"ilce": 532, "mahalleler": {"Aydınlı": 166661, ...}},
     "parsel":  {"8068/1": {"m": "Aydınlı", "a": "118,00", "n": "Arsa", "g": [[[lon, lat], ...]]}
                 "9999/1": {"yok": "2026-12-16"}},          # bulunamadı (bir süre sonra yeniden denenir)
     "mahalle": {"Aydınlı": {"g": [...]}},
     "yer":     {"Kömürcü Sokak Parkı": {"g": [...], "c": [lon, lat]}}}

`g` bir ya da daha çok halkadan (dış sınır) oluşur; koordinatlar 6 haneye yuvarlanır,
mahalle sınırları sadeleştirilir. Sitede yalnız kararı olan yerler yayımlanır.

Geometri sırası (site.py _konum_yaz): parsel → yer adı → mahalle sınırları (en çok EN_COK_SINIR mahalle).
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from .http import USER_AGENT, get as _get, ssl_baglami
from .kayit import belediyeler, mahalleler
from .metin import kucuk

log = logging.getLogger(__name__)
TKGM = "https://cbsapi.tkgm.gov.tr/megsiswebapi.v3/api"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
TOHUM = Path(__file__).resolve().parents[2] / "tohum" / "konum"
ONBELLEK = Path("veri/konum")
YENIDEN_DENE = timedelta(days=180)   # bulunamayanlar bu kadar sonra yeniden sorgulanır
EN_COK_SINIR = 15                    # bundan çok mahalle anan kararda sınırlar çizilmez (ilçenin tümüne yakın)
TKGM_HATA_SINIRI = 10                # TKGM art arda bu kadar reddederse o gece parsel sorgusu bırakılır
EN_COK_MAHALLE = 15                  # ipucu yoksa bir parsel için denenecek en çok tapu mahallesi

# "Kömürcü Sokak Parkı", "Şehit Ahmet Yılmaz Parkı'nın" (büyük harfle başlayan 1-4 sözcük + Parkı)
_YER = re.compile(r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşü.'’]*\s+){1,4}Park)[ıi](?:n[ae]|n[ıi]n|nda|ndaki)?(?![\wçğıöşü])")


# ---------------------------------------------------------------- dosyalar

def bos() -> dict:
    return {"tkgm": {}, "parsel": {}, "mahalle": {}, "yer": {}}


def _oku(yol: Path) -> dict:
    try:
        return {**bos(), **json.loads(yol.read_text("utf-8"))}
    except (OSError, ValueError):
        return bos()


def yukle(kod: str, onbellek: Path = ONBELLEK, tohum: Path = TOHUM) -> dict:
    """Bir ilçenin konumları: depodaki hazır dosya + önbellek (geometrisi olan kayıt üstün)."""
    t, o = _oku(tohum / f"{kod}.json"), _oku(onbellek / f"{kod}.json")
    out = bos()
    out["tkgm"] = o["tkgm"] or t["tkgm"]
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


# ---------------------------------------------------------------- TKGM

def _json(url: str, tries: int = 3):
    """TKGM yanıtı; 404 ("Parsel Bulunamadı") None döner, ağ hataları yeniden denenir."""
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            return json.loads(urllib.request.urlopen(req, timeout=40, context=ssl_baglami()).read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == tries - 1:
                raise
        except (OSError, ValueError):
            if i == tries - 1:
                raise
        time.sleep(2 * (i + 1))


def tkgm_ilce(kod: str, veri: dict) -> dict:
    """İlçenin TKGM kimliği ve tapu mahalleleri (önbellekte yoksa sorgulanır)."""
    if veri["tkgm"].get("mahalleler"):
        return veri["tkgm"]
    b = belediyeler()[kod]
    il = next(f for f in _json(f"{TKGM}/idariYapi/ilListe")["features"]
              if kucuk(f["properties"]["text"]) == kucuk(b["il"]))
    ilce = next(f for f in _json(f"{TKGM}/idariYapi/ilceListe/{il['properties']['id']}")["features"]
                if kucuk(f["properties"]["text"]) == kucuk(b["ilce"]))
    mah = _json(f"{TKGM}/idariYapi/mahalleListe/{ilce['properties']['id']}")["features"]
    veri["tkgm"] = {"ilce": ilce["properties"]["id"],
                    "mahalleler": {f["properties"]["text"]: f["properties"]["id"] for f in mah}}
    return veri["tkgm"]


def _sira(mahalleler: dict[str, int], ipucu: str, karar_mahalleleri: list[str]) -> tuple[list, int]:
    """Denenecek tapu mahalleleri: ipucunda geçenler önce. Dönen ikinci değer: ipuçlu olanların sayısı."""
    ip = kucuk(ipucu)
    km = {kucuk(m) for m in karar_mahalleleri}
    def ad(m):
        return re.sub(r"\s+(?:mahallesi|mah\.?|köyü)$", "", kucuk(m)).strip()
    once = [m for m in mahalleler if ad(m) and re.search(r"(?<![\wçğıöşü])" + re.escape(ad(m)) + r"(?![\wçğıöşü])", ip)]
    once += [m for m in mahalleler if m not in once and ad(m) in km]
    kalan = [m for m in mahalleler if m not in once]
    return once + kalan, len(once)


def parsel_sorgula(tkgm: dict, ada: str, parsel: str, ipucu: str = "", karar_mahalleleri=()) -> dict:
    """Parseli tapu mahallelerinde arar. İpucundaki mahallede bulunursa hemen döner; ipucu
    yoksa birden çok mahallede çıkan parsel belirsiz sayılır (yanlış yeri göstermemek için)."""
    sira, ipuclu = _sira(tkgm["mahalleler"], ipucu, list(karar_mahalleleri))
    bulunan = []
    for n, m in enumerate(sira[:max(EN_COK_MAHALLE, ipuclu)]):
        f = _json(f"{TKGM}/parsel/{tkgm['mahalleler'][m]}/{ada}/{parsel}")
        if f and f.get("geometry"):
            p = f.get("properties") or {}
            k = {"m": p.get("mahalleAd") or m, "a": p.get("alan"), "n": p.get("nitelik"),
                 "g": halkalar(f["geometry"])}
            if n < ipuclu:
                return k
            bulunan.append(k)
            if len(bulunan) > 1:
                return {"yok": date.today().isoformat(), "belirsiz": [b["m"] for b in bulunan]}
    if len(bulunan) == 1:
        return bulunan[0]
    return {"yok": date.today().isoformat()}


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
    Dönen: {ilçe kodu: {"parsel": {anahtar: (tarih, ipucu, mahalleler)}, "mahalle": {ad: tarih}, "yer": {ad: tarih}}}"""
    from .parsel import parseller
    out: dict[str, dict] = {}
    for k in kararlar:
        es = eslesme.get(k["id"], [])
        ps = parseller(k, [b for b, _ in es])
        t = k.get("tarih") or ""
        for p in ps:
            d = out.setdefault(p.ilce, {"parsel": {}, "mahalle": {}, "yer": {}})
            eski = d["parsel"].get(p.anahtar)
            if not eski or t > eski[0]:
                d["parsel"][p.anahtar] = (t, p.ipucu, [m for b, m in es if b == p.ilce])
            if not es and p.ilce == k["belediye"]:
                # Mahalle anmayan (ya da tapu mahallesiyle anan) karar: mahallesi parselin konumundan
                # bulunur (parsel_mahalleleri), bunun için ilçenin bütün mahalle sınırları gerekir
                for m in mahalleler(p.ilce):
                    d["mahalle"][m] = max(t, d["mahalle"].get(m, ""))
        if len(es) <= EN_COK_SINIR:   # parseli/yeri bulunamayan kararda da mahalle sınırları çizilir
            for b, m in es:
                d = out.setdefault(b, {"parsel": {}, "mahalle": {}, "yer": {}})
                d["mahalle"][m] = max(t, d["mahalle"].get(m, ""))
        if ps:
            continue
        ilce = k["belediye"] if belediyeler().get(k["belediye"], {}).get("ilce") else (es[0][0] if es else None)
        if ilce and (yerler := yer_adlari(k)):
            d = out.setdefault(ilce, {"parsel": {}, "mahalle": {}, "yer": {}})
            for y in yerler:
                d["yer"][y] = max(t, d["yer"].get(y, ""))
    return out


def topla(ihtiyac: dict, sure: float | None = None, ilceler: list[str] | None = None,
          es_zamanli: int = 3, onbellek: Path = ONBELLEK) -> dict[str, int]:
    """Eksik konumları sorgular ve ilçe dosyalarına yazar. `sure` saniye dolunca durur.

    Önce bütün ilçelerin yer ve mahalle sınırları (OSM), sonra parseller (TKGM): on binlerce parsel
    süreyi tek başına bitirdiği için sınırlara hiç sıra gelmiyordu."""
    bitis = time.monotonic() + sure if sure else None
    bel = belediyeler()
    sayac: dict[str, int] = {}
    kodlar = [k for k in ilceler or sorted(ihtiyac, key=lambda k: -len(ihtiyac[k]["parsel"]))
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

    ret = 0   # art arda başarısız TKGM sorgusu
    for kod in kodlar:
        if doldu() or ret >= TKGM_HATA_SINIRI:
            break
        if not ihtiyac[kod]["parsel"]:
            continue
        veri, hazir = _oku(onbellek / f"{kod}.json"), yukle(kod, onbellek)
        try:
            tkgm = tkgm_ilce(kod, veri)
        except Exception as e:
            log.warning("%s: TKGM ilçe bilgisi alınamadı: %s", kod, e)
            ret += 1
            continue
        isler = sorted(((a, v) for a, v in ihtiyac[kod]["parsel"].items() if _eskimis(hazir["parsel"].get(a))),
                       key=lambda x: x[1][0], reverse=True)

        def bir(is_):
            nonlocal ret
            a, (_, ipucu, mah) = is_
            if doldu() or ret >= TKGM_HATA_SINIRI:
                return a, None
            ada, parsel = a.split("/")
            try:
                r = parsel_sorgula(tkgm, ada, parsel, ipucu, mah)
                ret = 0
                return a, r
            except Exception as e:
                ret += 1
                log.warning("%s %s: %s", kod, a, e)
                return a, None

        n = 0
        with ThreadPoolExecutor(es_zamanli) as ex:
            for a, sonuc in ex.map(bir, isler):
                if sonuc is not None:
                    veri["parsel"][a] = sonuc
                    n += 1
                    if n % 50 == 0:
                        yaz(kod, veri, onbellek)
        yaz(kod, veri, onbellek)
        sayac[kod] = sayac.get(kod, 0) + n
    if ret >= TKGM_HATA_SINIRI:
        log.warning("TKGM art arda %d sorguyu reddetti; parseller sonraki geceye kaldı", ret)
    return sayac
