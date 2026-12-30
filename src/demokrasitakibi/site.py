"""Statik site için havuzdan JSON dışa aktarma.

    python -m demokrasitakibi site --cikti site

`site/` klasöründeki sayfa (index.html) bu dosyaları okur:

    veri/index.json                          ilçeler, mahalleler, sayılar, konu dağılımları
                                             (`iller[].konular`: mahalleyle eşleşenler, `konular_tum`: ilin tamamı)
    veri/mahalle/<ilce-slug>/<mahalle-slug>.json.gz   o mahalleyi anan kararlar (yeniden eskiye)
    veri/kapsam/<il-slug>/<yil>.json.gz         ildeki bütün kararlar, yıl yıl ("Tüm ilçeler"; istanbul, ankara);
                                             "Tüm iller" görünümü il dosyalarını tarayıcıda birleştirir
    veri/kapsam/<ilce-slug>/<yil>.json.gz       ilçe belediyesinin ve ilçenin mahallelerini anan
                                             büyükşehir kararları ("Tüm mahalleler"); tarihsizler <yil>=tarihsiz
    veri/karar/<parca>.json.gz               {id: karar} — resmî metniyle birlikte her karar bir kez;
                                             <parca> = karar_parcasi(id). Karara özel link (#karar/<id>)
                                             ve kartlardaki "Resmî metin" buradan yüklenir.
    veri/gundem/<ilce-slug>.json             kararlarını yayımlamayan belediyenin meclis gündemleri
                                             (tohum/gundem/<kod>.json); karar sayılarına girmez

Listelerde (mahalle ve kapsam dosyaları) resmî metin yoktur: aynı metin onlarca
mahallede tekrarlanınca site GitHub Pages'in 1 GB sınırına dayanıyordu.

İlçe belediyesinin hiçbir mahalleyi anmayan kararları `ilce_geneli: true` taşır
(meclis seçimleri, bütçe, kadro, tarifeler gibi bütün ilçeyi ilgilendiren kararlar).

Metninde bilinen mahalle adı geçmeyen ama ada/parsel anan ilçe kararının mahallesi,
parselin konumu bugünkü mahalle sınırlarının içine düşürülerek bulunur (konum.parsel_mahalleleri);
kararlar parseli çoğu kez tapu mahallesiyle anar (Tuzla "Merkez Mahallesi" = bugün Postane vb.).

Bir kararın hangi mahalle sayfasında görüneceğini bunun dışında `karar_mahalle` tablosu
belirler: satırdaki `belediye`, mahallenin bağlı olduğu ilçe belediyesinin kodudur
(İBB kararları da ilgili ilçenin koduyla yazılır).
"""
from __future__ import annotations

import gzip
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import konum as _konum
from .gundem import benzerlik
from .ilce import anilan_ilceler, ozetteki_mahalleler, yer_karari
from .kayit import _yukle, belediyeler, belediyenin_ili, buyuksehir_kodu, mahalleler
from .metin import kucuk
from .ilgili import atiflar, ilgili_kararlar
from .parsel import parseller
from .tckn import kisisel_sil, tc_temizle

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
GUNDEM_KLASORU = Path("tohum/gundem")
_PARCA = re.compile(r":([0-9a-f]{3})")


def karar_parcasi(kid: str) -> str:
    """Kararın veri/karar/ altındaki dosyası: kimliğin özetinin ilk 3 hanesi (4096 dosya).

    Sayfadaki karParca() ile aynı kural; kimlik beklenen biçimde değilse "_".
    """
    m = _PARCA.search(kid)
    return m.group(1) if m else "_"


def _hafif(r: dict) -> dict:
    """Listelerdeki kayıt: resmî metin ve ilgili kararların ayrıntısı olmadan (kartta açılınca veri/karar/'dan yüklenir)."""
    h = {k: v for k, v in r.items() if k not in ("metin", "metin_kisaltildi")}
    if "ilgili" in h:  # listede yalnız kimlik ve neden; başlık ve tarih veri/karar/'da
        h["ilgili"] = [x[:2] for x in h["ilgili"]]
    return h


