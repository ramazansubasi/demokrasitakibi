"""Eksik karar denetimi: kaynağın listesini havuzla yıl yıl karşılaştırır.

    python -m demokrasitakibi denetle --hepsi
    python -m demokrasitakibi denetle istanbul-kartal --sure 10

Belge indirmeden yalnızca adaptörün listesini okur ve her kaydın havuzda olup
olmadığına bakar (toplu belgelerde: belgenin işlenip işlenmediğine). Ayrıca havuzdaki
karar numaralarından yıl başına "en büyük numara − bulunan karar" farkını verir;
bölünemeyen toplu belgeler (bir yılın tamamı tek kayıt) böyle görünür.

Aralık 2026'da bu karşılaştırma yapılınca gece işinin hata vermeden kaçırdığı
binlerce karar bulundu (Kartal'ın Word belgeleri, Ataşehir'de 404 veren bir sayfa,
CityPlus'ta erken biten liste, Adalar ve Ümraniye'de bölünemeyen yıllar).
"""
from __future__ import annotations

import collections
import time

from .adapters import ADAPTORLER
from .depo import Depo
from .kayit import belediyeler


def kaynak_karsilastir(kod: str, depo: Depo, sure: float | None = None, adaptor=None) -> dict:
    """Kaynakta olup havuzda olmayan kayıtların yıl yıl sayısı."""
    if adaptor is None:
        b = belediyeler()[kod]
        adaptor = ADAPTORLER[b["adaptor"]](kod, b.get("ayarlar"))
    bitis = time.monotonic() + sure if sure else None
    sonuc = {"listede": 0, "eksik": 0, "yillar": collections.Counter(), "ornek": [], "tamam": False}
    for k in adaptor.kararlari_listele():
        sonuc["listede"] += 1
        var = depo.var_mi(k.id) or (adaptor.toplu and depo.islendi_mi(k.belediye, k.kaynak_id))
        if not var:
            sonuc["eksik"] += 1
            sonuc["yillar"][(k.tarih or "????")[:4]] += 1
            if len(sonuc["ornek"]) < 3:
                sonuc["ornek"].append(k.kaynak_url or k.kaynak_id)
        if bitis is not None and time.monotonic() > bitis:
            break
    else:
        sonuc["tamam"] = True
    return sonuc


def numara_bosluklari(depo: Depo, kod: str, esik: int = 10) -> dict[str, tuple[int, int]]:
    """Yıl → (havuzdaki karar, en büyük karar no); fark `esik`ten büyükse.

    Bazı belediyeler numara atlar; bu yalnızca bakılacak yerleri gösterir."""
    yillar: dict[str, set[int]] = collections.defaultdict(set)
    for tarih, no in depo.db.execute(
            "SELECT tarih, karar_no FROM karar WHERE belediye = ? AND karar_no IS NOT NULL", (kod,)):
        if tarih and isinstance(no, int) and 0 < no < 1000:
            yillar[tarih[:4]].add(no)
    return {y: (len(s), max(s)) for y, s in sorted(yillar.items()) if max(s) - len(s) > esik}


def rapor(kodlar: list[str], depo: Depo, sure: float | None = None) -> str:
    satirlar = ["| Belediye | Listede | Havuzda yok | Yıllar | Numara boşlukları (bulunan/en büyük) |",
                "|---|---|---|---|---|"]
    for kod in kodlar:
        try:
            s = kaynak_karsilastir(kod, depo, sure)
            yillar = ", ".join(f"{y}: {n}" for y, n in sorted(s["yillar"].items()))
            liste = f"{s['listede']}{'' if s['tamam'] else ' (süre doldu)'}"
            eksik = str(s["eksik"])
        except Exception as e:  # bir kaynağın hatası raporun kalanını durdurmasın
            liste, eksik, yillar = "hata", "?", str(e)[:120]
        bosluk = ", ".join(f"{y}: {n}/{m}" for y, (n, m) in numara_bosluklari(depo, kod).items())
        satirlar.append(f"| {kod} | {liste} | {eksik} | {yillar} | {bosluk} |")
    return "\n".join(satirlar)
