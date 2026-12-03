"""Statik site için havuzdan JSON dışa aktarma.

    python -m demokrasitakibi site --cikti site

`site/` klasöründeki sayfa (index.html) bu dosyaları okur:

    veri/index.json                          ilçeler, mahalleler, sayılar, konu dağılımları
                                             (`konular`: mahalleyle eşleşenler, `konular_tum`: tüm havuz)
    veri/mahalle/<ilce-slug>/<mahalle-slug>.json   o mahalleyi anan kararlar (yeniden eskiye)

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
    ("İsim verme", r"isim veril|ismi veril|ad[ıi] veril|ad[ıi]n[ıi]n\b.{0,40}veril|isminin|isimlendir"),
    ("Şirket ve iştirak", r"sermaye|rüçhan|iştirak|şirket"),
    ("Bütçe", r"bütçe|kesin hesa|yıllara sari|haciz|haczed|borçlanma|kredi kullan|ödenek|gelir hesab|tahakkuk|mali destek|nakdi destek|aktarım"),
    ("Kentsel dönüşüm", r"riskli alan|riskli yapı|yenileme alanı|rezerv yapı|kentsel dönüşüm|kentsel yenileme"),
    ("Taşınmaz", r"taşınmaz|gayrimenkul|tahsis|satış|devr|devir|bağış|kira|irtifak|takas|trampa|kamulaştır"),
    ("İmar", r"imar|plan değişikli|plan tadilat|plan not|plan teklif|\bn[iı]p\b|\bu\.?[iı]\.?p\b|kanip|kauip|ölçekli"
             r"|parselasyon|\bparsel|\bada\b|yapılaşma|kırsal yerleşik|mahalle sınır|ticaret uygulaması|zemin kat"),
    ("Ruhsat ve denetim", r"içkili yer|ruhsat|özel güvenlik|umuma açık|zabıta|denetim"),
    ("Ulaşım", r"otopark|trafik|ulaşım|otobüs|metro|tramvay|durak|tek yön|yol\b|cadde|sokak|deniz araç|gemi|iett"),
    ("Ücret tarifesi", r"tarife"),
    ("Altyapı ve temizlik", r"doğalgaz|doğal gaz|alt ?yapı|kanalizasyon|içme suyu|yağmur suyu|elektrik|aydınlatma|çöp|atık|temizlik"),
    ("Park ve yeşil alan", r"park|yeşil alan|ağaç|bahçe|koru"),
    ("Sosyal hizmet", r"kreş|sosyal|yardım|engelli|yaşlı|öğrenci|burs|kurs|gıda|sağlık|spor|kültür|eğitim|çocuk|genç|kadın|kent lokanta|tohum|tarım|tiyatro|yarışma|festival"),
    ("Protokol ve işbirliği", r"protokol|kardeş şehir|kardeş kent|iş ?birliği|hibe|(?<!oy)(?<!oy )birliği"),
    ("Kurumsal işleyiş", r"yönetmeli|yönerge|komisyon|encümen|seçimi|kadro|ihdas|huzur hakkı|faaliyet raporu|stratejik plan|performans program"
                         r"|başkan vekil|başkanlık divan|tatil|yetki|vekil|yurt ?dışı|görevlendir|pasaport|birim ad|müdürlü|karar özet|kent konsey"
                         r"|meclis toplantı|dilek|önerge"),
]
# Bilgi taşımayan başlıklar: "Adalar Belediye Meclisi kararı 2026/3", "08.01.2026 tarihli ve 2026/011 sayılı karar"
_BOS_BASLIK = re.compile(r"^(?:.*meclis(?:i)? kararı\s*\d+/\d+|meclis kararı(?:\s*\d+/\d+)?|[\d.,]+ tarihli ve [\d/]+ sayılı karar"
                         r"|meclis kararı alınması|meclise takdim|teklif)\W*$")
# Karar metninde konuyu söyleyen satır: "TEKLİF ÖZÜ : ...", "KONU : ...", İBB'de "BAŞKANLIK MAKAMINA ..."
_OZ = re.compile(r"(?:teklif(?:in)?\s*özü|kararın konusu|\bkonu)\s*[_\s]*:\s*[_\s]*(.{4,200}?)(?=\s+teklif(?:in)?[\s_]*:|\n|$)")
# "Plan ve Bütçe Komisyonu", "Sağlık ve Sosyal Hizmet Komisyonu" gibi adlar konuyu yanıltmasın
_KOMISYON = re.compile(r"(?:plan ve bütçe|imar ve bayındırlık|imar|hukuk|sağlık ve sosyal hizmet|sosyal hizmet|eğitim|kültür|gençlik|spor"
                       r"|engelliler|kadın|çevre|ulaşım|kentsel dönüşüm|tarife)[\w ,]{0,40}?\s+komisyon\w*")
_MAKAM = re.compile(r"başkanlık makamına\s*(.{20,400})")
METIN_SINIRI = 20000

_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", kucuk(s).translate(_TR)).strip("-")


def _eslestir(metin: str) -> str | None:
    for ad, rx in KATEGORILER:
        if re.search(rx, metin):
            return ad
    return None


def kategori(k: dict) -> str:
    """Başlık ve konudan, bunlar bilgi taşımıyorsa karar metninin konu satırından kategori."""
    baslik = " ".join(p for p in (kucuk(k.get("baslik") or "").strip(), kucuk(k.get("konu") or "").strip())
                      if p and not _BOS_BASLIK.match(p))
    metin = kucuk((k.get("metin") or "")[:3000])
    adaylar = [baslik]
    if m := _OZ.search(metin):
        adaylar.append(m.group(1))
    if m := _MAKAM.search(metin):
        adaylar.append(m.group(1))
    if not baslik:
        adaylar.append(metin[:600])
    for a in adaylar:
        if a and (ad := _eslestir(_KOMISYON.sub(" ", a)) or _eslestir(a)):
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


def disa_aktar(veritabani: str | Path, cikti: str | Path) -> dict:
    """Havuzu siteye uygun JSON dosyalarına yazar, index içeriğini döndürür."""
    cikti = Path(cikti) / "veri"
    kayit = belediyeler()
    ad = {k: b["ad"] for k, b in kayit.items()}
    ilceler = {k: b for k, b in kayit.items() if b.get("ilce")}

    gruplar: dict[tuple[str, str], list[dict]] = defaultdict(list)
    tum: dict[str, dict] = {}
    if Path(veritabani).exists():
        db = sqlite3.connect(veritabani)
        rows = db.execute("SELECT m.belediye, m.mahalle, k.veri FROM karar_mahalle m JOIN karar k ON k.id = m.karar_id")
        for bel, mah, veri in rows:
            if bel not in ilceler:
                continue  # ilçesi bilinmeyen eşleşme (ör. yalnız İBB kodu): sayfası yok
            k = json.loads(veri)
            r = tum.setdefault(k["id"], _kayit(k, ad))
            r.setdefault("mahalleler", []).append({"ilce": ilceler[bel]["ilce"], "ad": mah})
            gruplar[(bel, mah)].append(r)
        toplam = db.execute("SELECT COUNT(*) FROM karar").fetchone()[0]
        konular_tum = Counter()
        for (veri,) in db.execute("SELECT veri FROM karar"):
            k = json.loads(veri)
            konular_tum[k.get("kategori") or kategori(k)] += 1
        db.close()
    else:
        toplam = 0
        konular_tum = Counter()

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
        index_ilceler.append({"kod": kod, "ad": b["ilce"], "slug": slug(b["ilce"]), "belediye_ad": b["ad"],
                              "durum": b.get("durum"), "mahalleler": liste})

    konular = Counter(r["kategori"] for r in tum.values())
    en_cok = sorted(((len(v), ilceler[k[0]]["ilce"], k[1]) for k, v in gruplar.items()), reverse=True)[:8]
    index = {
        "guncellendi": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "toplam_karar": toplam,
        "mahalleli_karar": len(tum),
        "ilceler": index_ilceler,
        "konular": dict(konular.most_common()),
        "konular_tum": dict(konular_tum.most_common()),
        "en_cok": [{"ilce": i, "ad": m, "slug": slug(m), "ilce_slug": slug(i), "sayi": n} for n, i, m in en_cok],
    }
    cikti.mkdir(parents=True, exist_ok=True)
    (cikti / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), "utf-8")
    return index
