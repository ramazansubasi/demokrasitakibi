"""Toplama hattı: adaptörden kararları al → PDF metnini çıkar → mahalleleri bul → havuza yaz.

Yalnızca havuzda olmayan kararlar işlenir; böylece her gece çalıştırıldığında
sadece yeni kararlar indirilir. `ozetleyici` verilirse (bkz. ozet/motor.py) her
yeni karara kaydedilmeden önce Halk Özeti yazılır.
"""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime
from importlib import resources
from pathlib import Path

from . import http
from .adapters import ADAPTORLER
from .adapters.ortak import konu_cikar
from .depo import Depo
from .kayit import belediyeler, ilceler, mahalleler, tarih_duzeltmeleri
from .mahalle import ilce_mahalle_bul, mahalle_bul
from .models import Karar
from .metin import bosluk, karar_no_bul, konu_bul, norm, pdf_metni, tarih_bul
from .tckn import karari_temizle

log = logging.getLogger(__name__)


def _belge_yolu(url: str, onbellek: Path) -> Path:
    return onbellek / (hashlib.sha1(url.encode()).hexdigest() + ".pdf")


def belgeleri_sil(k: Karar, onbellek: Path) -> None:
    """Kararın belgelerini önbellekten siler (T.C. kimlik numarası içeren belge saklanmaz)."""
    for b in k.belgeler:
        _belge_yolu(b.url, onbellek / k.belediye).unlink(missing_ok=True)


def belge_indir(url: str, onbellek: Path, getir=None) -> bytes:
    yol = _belge_yolu(url, onbellek)
    if yol.exists() and yol.stat().st_size > 1000:
        return yol.read_bytes()
    veri = (getir or http.get)(url)
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_bytes(veri)
    return veri


# Yeniden eskiye sıralı kaynaklarda, havuzda zaten olan bu kadar ardışık karar
# görülünce toplama durur: geri kalanı önceki çalıştırmalarda alınmıştır.
ARDISIK_BILINEN = 200


VARSAYILAN_ONBELLEK = Path("cache/belgeler")


def belge_metni(url: str, belediye: str, onbellek: Path | None = None) -> str:
    """Bir belgeyi (önbellekten ya da ağdan) alıp metnini döndürür; adaptörlerin `bol` adımı için."""
    return pdf_metni(belge_indir(url, (onbellek or VARSAYILAN_ONBELLEK) / belediye))


