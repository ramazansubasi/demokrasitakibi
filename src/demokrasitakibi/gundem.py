"""Meclis gündemi ↔ karar eşleştirme.

Birçok belediye toplantıdan önce gündemi, sonra kararları (çoğu zaman yalnız kısa bir özet)
yayımlar. Gündem maddesi teklifin sahibi müdürlüğü, evrak tarihini/sayısını ve kimi zaman
mahalle, ada/parsel gibi ayrıntıları içerir. Bu modül gündem maddelerini kararlarla
eşleştirir ve maddenin metnini karara ekler; böylece Halk Özeti ve mahalle eşleştirmesi
daha zengin metinle çalışır.

Kaynaktan bağımsızdır: adaptör gündem metnini `maddeleri_ayir` ile maddelere böler,
kararlarını `eslestir` ile maddelerle eşler, `ekle` ile karara yazar.

Eşleştirme konu sözcüklerine dayanır: kararın konusundaki ("Kadro Derece Değişikliği
Hakkında…") anlamlı sözcüklerin ve sayıların (ada/parsel, plaka, tutar) maddede geçme
oranı. Madde kararın tarihinden önce (ya da aynı gün) ve en çok `gun` gün önce
görüşülmüş olmalı: komisyona havale edilen teklif bir sonraki ayın toplantısında karara bağlanır.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .metin import bosluk, kucuk, tarih_cevir

# Hem gündemde hem kararda hep geçen, ayırt etmeyen sözcükler
DURAK = set("""
ve ile ilişkin ilgili hakkında hakkındaki dair olarak olan için bir bu da de ait
teklif teklifi teklifinin müdürlüğü müdürlüğünün müdürlüğümüzün başkanlığı başkanlığının
tarih tarihli tarihinde sayılı sayı nolu no rapor raporu raporunun komisyon komisyonu komisyonunun
komisyonundan komisyondan komisyonlarının ortak geldiği şekliyle kabul edildi oybirliği oyçokluğu
karar kararı verildi görüşülmesi görüşülerek meclis meclisi belediye belediyesi belediyemiz yapılan
yazısı yazı işleri müdürlük teklifinin üzerine havale havalesine
""".split())


@dataclass
class GundemMaddesi:
    tarih: str | None          # toplantı tarihi (YYYY-AA-GG)
    sira: int                  # gündemdeki sıra numarası
    metin: str
    kaynak_url: str = ""
    bolum: str = ""            # "TEKLİFLER", "KOMİSYON RAPORLARI" …
    ham: dict = field(default_factory=dict)


_MADDE = re.compile(r"(?m)^[ \t]*(?P<sira>\d{1,3})[ \t]*[.)\-–][ \t]+(?=\S)")
_BOLUM = re.compile(r"(?m)^[ \t]*(?P<ad>[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ ]{4,60})[ \t]*:?[ \t]*$")
_TOPLANTI_TARIHI = re.compile(r"Toplant[ıi]n[ıi]n\s+Tarihi\s*[:.]?\s*(\d{1,2}[./]\d{1,2}[./]\d{4})", re.I)


def gundem_tarihi(metin: str) -> str | None:
    """'Toplantının Tarihi : 07/12/2026 PAZARTESİ' → '2026-12-07'."""
    m = _TOPLANTI_TARIHI.search(metin)
    return tarih_cevir(m.group(1)) if m else None


def maddeleri_ayir(metin: str, tarih: str | None = None, kaynak_url: str = "") -> list[GundemMaddesi]:
    """Gündem metnini numaralı maddelere böler ("1. Kadro Derece …", "2) …").

    Numaralar her bölümde (TEKLİFLER, KOMİSYON RAPORLARI) yeniden başlayabilir; maddenin
    bölümü kendinden önceki son büyük harfli başlıktır. Tutanak özeti maddeleri alınmaz.
    """
    tarih = tarih or gundem_tarihi(metin)
    metin = metin.replace("\f", "\n")
    bolumler = [(m.start(), bosluk(m.group("ad"))) for m in _BOLUM.finditer(metin)]
    eslesmeler = list(_MADDE.finditer(metin))
    maddeler = []
    for i, m in enumerate(eslesmeler):
        son = eslesmeler[i + 1].start() if i + 1 < len(eslesmeler) else len(metin)
        # Sonraki bölüm başlığı maddenin içine girmesin
        son = min([b for b, _ in bolumler if m.end() < b < son] + [son])
        govde = bosluk(metin[m.end():son])
        bolum = next((ad for b, ad in reversed(bolumler) if b < m.start()), "")
        if len(govde) < 15 or "TUTANAK" in bolum.upper():
            continue
        maddeler.append(GundemMaddesi(tarih=tarih, sira=int(m.group("sira")), metin=govde,
                                      kaynak_url=kaynak_url, bolum=bolum))
    return maddeler


def _sozcukler(s: str) -> list[str]:
    t = kucuk(s)
    t = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", t)  # 1.250.000 → 1250000
    return [w for w in re.findall(r"[a-zçğıöşü]{3,}|\d+", t) if w not in DURAK]


def konu(s: str) -> str:
    """Kararın ya da maddenin konusu: 'X Hakkındaki/Hakkında …' kalıbında X."""
    m = re.search(r"(?i)^(.{8,300}?)\s+hakk[ıi]nda(?:ki)?\b", bosluk(s))
    return m.group(1) if m else bosluk(s)[:300]


def benzerlik(karar_konusu: str, madde: str) -> float:
    """Kararın konu sözcüklerinden maddede geçenlerin oranı (0–1).

    Konudaki her sayı (ada, parsel, plaka, tutar) maddede de olmalı; yoksa 0.
    Sözcükler ek almış olabilir ("Parseli"/"Parsele"), ilk 5 harf karşılaştırılır.
    """
    a = _sozcukler(karar_konusu)
    if len([w for w in a if not w.isdigit()]) < 2:
        return 0.0
    b = _sozcukler(madde)
    sayilar = {w for w in b if w.isdigit()}
    if any(w.isdigit() and w not in sayilar for w in a):
        return 0.0
    kokler = {w[:5] for w in b if not w.isdigit()}
    harfler = [w for w in a if not w.isdigit()]
    return sum(1 for w in harfler if w[:5] in kokler) / len(harfler)


def _gun(t: str | None) -> date | None:
    try:
        return date.fromisoformat(t) if t else None
    except ValueError:
        return None


def eslestir(kararlar: list, maddeler: list[GundemMaddesi], gun: int = 120,
             esik: float = 0.75) -> list[tuple[object, GundemMaddesi, float]]:
    """Her karar için en uygun gündem maddesi: [(karar, madde, skor)].

    Bir madde tek bir karara verilir (en yüksek skorlu); eşitlikte karara en yakın
    tarihli madde seçilir. Tarihi bilinmeyen madde ya da karar tarih sınırına takılmaz.
    """
    adaylar = []
    for k in kararlar:
        kt = _gun(getattr(k, "tarih", None))
        kk = konu(getattr(k, "konu", "") or getattr(k, "baslik", "") or getattr(k, "metin", ""))
        for m in maddeler:
            mt = _gun(m.tarih)
            if kt and mt and not (0 <= (kt - mt).days <= gun):
                continue
            s = benzerlik(kk, m.metin)
            if s >= esik:
                adaylar.append((s, -((kt - mt).days if kt and mt else gun), k, m))
    adaylar.sort(key=lambda x: (x[0], x[1]), reverse=True)
    sonuc, kullanilan_k, kullanilan_m = [], set(), set()
    for s, _, k, m in adaylar:
        if id(k) in kullanilan_k or id(m) in kullanilan_m:
            continue
        kullanilan_k.add(id(k))
        kullanilan_m.add(id(m))
        sonuc.append((k, m, s))
    return sonuc


def ekle(karar, madde: GundemMaddesi, skor: float | None = None) -> None:
    """Maddeyi karara ekler: metnin sonuna ve `ham["gundem"]`e."""
    tarih = madde.tarih or "?"
    baslik = f"Gündem maddesi ({tarih}, {madde.bolum + ' ' if madde.bolum else ''}{madde.sira}):"
    if madde.metin not in (karar.metin or ""):
        karar.metin = f"{karar.metin}\n\n{baslik} {madde.metin}".strip()
    karar.ham = {**(karar.ham or {}), "gundem": {
        "tarih": madde.tarih, "sira": madde.sira, "bolum": madde.bolum, "metin": madde.metin,
        "kaynak": madde.kaynak_url, **({"skor": round(skor, 2)} if skor is not None else {})}}


def dosya_guncelle(kod: str, klasor: str | Path = "tohum/gundem") -> tuple[int, int]:
    """Belediyenin gündemlerini kaynaktan okuyup tohum/gundem/<kod>.json'a yazar: (yeni, toplam) toplantı.

    Kaynaktan kaldırılmış toplantılar dosyada kalır; aynı tarihli toplantı yenisiyle değişir.
    Elle eklenen `karar` ve `sonuc` alanları, konusu aynı kalan maddede korunur.
    """
    from .adapters import balcova, beykoz, beyoglu, kizilcahamam
    from .tckn import tc_temizle

    okuyucu = {"istanbul-beykoz": beykoz.gundemler, "istanbul-beyoglu": beyoglu.gundemler,
                "ankara-kizilcahamam": kizilcahamam.gundemler, "izmir-balcova": balcova.gundemler}[kod]
    yol = Path(klasor) / f"{kod}.json"
    eski = {t["tarih"]: t for t in json.loads(yol.read_text("utf-8"))} if yol.exists() else {}
    okunan = {t["tarih"]: t for t in okuyucu()}
    if not okunan:
        raise RuntimeError(f"{kod}: kaynakta hiç gündem bulunamadı")
    for tarih, t in okunan.items():
        elle = {m["konu"]: {a: m[a] for a in ("karar", "sonuc") if a in m} for m in eski.get(tarih, {}).get("maddeler", ())}
        for m in t["maddeler"]:
            m.update(elle.get(m["konu"], {}))
    hepsi = sorted({**eski, **okunan}.values(), key=lambda t: t["tarih"], reverse=True)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(tc_temizle(hepsi), ensure_ascii=False, indent=1) + "\n", "utf-8")
    return len(okunan.keys() - eski.keys()), len(hepsi)
