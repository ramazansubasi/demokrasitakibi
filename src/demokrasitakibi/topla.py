"""Toplama hattı: adaptörden kararları al → PDF metnini çıkar → mahalleleri bul → havuza yaz.

Yalnızca havuzda olmayan kararlar işlenir; böylece her gece çalıştırıldığında
sadece yeni kararlar indirilir. `ozetleyici` verilirse (bkz. ozet/motor.py) her
yeni karara kaydedilmeden önce Halk Özeti yazılır.
"""
from __future__ import annotations

import logging
from pathlib import Path

from . import http
from .adapters import ADAPTORLER
from .depo import Depo
from .kayit import belediyeler, mahalleler
from .mahalle import mahalle_bul
from .metin import bosluk, karar_no_bul, konu_bul, norm, pdf_metni, tarih_bul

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


# Yeniden eskiye sıralı kaynaklarda, havuzda zaten olan bu kadar ardışık karar
# görülünce toplama durur: geri kalanı önceki çalıştırmalarda alınmıştır.
ARDISIK_BILINEN = 200


def topla(belediye_kodu: str, depo: Depo, onbellek: Path = Path("cache/belgeler"),
          sinir: int | None = None, adaptor=None, tam: bool = False, ozetleyici=None) -> dict:
    """Bir belediyenin yeni kararlarını havuza ekler.

    tam=True: erken durmadan kaynağın tamamını tarar (yarıda kalmış ya da
    --sinir ile yapılmış bir ilk toplamadan sonra eksikleri tamamlamak için).
    """
    bilgi = belediyeler()[belediye_kodu]
    if adaptor is None:
        ad = bilgi.get("adaptor")
        if not ad:
            raise SystemExit(f"{belediye_kodu} için henüz adaptör yok (durum: {bilgi['durum']})")
        adaptor = ADAPTORLER[ad](belediye_kodu, bilgi.get("ayarlar"))
    mah = mahalleler(belediye_kodu)
    sonuc = {"yeni": 0, "atlandi": 0, "hata": 0}
    ardisik = 0
    for k in adaptor.kararlari_listele():
        if depo.var_mi(k.id):
            sonuc["atlandi"] += 1
            ardisik += 1
            if adaptor.yeniden_eskiye and not tam and ardisik >= ARDISIK_BILINEN:
                log.info("%s: %d ardışık bilinen karar, toplama durdu", belediye_kodu, ardisik)
                break
            continue
        ardisik = 0
        metinler = []
        for b in k.belgeler:
            try:
                metinler.append(pdf_metni(belge_indir(b.url, onbellek / belediye_kodu)))
            except Exception as e:
                log.warning("belge okunamadı %s: %s", b.url, e)
                sonuc["hata"] += 1
        # Bazı kaynaklar (ör. İBB) tam metni doğrudan verir; belge yoksa o metin korunur.
        k.metin = bosluk(norm("\n".join([k.metin, *metinler])))
        # Listede konu/tarih vermeyen kaynaklar için belgenin kendisinden
        k.konu = k.konu or konu_bul(k.metin)
        if k.karar_no is None:
            k.karar_no = karar_no_bul(k.metin)
        # Son çare: kaynağın yayın tarihi (karar tarihinden birkaç gün sonra olabilir)
        k.tarih = k.tarih or tarih_bul(k.metin) or k.ham.get("yayin_tarihi")
        k.mahalleler = mahalle_bul(k.metin, mah)
        if ozetleyici is not None:
            try:
                s = ozetleyici.uygula(k)
                sonuc[f"ozet_{s.durum}"] = sonuc.get(f"ozet_{s.durum}", 0) + 1
            except Exception as e:  # özet hatası kararın havuza girmesini engellemesin
                log.warning("%s: Halk Özeti yazılamadı: %s", k.id, e)
        depo.kaydet(k)
        sonuc["yeni"] += 1
        if sinir and sonuc["yeni"] >= sinir:
            break
    return sonuc