def topla(belediye_kodu: str, depo: Depo, onbellek: Path = VARSAYILAN_ONBELLEK,
          sinir: int | None = None, adaptor=None, tam: bool = False, ozetleyici=None,
          sure: float | None = None) -> dict:
    """Bir belediyenin yeni kararlarını havuza ekler.

    tam=True: erken durmadan kaynağın tamamını tarar. Kaynak bir kez sonuna
    kadar taranmadıysa (ilk toplama yarıda kesildiyse ya da --sinir verildiyse)
    erken durma zaten uygulanmaz; böylece kesilen toplama ertesi çalıştırmada
    en eski kayda kadar devam eder.

    sure: saniye cinsinden süre sınırı. Dolunca toplama kaynağın sonuna ulaşmış
    sayılmadan durur; ertesi çalıştırma kaldığı yerden sürer. Gece işinde tek bir
    yavaş kaynağın bütün süreyi yiyip ötekilere sıra bırakmamasını önler.
    """
    bitis = time.monotonic() + sure if sure else None
    bilgi = belediyeler()[belediye_kodu]
    if adaptor is None:
        ad = bilgi.get("adaptor")
        if not ad:
            raise SystemExit(f"{belediye_kodu} için henüz adaptör yok (durum: {bilgi['durum']})")
        adaptor = ADAPTORLER[ad](belediye_kodu, bilgi.get("ayarlar"))
    mah, ilce_listesi = _mahalle_kaynagi(belediye_kodu)
    sonuc = {"yeni": 0, "atlandi": 0, "hata": 0}
    ardisik = 0
    sonuna_kadar = f"sonuna_kadar_tarandi:{belediye_kodu}"
    erken_dur = adaptor.yeniden_eskiye and not tam and depo.ayar(sonuna_kadar) is not None
    devam = f"devam:{belediye_kodu}"
    if not erken_dur and not tam:
        adaptor.devam = depo.ayar(devam) or None
    for k in adaptor.kararlari_listele():
        if bitis is not None and time.monotonic() > bitis:
            log.info("%s: süre doldu, kalan kararlar sonraki çalıştırmada", belediye_kodu)
            sonuc["sure_doldu"] = True
            nokta = adaptor.devam_noktasi(k)
            if nokta:
                depo.ayarla(devam, nokta)
            break
        # Toplu belgeler (bir PDF'te birçok karar) bölündükten sonra kendi kimliğiyle
        # bulunmaz; bu yüzden işlenmiş kaynak kayıtları ayrıca tutulur.
        if depo.var_mi(k.id) or (adaptor.toplu and depo.islendi_mi(k.belediye, k.kaynak_id)):
            sonuc["atlandi"] += 1
            ardisik += 1
            if erken_dur and ardisik >= ARDISIK_BILINEN:
                log.info("%s: %d ardışık bilinen karar, toplama durdu", belediye_kodu, ardisik)
                break
            continue
        ardisik = 0
        try:
            adaptor.hazirla(k)  # ör. belge adresini kararın kendi sayfasından okur
        except Exception as e:
            log.warning("%s hazırlanamadı: %s", k.kaynak_url or k.kaynak_id, e)
            sonuc["hata"] += 1
            continue
        metinler, okunamayan = [], 0
        for b in k.belgeler:
            try:
                if adaptor.belge_getir is None:
                    veri = belge_indir(b.url, onbellek / belediye_kodu)
                else:
                    veri = belge_indir(b.url, onbellek / belediye_kodu, adaptor.belge_getir)
                metinler.append((adaptor.belge_metni or pdf_metni)(veri))
            except Exception as e:
                log.warning("belge okunamadı %s: %s", b.url, e)
                sonuc["hata"] += 1
                okunamayan += 1
        if k.belgeler and okunamayan == len(k.belgeler) and not k.metin:
            continue  # hiçbir belge alınamadı: kaydetme, sonraki çalıştırmada yeniden denensin
        # Bazı kaynaklar (ör. İBB) tam metni doğrudan verir; belge yoksa o metin korunur.
        ham_metin = norm("\n".join(x for x in [k.metin, *metinler] if x))
        try:
            parcalar = adaptor.bol(k, ham_metin)
        except Exception as e:
            # Tek bir bozuk karar (ör. Ataşehir'de listede olup açılmayan, 404 veren sayfa) kaynağın
            # geri kalanını durdurmasın; kaydedilmez, sonraki çalıştırmada yeniden denenir.
            log.warning("%s okunamadı: %s", k.kaynak_url or k.kaynak_id, e)
            sonuc["hata"] += 1
            continue
        for p in parcalar:
            if p is not k and depo.var_mi(p.id):
                continue  # güncellenen toplu sayfada önceden alınmış karar
            p.metin = bosluk(p.metin)
            if karari_temizle(p):  # özet yazılmadan önce: numara modele de gitmesin
                belgeleri_sil(p, onbellek)
                belgeleri_sil(k, onbellek)
            # Listede konu/tarih vermeyen kaynaklar için belgenin kendisinden
            p.konu = p.konu or konu_bul(p.metin) or konu_cikar(p.metin)
            if p.karar_no is None:
                p.karar_no = karar_no_bul(p.metin)
            # Son çare: kaynağın yayın tarihi (karar tarihinden birkaç gün sonra olabilir)
            if not p.ham.get("tarih_bilinmiyor"):  # Beypazarı 2018–2020: metindeki tarihler başka belgelerin
                p.tarih = p.tarih or tarih_bul(p.metin) or p.ham.get("yayin_tarihi")
            p.tarih = tarih_duzeltmeleri().get(p.id, p.tarih)  # kaynağın kendi yazım hatası
            mahalleleri_ata(p, mah, ilce_listesi)
            if ozetleyici is not None:
                try:
                    s = ozetleyici.uygula(p)
                    sonuc[f"ozet_{s.durum}"] = sonuc.get(f"ozet_{s.durum}", 0) + 1
                except Exception as e:  # özet hatası kararın havuza girmesini engellemesin
                    log.warning("%s: Halk Özeti yazılamadı: %s", p.id, e)
            depo.kaydet(p)
            sonuc["yeni"] += 1
        # Hâlâ yeni karar eklenen toplu sayfalar (ör. bu yılın sayfası) her seferinde yeniden okunur
        if adaptor.toplu and not k.ham.get("degisebilir"):
            depo.islendi(k.belediye, k.kaynak_id)
        if sinir and sonuc["yeni"] >= sinir:
            break
    else:
        # Kaynağın sonuna ulaşıldı: bundan sonra yalnızca yeni kararlar için taranır
        depo.ayarla(sonuna_kadar, datetime.now().isoformat(timespec="seconds"))
        if depo.ayar(devam):
            depo.ayarla(devam, "")
    return sonuc


def siralama(kodlar: list[str], depo: Depo) -> list[str]:
    """Toplu çalıştırmada sıra: önce sonuna kadar taranmış kaynaklar (yalnızca yeni
    kararlar, hızlı), sonra henüz tamamlanmamışlar havuzdaki karar sayısı az olandan
    çoğa. Böylece kesilen bir gece işinde hiç alınmamış kaynak hep sona kalmaz."""
    sayim = depo.sayim()
    tamam = [k for k in kodlar if depo.ayar(f"sonuna_kadar_tarandi:{k}") is not None]
    eksik = sorted((k for k in kodlar if k not in tamam), key=lambda k: sayim.get(k, 0))
    return tamam + eksik


