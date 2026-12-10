"""Komut satırı.

    demokrasitakibi belediyeler              # kayıt defterini listeler
    demokrasitakibi topla istanbul-tuzla     # bir belediyenin kararlarını toplar
    demokrasitakibi topla --hepsi            # adaptörü olan tüm belediyeler (Türkiye IP'si gerekenler hariç)
    demokrasitakibi topla --turkiye          # yalnızca Türkiye IP'sinden açılan kaynaklar
    demokrasitakibi ice-aktar                # tohum/ klasöründeki hazır kararları ve özetleri havuza ekler
    demokrasitakibi ozet-ice-aktar           # yalnızca tohum/halk-ozeti/ altındaki hazır Halk Özetleri
    demokrasitakibi eslestir                 # havuzdaki kararların mahallelerini yeniden bulur
    demokrasitakibi ozet                     # havuzdaki karar sayıları
    demokrasitakibi topla istanbul-tuzla --halk-ozeti   # toplarken Halk Özeti de yaz
    demokrasitakibi ozetle                   # özeti olmayan kararlara Halk Özeti yaz
    demokrasitakibi ozetle --karar ID --kuru # tek kararı dene, kaydetme
    demokrasitakibi site --cikti site        # statik site için JSON üretir
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from .depo import Depo
from .kayit import belediyeler
from .topla import eslestir, siralama, topla


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="demokrasitakibi")
    p.add_argument("--veritabani", default="veri/kararlar.sqlite")
    alt = p.add_subparsers(dest="komut", required=True)
    alt.add_parser("belediyeler")
    t = alt.add_parser("topla")
    t.add_argument("belediye", nargs="*")
    t.add_argument("--hepsi", action="store_true",
                   help="adaptörü olan tüm belediyeler (yalnızca Türkiye'den açılanlar hariç)")
    t.add_argument("--turkiye", action="store_true",
                   help="yalnızca Türkiye IP'sinden açılan kaynaklar (self-hosted runner için)")
    t.add_argument("--sinir", type=int, help="en fazla bu kadar yeni karar işle (deneme için)")
    t.add_argument("--tam", action="store_true",
                   help="bilinen kararlarda durmadan kaynağın tamamını tara (eksik tamamlama)")
    t.add_argument("--kaynak-suresi", type=float, metavar="DAKIKA",
                   help="bir kaynağa en fazla bu kadar dakika ayır; kalan sonraki çalıştırmada")
    t.add_argument("--halk-ozeti", action="store_true", help="yeni kararlara Halk Özeti de yaz (model gerekir)")
    _model_secenekleri(t)
    ia = alt.add_parser("ice-aktar", help="tohum/ klasöründeki hazır karar dosyalarını havuza ekler")
    ia.add_argument("dosya", nargs="*", help="yalnızca bu dosyalar (boş: tohum/ altındakilerin hepsi)")
    oi = alt.add_parser("ozet-ice-aktar", help="tohum/halk-ozeti/ altındaki hazır Halk Özetlerini havuza yazar")
    oi.add_argument("dosya", nargs="*", help="yalnızca bu dosyalar (boş: tohum/halk-ozeti/ altındakilerin hepsi)")
    alt.add_parser("eslestir", help="mahalle listeleri değişmese de tüm kararları yeniden eşleştir")
    alt.add_parser("ozet")
    o = alt.add_parser("ozetle", help="havuzdaki kararlara Halk Özeti yaz")
    o.add_argument("belediye", nargs="*", help="yalnızca bu belediyeler (boş: hepsi)")
    o.add_argument("--karar", action="append", help="yalnızca bu karar kimliği (tekrarlanabilir)")
    o.add_argument("--sinir", type=int, help="en fazla bu kadar karar işle")
    o.add_argument("--yeniden", action="store_true", help="özeti olanları da yeniden yaz")
    o.add_argument("--kuru", action="store_true", help="sonucu yazdır, havuza kaydetme")
    o.add_argument("--yil", type=int, action="append", help="yalnızca bu yılın kararları (tekrarlanabilir)")
    o.add_argument("--sure", type=float, metavar="DAKIKA",
                   help="bu kadar dakika dolunca yeni karara başlamadan dur (gece işleri için)")
    _model_secenekleri(o)
    s = alt.add_parser("site")
    s.add_argument("--cikti", default="site")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if a.komut == "belediyeler":
        for b in belediyeler().values():
            print(f"{b['kod']:28} {b['adaptor'] or '-':10} {b['durum']}")
        return 0
    if a.komut == "site":
        from .site import disa_aktar
        i = disa_aktar(a.veritabani, a.cikti)
        print(f"{i['toplam_karar']} karar, {i['mahalleli_karar']} mahalle eşleşmeli karar → {a.cikti}/veri")
        return 0
    depo = Depo(a.veritabani)
    if a.komut == "ozetle":
        return ozetle(depo, a)
    if a.komut == "topla":
        kodlar = list(a.belediye)
        for k, b in belediyeler().items():
            if not b.get("adaptor") or k in kodlar:
                continue
            turkiye = b.get("erisim") == "türkiye"
            if (a.hepsi and not turkiye) or (a.turkiye and turkiye):
                kodlar.append(k)
        if not kodlar:
            p.error("belediye kodu verin ya da --hepsi / --turkiye kullanın")
        if a.hepsi or a.turkiye:
            kodlar = siralama(kodlar, depo)
        motor = _motor(a) if a.halk_ozeti else None
        eslestir(depo)  # mahalle listeleri güncellendiyse eski kararlar da güncellenir
        hata = 0
        for kod in kodlar:
            try:
                print(kod, topla(kod, depo, sinir=a.sinir, tam=a.tam, ozetleyici=motor,
                                 sure=a.kaynak_suresi * 60 if a.kaynak_suresi else None))
            except Exception as e:  # bir belediyedeki sorun diğerlerini durdurmasın
                logging.error("%s: %s", kod, e)
                hata += 1
        return 1 if hata == len(kodlar) else 0
    if a.komut == "ice-aktar":
        from .tohum import hepsini_ice_aktar
        for kod, sonuc in hepsini_ice_aktar(depo, a.dosya).items():
            print(kod, sonuc)
        if not a.dosya:  # kararlar eklendikten sonra hazır özetleri de yaz
            return main_ozet_ice_aktar(depo, a)
        return 0
    if a.komut == "ozet-ice-aktar":
        return main_ozet_ice_aktar(depo, a)
    if a.komut == "eslestir":
        print(eslestir(depo, zorla=True), "karar yeniden eşleştirildi")
        return 0
    if a.komut == "ozet":
        for kod, n in sorted(depo.sayim().items()):
            print(f"{kod:28} {n}")
        for durum, n in sorted(depo.ozet_sayim().items()):
            print(f"halk özeti: {durum:18} {n}")
        return 0
    return 0


def main_ozet_ice_aktar(depo: Depo, a) -> int:
    from .ozet.hazir import hazir_ozetleri_uygula

    for dosya, sonuc in hazir_ozetleri_uygula(depo, a.dosya or None).items():
        print("halk özeti", dosya, sonuc)
    return 0


def _model_secenekleri(p: argparse.ArgumentParser) -> None:
    p.add_argument("--saglayici", help="ollama (varsayılan), openai ya da anthropic; ortam: DT_OZET_SAGLAYICI")
    p.add_argument("--model", help="ör. gemma3:12b, qwen3:8b; ortam: DT_OZET_MODEL")
    p.add_argument("--yedek", help="birincil ulaşılamazsa denenecek sağlayıcı; ortam: DT_OZET_YEDEK")


def _motor(a):
    from .ozet import HalkOzetiMotoru, ortamdan

    return HalkOzetiMotoru(ortamdan(a.saglayici, a.model, a.yedek))


def ozetle(depo: Depo, a) -> int:
    from .ozet import ISTEM_SURUMU

    motor = _motor(a)
    kimlikler = a.karar or depo.ozet_bekleyenler(a.belediye or None, ISTEM_SURUMU, a.yeniden, a.sinir,
                                                        getattr(a, "yil", None))
    sayac: dict[str, int] = {}
    sure = getattr(a, "sure", None)
    bitis = time.monotonic() + sure * 60 if sure is not None else None
    for i, kid in enumerate(kimlikler, 1):
        if bitis is not None and time.monotonic() >= bitis:
            logging.info("süre doldu: %d karar kaldı", len(kimlikler) - i + 1)
            break
        k = depo.getir(kid)
        if k is None:
            logging.error("karar bulunamadı: %s", kid)
            continue
        s = motor.uygula(k)
        sayac[s.durum] = sayac.get(s.durum, 0) + 1
        if a.kuru:
            print(json.dumps({"id": kid, "durum": s.durum, "ozet": s.ozet, "mahalleler": k.mahalleler,
                              "belirsiz": s.belirsiz, "uyarilar": s.uyarilar}, ensure_ascii=False, indent=2))
        else:
            depo.kaydet(k)
            logging.info("[%d/%d] %s %s", i, len(kimlikler), kid, s.durum)
        if s.durum == "hata" and sayac["hata"] >= 3 and not sayac.get("tamam") and not sayac.get("uyarili"):
            logging.error("model sunucusuna ulaşılamıyor, durduruldu: %s", "; ".join(s.uyarilar))
            return 1
    print("halk özeti:", sayac or "bekleyen karar yok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
