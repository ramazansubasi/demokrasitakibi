"""Toplama hattı: adaptörden kararları al → PDF metnini çıkar → mahalleleri bul → havuza yaz.

Yalnızca havuzda olmayan kararlar işlenir; böylece her gece çalıştırıldığında
sadece yeni kararlar indirilir. Halk Özeti bu hatta 3. adımda eklenecek.
"""
from __future__ import annotations

import logging
from pathlib import Path

from . import http
from .adapters import ADAPTORLER
from .depo import Depo
from .kayit import belediyeler, mahalleler
from .mahalle import mahalle_bul
from .metin import bosluk, norm, pdf_metni

log = logging.getLogger(__name__)


def belge_indir(url: str, onbellek: Path) -> bytes:
    import hashlib

    yol = onbellek / (hashlib.sha1(url.encode()).hexdigest() + ".pdf")
    if yol.exists() and yol.stat().st_size > 1000:
        return yol.read_bytes()
    veri = http.get(url)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_bytes(veri)
    return veri


def topla(belediye_kodu: str, depo: Depo, onbellek: Path = Path("cache/belgeler"),
          sinir: int | None = None, adaptor=None) -> dict:
    bilgi = belediyeler()[belediye_kodu]
    if adaptor is None:
        ad = bilgi.get("adaptor")
        if not ad:
            raise SystemExit(f"{belediye_kodu} için henüz adaptör yok (durum: {bilgi['durum']})")
        adaptor = ADAPTORLER[ad](belediye_kodu, bilgi.get("ayarlar"))
    mah = mahalleler(belediye_kodu)
    sonuc = {"yeni": 0, "atlandi": 0, "hata": 0}
    for k in adaptor.kararlari_listele():
        if depo.var_mi(k.id):
            sonuc["atlandi"] += 1
            continue
        metinler = []
        for b in k.belgeler:
            try:
                metinler.append(pdf_metni(belge_indir(b.url, onbellek / belediye_kodu)))
            except Exception as e:
                log.warning("belge okunamadı %s: %s", b.url, e)
                sonuc["hata"] += 1
        # Bazı kaynaklar (ör. İBB) tam metni doğrudan verir; belge yoksa o metin korunur.
        k.metin = bosluk(norm("\n".join([k.metin, *metinler])))
        k.mahalleler = mahalle_bul(k.metin, mah)
        depo.kaydet(k)
        sonuc["yeni"] += 1
        if sinir and sonuc["yeni"] >= sinir:
            break
    return sonuc