# Eşleştirme kuralları değişince artırılır; mahalle listesi değişince de yeniden eşleştirilir
ESLESTIRME_SURUMU = "8"  # 8: mahalle başlıkta (konu) da aranır; 3: eksik konu ve karar no; 4: "<mahalle> 7747 ada 6 parsel" künyeleri;
# 5: kaynağa özgü tarih düzeltmesi (Büyükçekmece PDF kutusu) ve data/tarih_duzeltme.json
# 6: data/mahalle_takma.json (mahallelerin kararlarda geçen başka yazımları)
# 7: "Karar Tarih:" / "Karar Tarihi =" yazımları; Adalar'da tarihi boş kararlar metinden


def _mahalle_kaynagi(belediye_kodu: str):
    bilgi = belediyeler()[belediye_kodu]
    # Büyükşehir kararları ilçeleri de anar: mahalleler ilçe ilçe aranır
    ilce_listesi = ilceler(bilgi["il"]) if bilgi.get("tur") == "büyükşehir" else None
    return mahalleler(belediye_kodu), ilce_listesi


def mahalleleri_ata(k: Karar, mah: list[str], ilce_listesi=None) -> None:
    # Mahalle kimi kararda yalnız başlıkta yazar ("AYVAŞIK MAHALLESİ ... PLANI"; metin: "Komisyona havale edildi")
    metin = f"{k.konu}\n{k.metin}" if k.konu and k.konu not in (k.metin or "") else k.metin
    if ilce_listesi:
        k.ilce_mahalleler = ilce_mahalle_bul(metin, ilce_listesi)
        k.mahalleler = sorted({m for ms in k.ilce_mahalleler.values() for m in ms})
    else:
        k.ilce_mahalleler = {}
        k.mahalleler = mahalle_bul(metin, mah)


def _surum() -> str:
    veri = b"".join(resources.files(__package__).joinpath("data", ad).read_bytes()
                    for ad in ("mahalleler.json", "mahalle_takma.json", "tarih_duzeltme.json"))
    return ESLESTIRME_SURUMU + ":" + hashlib.sha1(veri).hexdigest()[:12]


TC_SURUMU = "6"  # tckn.py ve telefon.py'deki kurallar genişleyince artırılır: havuz bir kez yeniden taranır


def tc_temizligi(depo: Depo, onbellek: Path = VARSAYILAN_ONBELLEK) -> int:
    """Önceden toplanmış kararlardan T.C. kimlik ve cep telefonu numaralarını (kural sürümü değiştiyse) siler."""
    if depo.ayar("tc_temizligi") == TC_SURUMU:
        return 0
    degisen = depo.tc_temizle()
    for k in degisen:
        belgeleri_sil(k, onbellek)
    depo.ayarla("tc_temizligi", TC_SURUMU)
    log.info("%d karardan T.C. kimlik ya da cep telefonu numarası silindi", len(degisen))
    return len(degisen)


def eslestir(depo: Depo, zorla: bool = False) -> int:
    """Havuzdaki kararların mahallelerini yeniden bulur; boş konu ve karar numarasını metinden doldurur,
    tarihleri kaynağa özgü kurallarla ve data/tarih_duzeltme.json'la düzeltir.

    Mahalle listeleri ya da eşleştirme kuralları değiştiyse (veya `zorla`)
    çalışır; önceden toplanmış kararlar yeniden indirilmeden güncellenir.
    Dönen değer: yeniden eşleştirilen karar sayısı.
    """
    tc_temizligi(depo)
    surum = _surum()
    if not zorla and depo.ayar("eslestirme_surumu") == surum:
        return 0
    kaynaklar: dict[str, tuple] = {}
    duzeltici: dict[str, object] = {}
    sayi = 0

    def kararlar():
        nonlocal sayi
        for k in depo.kararlar():
            if k.belediye not in kaynaklar:
                kaynaklar[k.belediye] = _mahalle_kaynagi(k.belediye) if k.belediye in belediyeler() else ([], None)
            mahalleleri_ata(k, *kaynaklar[k.belediye])
            # Metinden çıkarma kuralları iyileşince boş kalan alanlar yeniden indirmeden dolar
            k.konu = k.konu or konu_bul(k.metin or "") or konu_cikar(k.metin or "")
            if k.karar_no is None:
                k.karar_no = karar_no_bul(k.metin or "")
            # Tarih kuralı iyileşen kaynaklar (adaptörün tarih_duzelt kancası) ve elle düzeltmeler
            if k.belediye not in duzeltici:
                ad = belediyeler().get(k.belediye, {}).get("adaptor")
                duzeltici[k.belediye] = getattr(ADAPTORLER.get(ad), "tarih_duzelt", None)
            if duzeltici[k.belediye] is not None:
                duzeltici[k.belediye](k)
            k.tarih = tarih_duzeltmeleri().get(k.id, k.tarih)
            sayi += 1
            yield k

    depo.mahalleleri_yaz(kararlar())
    depo.ayarla("eslestirme_surumu", surum)
    log.info("%d kararın mahalleleri yeniden eşleştirildi", sayi)
    return sayi
