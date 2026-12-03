"""Statik site için havuzdan JSON dışa aktarma.

    python -m demokrasitakibi site --cikti site

`site/` klasöründeki sayfa (index.html) bu dosyaları okur:

    veri/index.json                          ilçeler, mahalleler, sayılar, konu dağılımları
                                             (`konular`: mahalleyle eşleşenler, `konular_tum`: tüm havuz)
    veri/mahalle/<ilce-slug>/<mahalle-slug>.json   o mahalleyi anan kararlar (yeniden eskiye)
    veri/kapsam/istanbul/<yil>.json          o yılın bütün kararları ("Tüm ilçeler")
    veri/kapsam/<ilce-slug>/<yil>.json       ilçe belediyesinin ve ilçenin mahallelerini anan
                                             İBB kararları ("Tüm mahalleler"); tarihsizler <yil>=tarihsiz

Bir kararın hangi mahalle sayfasında görüneceğini `karar_mahalle` tablosu
belirler: satırdaki `belediye`, mahallenin bağlı olduğu ilçe belediyesinin kodudur
(İBB kararları da ilgili ilçenin koduyla yazılır).
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .kayit import belediyeler, mahalleler
from .metin import kucuk

# Sıra önemli: ilk eşleşen kategori seçilir ("parka isim verilmesi" → İsim verme).
KATEGORILER: list[tuple[str, str]] = [
    ("İsim verme", r"isim veril|ad[ıi] veril|adının veril|isminin veril|isimlendir"),
    ("Bütçe", r"bütçe|kesin hesap|borçlanma|kredi kullan|ödenek"),
    ("Kentsel dönüşüm", r"riskli alan|riskli yapı|rezerv yapı|kentsel dönüşüm|kentsel yenileme"),
    ("Taşınmaz", r"taşınmaz|tahsis|satış|devr|devir|bağış|kiraya|kiralan|irtifak|takas"),
    ("İmar", r"imar|plan değişikli|plan tadilat|parselasyon|\bparsel|\bada\b"),
    ("Ulaşım", r"otopark|trafik|ulaşım|otobüs|metro|tramvay|durak|tek yön|yol\b|cadde|sokak"),
    ("Park ve yeşil alan", r"park|yeşil alan|ağaç|bahçe|koru"),
    ("Sosyal hizmet", r"kreş|sosyal|yardım|engelli|yaşlı|öğrenci|burs|kurs|gıda"),
    ("Ücret tarifesi", r"tarife"),
    ("Protokol ve işbirliği", r"protokol|kardeş şehir|işbirliği|hibe|birliği"),
    ("Kurumsal işleyiş", r"yönetmeli|yönerge|komisyon|encümen|seçimi|kadro|ihdas|huzur hakkı|faaliyet raporu|stratejik plan|performans program"),
]
METIN_SINIRI = 20000
KAPSAM_METIN_SINIRI = 3000  # İstanbul ve ilçe listelerinde (yıl dosyaları) metin bu kadar

_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", kucuk(s).translate(_TR)).strip("-")


def kategori(k: dict) -> str:
    metin = kucuk(" ".join([k.get("baslik") or "", k.get("konu") or ""])) or kucuk((k.get("metin") or "")[:600])
    for ad, rx in KATEGORILER:
        if re.search(rx, metin):
            return ad
    return "Diğer"


def oylama(metin: str) -> str | None:
    m = kucuk(metin or "")
    if re.search(r"oy\s*birliği", m):
        return "Oybirliği"
    if re.search(r"oy\s*çokluğu", m):
        return "Oy çokluğu"
    return None


def _kayit(k: dict, ad: dict[str, str]) -> dict:
    metin = k.get("metin") or ""
    return {
        "id": k["id"],
        "belediye": k["belediye"],
        "belediye_ad": ad.get(k["belediye"], k["belediye"]),
        "tarih": k.get("tarih"),
        "karar_no": k.get("karar_no"),
        "baslik": k.get("baslik") or k.get("konu") or "",
        "konu": k.get("konu") or "",
        "kategori": k.get("kategori") or kategori(k),
        "oylama": k.get("oylama") or oylama(metin),
        "aski_bitis": k.get("aski_bitis"),
        "halk_ozeti": k.get("halk_ozeti") or "",
        "kaynak_url": k.get("kaynak_url") or "",
        "belgeler": [b["url"] for b in k.get("belgeler", []) if b.get("url")],
        "metin": metin[:METIN_SINIRI],
        "metin_kisaltildi": len(metin) > METIN_SINIRI,
    }


def _yillar(ks: list[dict]) -> dict[str, dict[str, int]]:
    """{yıl: {kategori: sayı}}; tarihsiz kararlar "tarihsiz" anahtarında."""
    d: dict[str, Counter] = defaultdict(Counter)
    for r in ks:
        d[(r["tarih"] or "")[:4] or "tarihsiz"][r["kategori"]] += 1
    return {y: dict(c.most_common()) for y, c in sorted(d.items(), reverse=True)}


def _kapsam_yaz(kdir: Path, ks: list[dict]) -> dict:
    """Bir kapsamın (İstanbul ya da ilçe) kararlarını yıl yıl dosyalara yazar.

    Bu listeler büyük olabildiği için resmî metin KAPSAM_METIN_SINIRI'nda kesilir;
    tamamı mahalle dosyasında ve kaynakta durur.
    """
    yillar = _yillar(ks)
    for y in yillar:
        parca = [r for r in ks if ((r["tarih"] or "")[:4] or "tarihsiz") == y]
        parca.sort(key=lambda r: (r["tarih"] or "", r["id"]), reverse=True)
        hafif = []
        for r in parca:
            r = dict(r)
            if len(r["metin"]) > KAPSAM_METIN_SINIRI:
                r["metin"], r["metin_kisaltildi"] = r["metin"][:KAPSAM_METIN_SINIRI], True
            hafif.append(r)
        kdir.mkdir(parents=True, exist_ok=True)
        (kdir / f"{y}.json").write_text(json.dumps(hafif, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return {"sayi": len(ks), "yillar": yillar}


def disa_aktar(veritabani: str | Path, cikti: str | Path) -> dict:
    """Havuzu siteye uygun JSON dosyalarına yazar, index içeriğini döndürür."""
    cikti = Path(cikti) / "veri"
    kayit = belediyeler()
    ad = {k: b["ad"] for k, b in kayit.items()}
    ilceler = {k: b for k, b in kayit.items() if b.get("ilce")}

    gruplar: dict[tuple[str, str], list[dict]] = defaultdict(list)
    tum: dict[str, dict] = {}       # mahalleyle eşleşen kararlar
    hepsi: dict[str, dict] = {}     # havuzdaki bütün kararlar
    ilce_kararlari: dict[str, dict[str, dict]] = defaultdict(dict)
    if Path(veritabani).exists():
        db = sqlite3.connect(veritabani)
        eslesme: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for kid, bel, mah in db.execute("SELECT karar_id, belediye, mahalle FROM karar_mahalle ORDER BY rowid"):
            if bel in ilceler:  # ilçesi bilinmeyen eşleşme (ör. yalnız İBB kodu): sayfası yok
                eslesme[kid].append((bel, mah))
        for (veri,) in db.execute("SELECT veri FROM karar"):
            k = json.loads(veri)
            r = hepsi[k["id"]] = _kayit(k, ad)
            if k["belediye"] in ilceler:
                ilce_kararlari[k["belediye"]][r["id"]] = r
            if es := eslesme.get(k["id"]):
                tum[r["id"]] = r
                r["mahalleler"] = [{"ilce": ilceler[bel]["ilce"], "ad": mah} for bel, mah in es]
                for bel, mah in es:
                    gruplar[(bel, mah)].append(r)
                    ilce_kararlari[bel][r["id"]] = r  # İBB kararları da ilgili ilçede görünür
        toplam = len(hepsi)
        db.close()
    else:
        toplam = 0
    konular_tum = Counter(r["kategori"] for r in hepsi.values())

    mdir = cikti / "mahalle"
    index_ilceler = []
    for kod, b in sorted(ilceler.items(), key=lambda x: kucuk(x[1]["ilce"])):
        adlar = set(mahalleler(kod)) | {m for (bk, m) in gruplar if bk == kod}
        liste = []
        for m in sorted(adlar, key=kucuk):
            ks = sorted(gruplar.get((kod, m), []), key=lambda r: r["tarih"] or "", reverse=True)
            yillar = [int(r["tarih"][:4]) for r in ks if r["tarih"]]
            liste.append({"ad": m, "slug": slug(m), "sayi": len(ks),
                          "ilk": min(yillar) if yillar else None, "son": max(yillar) if yillar else None})
            if ks:
                yol = mdir / slug(b["ilce"]) / f"{slug(m)}.json"
                yol.parent.mkdir(parents=True, exist_ok=True)
                yol.write_text(json.dumps(ks, ensure_ascii=False, separators=(",", ":")), "utf-8")
        kapsam = _kapsam_yaz(cikti / "kapsam" / slug(b["ilce"]), list(ilce_kararlari[kod].values()))
        index_ilceler.append({"kod": kod, "ad": b["ilce"], "slug": slug(b["ilce"]), "belediye_ad": b["ad"],
                              "durum": b.get("durum"), **kapsam, "mahalleler": liste})

    konular = Counter(r["kategori"] for r in tum.values())
    en_cok = sorted(((len(v), ilceler[k[0]]["ilce"], k[1]) for k, v in gruplar.items()), reverse=True)[:8]
    index = {
        "guncellendi": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "toplam_karar": toplam,
        "mahalleli_karar": len(tum),
        "istanbul": _kapsam_yaz(cikti / "kapsam" / "istanbul", list(hepsi.values())),
        "ilceler": index_ilceler,
        "konular": dict(konular.most_common()),
        "konular_tum": dict(konular_tum.most_common()),
        "en_cok": [{"ilce": i, "ad": m, "slug": slug(m), "ilce_slug": slug(i), "sayi": n} for n, i, m in en_cok],
    }
    cikti.mkdir(parents=True, exist_ok=True)
    (cikti / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), "utf-8")
    return index