def _yaz(yol: Path, veri) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    metin = json.dumps(veri, ensure_ascii=False, separators=(",", ":"))
    if yol.suffix == ".gz":  # GitHub Pages sitesi en fazla 1 GB olabiliyor; kararlar ve listeler sıkıştırılır, sayfa açar
        yol.write_bytes(gzip.compress(metin.encode("utf-8"), 6, mtime=0))
    else:
        yol.write_text(metin, "utf-8")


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


def _donem(ham: dict) -> str | None:
    """Günü yayımlanmamış kararın bilinen ayı ya da yılı: "2023-02", "2019"."""
    m = re.fullmatch(r"20\d\d(?:-(?:0[1-9]|1[0-2]))?", str(ham.get("ay") or ham.get("yil") or ""))
    return m and m.group(0)


def _yil(r: dict) -> str:
    """Kararın yılı; tarihi yoksa bilinen döneminin yılı, o da yoksa "tarihsiz"."""
    return (r["tarih"] or "")[:4] or r.get("donem", "")[:4] or "tarihsiz"


def _kayit(k: dict, ad: dict[str, str]) -> dict:
    k = tc_temizle(k)  # havuz zaten temiz; eski bir havuzla üretilen site de temiz çıksın
    metin = k.get("metin") or ""
    donem = None if k.get("tarih") else _donem(k.get("ham") or {})
    return {
        "id": k["id"],
        "belediye": k["belediye"],
        "belediye_ad": ad.get(k["belediye"], k["belediye"]),
        "tarih": k.get("tarih"),
        **({"donem": donem} if donem else {}),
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


# Üye seçimi kararları: komisyon, encümen, başkan vekili, divan
_SECIM = re.compile(r"seçim|seçil|başkan vekil|divan üye|encümen üye|komisyon üye")
# "1- Filiz AKYOL AKAR, 2- Abdurrahman İSENÇ, ..., 5- Dilek ATEŞ’in seçilmeleri"
_UYE = re.compile(r"(?<!\d)\d{1,2}\s*[-–.)]\s*(?:(?:Av|Dr|Prof|Doç)\.\s*)?"
                  r"((?:[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû]+\s+){1,3}[A-ZÇĞİÖŞÜ]{2,}(?:\s+[A-ZÇĞİÖŞÜ]{2,})?)(?![a-zçğıöşü])")


def _ad(s: str) -> str:
    """"Filiz AKYOL AKAR" → "Filiz Akyol Akar" (Türkçe büyük/küçük harf)."""
    return " ".join(kucuk(w)[:1].replace("i", "İ").upper() + kucuk(w)[1:] for w in s.split())


def uye_fotolari() -> dict[str, dict]:
    """Belediye kodu → {"kaynak": resmî sayfa, "uyeler": {ad: fotoğraf adresi}}."""
    return _yukle("meclis_uyeleri.json")["belediyeler"]


def secilen_uyeler(k: dict, uyeler: dict[str, str] | None) -> list[str]:
    """Üye seçimi kararında seçilenler, metindeki sırayla. Yalnız üye listesi olan belediyelerde.

    Metindeki ad listedeki adın başıysa (evlilikle eklenen soyadı: "Duygu Keskin" →
    "Duygu Keskin Sabu") listedeki ad kullanılır."""
    if not uyeler or not _SECIM.search(kucuk(f"{k.get('baslik') or ''} {k.get('konu') or ''}")):
        return []
    metin = re.sub(r"\s+", " ", k.get("metin") or "")
    if (i := metin.rfind("K A R A R")) > 0:
        metin = metin[i:]
    out: list[str] = []
    for m in _UYE.finditer(metin):
        ad = _ad(m.group(1))
        tam = next((u for u in uyeler if u == ad or u.startswith(ad + " ")), ad)
        if tam not in out:
            out.append(tam)
    return out if len(out) >= 1 else []


_OZET_KISILER = re.compile(r"Kararda adı geçen kişiler: ([^.]+)\.")
_KISI = re.compile(r"[A-ZÇĞİÖŞÜ][\wçğıöşüâîû'’-]+(?: [A-ZÇĞİÖŞÜ][\wçğıöşüâîû'’-]*\.?){1,3}")


def _ozet_uyeleri(k: dict) -> list[str]:
    """Üye listesi olmayan belediyede seçim kararıyla seçilenler, özetteki kişi listesinden.

    Listenin yalnız seçilenlerden oluştuğu kesin değilse (yerine seçim, adaylar, özette yazan üye
    sayısıyla uyuşmama) boş döner."""
    ozet = k.get("halk_ozeti") or ""
    if not re.search(r"seçim|seçil", kucuk(k.get("baslik") or "")) and not re.search(r"\b(?:üye|kâtip|vekil)\w*[^.]*seç", ozet):
        return []
    if not re.search(r"seç(?:il|ti)", ozet) or re.search(r"yerine|aday|yedek|istifa|boşalan|öner", ozet):
        return []
    if not (m := _OZET_KISILER.search(ozet)):
        return []
    adlar = [a.strip() for a in re.split(r",| ve ", m.group(1)) if a.strip()]
    if not all(_KISI.fullmatch(a) for a in adlar):
        return []
    sayi = re.search(r"\b(\d+) (?:kişilik|üyeli|meclis üyesi|üye)", ozet[:m.start()])
    return adlar if not sayi or int(sayi.group(1)) == len(adlar) else []


def _yillar(ks: list[dict]) -> dict[str, dict[str, int]]:
    """{yıl: {kategori: sayı}}; tarihsiz kararlar "tarihsiz" anahtarında."""
    d: dict[str, Counter] = defaultdict(Counter)
    for r in ks:
        d[_yil(r)][r["kategori"]] += 1
    return {y: dict(c.most_common()) for y, c in sorted(d.items(), reverse=True)}


def _kaynak_sayfa(b: dict) -> str | None:
    """Belediyenin meclis kararları sayfası; kaynak bir API ise belediyenin sitesi."""
    k = b.get("kaynak") or ""
    if k.startswith("http") and "api" not in k.lower():
        return k
    return b.get("site") or None


def _kapsam_yaz(kdir: Path, ks: list[dict], ilce_kodlari) -> dict:
    """Bir kapsamın (il ya da ilçe) kararlarını yıl yıl, metinsiz dosyalara yazar.

    ``yillar_il``: yalnız il (büyükşehir) meclisi kararlarının yıllık sayıları; sitedeki
    "İl / İlçe meclisi" süzgeci ilçe sayısını ``yillar - yillar_il`` diye bulur."""
    yillar = _yillar(ks)
    for y in yillar:
        parca = [r for r in ks if _yil(r) == y]
        parca.sort(key=lambda r: (r["tarih"] or r.get("donem", ""), r["id"]), reverse=True)
        _yaz(kdir / f"{y}.json.gz", [_hafif(r) for r in parca])
    return {"sayi": len(ks), "ozetli": sum(1 for r in ks if r["halk_ozeti"]), "yillar": yillar,
            "yillar_il": _yillar([r for r in ks if r["belediye"] not in ilce_kodlari])}


def _gundem_karar_bagla(toplantilar: list[dict], kararlar: list[dict], gun: int = 35) -> None:
    """Kararı sonradan yayımlanan gündem maddesine `karar` (id) yazar.

    Karar toplantı günü ya da en çok `gun` gün sonra alınmış olmalı, maddenin konu sözcüklerinin
    neredeyse tamamı ve bütün sayıları kararın konusunda geçmeli. Kısa konular ("Huzur Hakkı")
    ayırt edici olmadığından bağlanmaz; bir karar tek maddeye, en benzerine verilir."""
    bagli = {m["karar"] for t in toplantilar for m in t["maddeler"] if m.get("karar")}
    adaylar = []
    for k in kararlar:
        if k["id"] in bagli or not k["tarih"]:
            continue
        for t in toplantilar:
            fark = (date.fromisoformat(k["tarih"]) - date.fromisoformat(t["tarih"])).days
            if not 0 <= fark <= gun:
                continue
            for m in t["maddeler"]:
                if "karar" not in m and "sonuc" not in m and len(m["konu"].split()) >= 6:
                    if (s := benzerlik(m["konu"], f"{k['konu']} {k['baslik']}")) >= 0.9:
                        adaylar.append((s, -fark, k["id"], m))
    for _, _, kid, m in sorted(adaylar, key=lambda x: x[:3], reverse=True):
        if kid not in bagli and "karar" not in m:
            m["karar"] = kid
            bagli.add(kid)


def _gundem_yaz(cikti: Path, kod: str, b: dict, klasor: Path, hepsi) -> tuple[dict | None, Counter]:
    """Belediyenin gündem dosyasını veri/gundem/ altına yazar; (özet sayılar, mahalle → madde sayısı) döndürür.

    Gündem maddesi karar değildir: yalnız sonucu yayımlanmış maddede `karar` (karar id) ya da
    `sonuc` ({metin, kaynak}) bulunur. Havuzda olmayan karara bağlantı verilmez."""
    yol = klasor / f"{kod}.json"
    if not yol.exists():
        return None, Counter()
    toplantilar = json.loads(yol.read_text("utf-8"))
    _gundem_karar_bagla(toplantilar, [k for k in hepsi.values() if k["belediye"] == kod])
    mahalle: Counter = Counter()
    for t in toplantilar:
        for m in t["maddeler"]:
            m["konu"] = kisisel_sil(m["konu"])
            m["kategori"] = kategori({"konu": m["konu"]})
            if m.get("karar") not in hepsi:
                m.pop("karar", None)
            mahalle.update(m.get("mahalleler", ()))
    toplantilar.sort(key=lambda t: t["tarih"], reverse=True)
    _yaz(cikti / "gundem" / f"{slug(b['ilce'])}.json", toplantilar)
    return {"toplanti": len(toplantilar), "madde": sum(len(t["maddeler"]) for t in toplantilar)}, mahalle


def _konum_yaz(cikti: Path, hepsi: dict[str, dict], yerler: dict[str, tuple], ilceler: dict,
               onbellek: Path, tohum: Path, sinir: dict[str, list[tuple[str, str]]],
               ilce_sinir: dict[str, list[str]]) -> None:
    """veri/konum/<ilçe>.json dosyalarını yazar ve kararlara `konum` alanını ekler.

    `yerler`: karar id → ("p", [(ilçe kodu, "ada/parsel"), ...]) | ("y", ilçe kodu, [yer adları]).
    `sinir`: karar id → [(ilçe kodu, mahalle), ...]; parseli ya da yeri bulunamayan kararda bu
    mahallelerin sınırları çizilir. `ilce_sinir`: mahalle anmayan karar id → adıyla sayılan ilçelerin
    kodları; sınırları veri/konum/ilce-<ilçe>.json dosyalarındadır. Yalnız geometrisi bilinen yerler yayımlanır."""
    parsel_kararlari: dict[tuple[str, str], list[str]] = defaultdict(list)
    for kid, y in yerler.items():
        if y[0] == "p":
            for ilce, a in y[1]:
                parsel_kararlari[(ilce, a)].append(kid)
    kodlar = {i for y in yerler.values() for i in ([i for i, _ in y[1]] if y[0] == "p" else [y[1]])}
    kodlar |= {i for ms in sinir.values() for i, _ in ms}
    mahalle_g: dict[str, dict] = {}
    dosyalar: dict[str, dict] = {}
    for kod in sorted(kodlar & set(ilceler)):
        kn = _konum.yukle(kod, onbellek, tohum)
        mahalle_g[kod] = kn["mahalle"]
        out = dosyalar[kod] = {"p": {}, "y": {}, "m": {}}
        sl = slug(ilceler[kod]["ilce"])
        for (ilce, a), ids in parsel_kararlari.items():
            if ilce != kod or "g" not in kn["parsel"].get(a, {}):
                continue
            out["p"][a] = {k: v for k, v in kn["parsel"][a].items() if k in ("g", "m", "a", "n")}
            for i in ids:
                hepsi[i].setdefault("konum", {"p": []})["p"].append(f"{sl}:{a}")
        for kid, y in yerler.items():
            if y[0] == "p" or y[1] != kod:
                continue
            for n in y[2]:
                v = kn["yer"].get(n) or {}
                if "g" in v or "c" in v:
                    out["y"][n] = {k: v[k] for k in ("g", "c") if k in v}
                    hepsi[kid]["konum"] = {"y": f"{sl}:{n}"}
                    break
    for kid, ms in sinir.items():
        if "konum" in hepsi[kid]:
            continue
        cizilen = [(b, m) for b, m in ms if (mahalle_g.get(b, {}).get(m) or {}).get("g")]
        if len(cizilen) < len(ms):
            continue  # eksik sınırla çizilen harita kararın kapsamını yanlış gösterir
        for b, m in cizilen:
            dosyalar[b]["m"][m] = {"g": mahalle_g[b][m]["g"]}
        if cizilen:
            hepsi[kid]["konum"] = {"m": [f"{slug(ilceler[b]['ilce'])}:{m}" for b, m in cizilen]}
    ilce_g = _konum.ilce_sinirlari(tohum) if ilce_sinir else {}
    cizilen_ilceler: set[str] = set()
    for kid, kods in ilce_sinir.items():
        if "konum" not in hepsi[kid] and all((ilce_g.get(b) or {}).get("g") for b in kods):
            hepsi[kid]["konum"] = {"i": [slug(ilceler[b]["ilce"]) for b in kods]}
            cizilen_ilceler.update(kods)
    for b in cizilen_ilceler:
        _yaz(cikti / "konum" / f"ilce-{slug(ilceler[b]['ilce'])}.json", {"ad": ilceler[b]["ilce"], "g": ilce_g[b]["g"]})
    for kod, out in dosyalar.items():
        if out["p"] or out["y"] or out["m"]:
            _yaz(cikti / "konum" / f"{slug(ilceler[kod]['ilce'])}.json", out)


def _ilgili_ekle(hepsi: dict[str, dict], yerler: dict[str, tuple], atif: dict[str, list]) -> None:
    """Kararlara `ilgili` alanı: [[id, neden, tarih, başlık, belediye, karar no], ...] (ilgili.py)."""
    parsel = {kid: y[1] for kid, y in yerler.items() if y[0] == "p"}
    yer = {kid: [(y[1], kucuk(a)) for a in y[2]] for kid, y in yerler.items() if y[0] == "y"}
    for kid, liste in ilgili_kararlar(hepsi, parsel, yer, atif).items():
        hepsi[kid]["ilgili"] = [[i, n, hepsi[i]["tarih"], hepsi[i]["baslik"][:160], hepsi[i]["belediye_ad"],
                                 hepsi[i]["karar_no"]] for i, n in liste]


def disa_aktar(veritabani: str | Path, cikti: str | Path, konum_onbellegi: str | Path = _konum.ONBELLEK,
               konum_tohumu: str | Path = _konum.TOHUM, gundem_klasoru: str | Path = GUNDEM_KLASORU) -> dict:
    """Havuzu siteye uygun JSON dosyalarına yazar, index içeriğini döndürür."""
    cikti = Path(cikti) / "veri"
    kayit = belediyeler()
    ad = {k: b["ad"] for k, b in kayit.items()}
    ilceler = {k: b for k, b in kayit.items() if b.get("ilce")}
    if len({slug(b["ilce"]) for b in ilceler.values()}) < len(ilceler):
        raise ValueError("Aynı adlı iki ilçe var: dosya yolları ve bağlantılar ilçe adından üretiliyor, il eklenmeli")
    fotolar = uye_fotolari()
    yerler: dict[str, tuple] = {}
    sinir: dict[str, list[tuple[str, str]]] = {}
    ilce_sinir: dict[str, list[str]] = {}
    atif: dict[str, list] = {}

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
        konumlar: dict[str, dict] = {}
        tkgm = _konum.tkgm_mahalleleri(Path(konum_tohumu))
        for (veri,) in db.execute("SELECT veri FROM karar"):
            k = json.loads(veri)
            r = hepsi[k["id"]] = _kayit(k, ad)
            bel = k["belediye"]
            if bel in ilceler and k["id"] not in eslesme and (ps := parseller(k)):
                # Metinde bilinen mahalle adı yok ama parsel var (çoğu kez tapu mahallesiyle anılır,
                # ör. Tuzla "Merkez Mahallesi"): mahalle, parselin konumundan bulunur
                if bel not in konumlar:
                    konumlar[bel] = _konum.yukle(bel, Path(konum_onbellegi), Path(konum_tohumu))
                if ms := _konum.parsel_mahalleleri(konumlar[bel], [p.anahtar for p in ps if p.ilce == bel]):
                    eslesme[k["id"]] = [(bel, m) for m in ms]
            if bel in ilceler:
                ilce_kararlari[bel][r["id"]] = r
                # İlçe belediyesinin hiçbir mahalleyle eşleşmeyen kararı bütün ilçeyi ilgilendirir
                r["ilce_geneli"] = k["id"] not in eslesme
            if es := eslesme.get(k["id"]):
                tum[r["id"]] = r
                r["mahalleler"] = [{"ilce": ilceler[bel]["ilce"], "ad": mah} for bel, mah in es]
                for bel, mah in es:
                    gruplar[(bel, mah)].append(r)
                    ilce_kararlari[bel][r["id"]] = r  # İBB kararları da ilgili ilçede görünür
            if at := atiflar(k, [bel for bel, _ in es or []]):
                atif[r["id"]] = at
            if ps := parseller(k, [bel for bel, _ in es or []]):
                yerler[r["id"]] = ("p", [(p.ilce, p.anahtar) for p in ps])
                nolar: dict[str, int] = {}
                for p in ps:
                    tm = tkgm.get(p.ilce)
                    if tm and p.ilce not in konumlar:
                        konumlar[p.ilce] = _konum.yukle(p.ilce, Path(konum_onbellegi), Path(konum_tohumu))
                    no = tm and _konum.tkgm_no(p, tm, (konumlar[p.ilce]["parsel"].get(p.anahtar) or {}).get("m"))
                    nolar[p.anahtar] = nolar.get(p.anahtar) or no or 0
                r["parsel"] = list(nolar)
                if any(nolar.values()):
                    r["tkgm"] = list(nolar.values())  # parsellerle aynı sırada; 0: numarası bilinmiyor
            else:
                ilce = k["belediye"] if k["belediye"] in ilceler else (es[0][0] if es else None)
                if ilce and (yer := _konum.yer_adlari(k)):
                    yerler[r["id"]] = ("y", ilce, yer)
            if uy := secilen_uyeler(k, (fotolar.get(k["belediye"]) or {}).get("uyeler")):
                r["uyeler"] = uy
            elif es and len(es) <= _konum.EN_COK_SINIR:
                sinir[r["id"]] = es
            # Bütçe kararı ilçe belediyesinin parasıdır, bir yer göstermez: tutar görseli kalır
            elif not es and r["kategori"] != "Bütçe" and (ai := anilan_ilceler(k)):
                ilce_sinir[r["id"]] = ai
            elif not es and bel in ilceler and yer_karari(k, r["kategori"]):
                if ms := ozetteki_mahalleler(k):
                    sinir[r["id"]] = [(bel, m) for m in ms]
                ilce_sinir[r["id"]] = [bel]
            elif not es and (uy := _ozet_uyeleri(k)):
                r["uyeler"] = uy
            if es and "uyeler" not in r and yer_karari(k, r["kategori"]):
                # Sınırı bilinmeyen ya da çok sayıda mahalle: mahallelerin ilçeleri çizilir
                ilce_sinir[r["id"]] = list(dict.fromkeys(b for b, _ in es))
        toplam = len(hepsi)
        db.close()
    else:
        toplam = 0
    _konum_yaz(cikti, hepsi, yerler, ilceler, Path(konum_onbellegi), Path(konum_tohumu), sinir, ilce_sinir)
    _ilgili_ekle(hepsi, yerler, atif)

    mdir = cikti / "mahalle"
    index_ilceler = []
    for kod, b in sorted(ilceler.items(), key=lambda x: kucuk(x[1]["ilce"])):
        gundem, gundem_mahalle = _gundem_yaz(cikti, kod, b, Path(gundem_klasoru), hepsi)
        adlar = set(mahalleler(kod)) | {m for (bk, m) in gruplar if bk == kod}
        liste = []
        for m in sorted(adlar, key=kucuk):
            ks = sorted(gruplar.get((kod, m), []), key=lambda r: r["tarih"] or r.get("donem", ""), reverse=True)
            yillar = [int(_yil(r)) for r in ks if _yil(r) != "tarihsiz"]
            liste.append({"ad": m, "slug": slug(m), "sayi": len(ks), "ibb": sum(1 for r in ks if r["belediye"] != kod),
                          "ilk": min(yillar) if yillar else None, "son": max(yillar) if yillar else None,
                          **({"gundem": gundem_mahalle[m]} if gundem_mahalle[m] else {})})
            if ks:
                _yaz(mdir / slug(b["ilce"]) / f"{slug(m)}.json.gz", [_hafif(r) for r in ks])
        iks = list(ilce_kararlari[kod].values())
        kapsam = _kapsam_yaz(cikti / "kapsam" / slug(b["ilce"]), iks, ilceler)
        index_ilceler.append({"kod": kod, "ad": b["ilce"], "slug": slug(b["ilce"]), "il": slug(b["il"]), "belediye_ad": b["ad"],
                              "durum": b.get("durum"), "kaynak": _kaynak_sayfa(b),
                              # Kararlarına ulaşılamayan belediye: {"denetim": tarih, "duzensiz": birkaç karar varsa true,
                              # "eski": yalnız eski kararlar eksikse true}
                              "yayimlamiyor": b.get("yayimlamiyor"),
                              "ilce_geneli": sum(1 for r in iks if r.get("ilce_geneli")),
                              "ibb": sum(1 for r in iks if r["belediye"] != kod),
                              **({"gundem": gundem} if gundem else {}), **kapsam, "mahalleler": liste})

    parcalar: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in hepsi.values():
        parcalar[karar_parcasi(r["id"])][r["id"]] = r
    for p, ks in parcalar.items():
        _yaz(cikti / "karar" / f"{p}.json.gz", ks)

    gerekli: dict[str, set] = defaultdict(set)
    for r in hepsi.values():
        gerekli[r["belediye"]].update(r.get("uyeler", ()))
    iller = []
    for il in sorted({b["il"] for b in kayit.values()}, key=kucuk):
        kararlar = [r for r in hepsi.values() if belediyenin_ili(r["belediye"]) == il]
        en_cok = sorted(((len(v), ilceler[k[0]]["ilce"], k[1]) for k, v in gruplar.items()
                         if ilceler[k[0]]["il"] == il), reverse=True)[:8]
        bb = kayit.get(buyuksehir_kodu(il) or "")
        iller.append({
            "slug": slug(il), "ad": il,
            "bb": {"kod": bb["kod"], "ad": bb["ad"], "kisa": bb.get("kisa") or bb["ad"], "kaynak": _kaynak_sayfa(bb)} if bb else None,
            **_kapsam_yaz(cikti / "kapsam" / slug(il), kararlar, ilceler),
            "mahalleli": sum(1 for r in kararlar if r["id"] in tum),
            "konular": dict(Counter(r["kategori"] for r in kararlar if r["id"] in tum).most_common()),
            "konular_tum": dict(Counter(r["kategori"] for r in kararlar).most_common()),
            "en_cok": [{"ilce": i, "ad": m, "slug": slug(m), "ilce_slug": slug(i), "sayi": n} for n, i, m in en_cok]})
    index = {
        "guncellendi": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "toplam_karar": toplam,
        "mahalleli_karar": len(tum),
        "iller": iller,
        "ilceler": index_ilceler,
        # Üye seçimi kararlarındaki fotoğraflar: resmî sayfadan bağlantı, kaynak kartta yazılır
        "uyeler": {kod: {"kaynak": f["kaynak"], "foto": {u: f["uyeler"][u] for u in sorted(gerekli[kod]) if u in f["uyeler"]}}
                   for kod, f in fotolar.items() if gerekli.get(kod)},
    }
    cikti.mkdir(parents=True, exist_ok=True)
    (cikti / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), "utf-8")
    return index
