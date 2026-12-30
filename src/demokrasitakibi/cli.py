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
    demokrasitakibi api-ozet --tahmin        # Claude API ile kalan özetlerin maliyet tahmini
    demokrasitakibi api-ozet --sirayla 1     # başlanmamış en küçük ilçeyi Claude API ile özetle
    demokrasitakibi konum --sure 15          # kararlardaki park ve mahallelerin sınırları (OpenStreetMap)
    demokrasitakibi site --cikti site        # statik site için JSON üretir
    demokrasitakibi denetle --hepsi          # kaynak listesini havuzla karşılaştırır (eksik kararlar)
    demokrasitakibi denetle --turkiye        # aynısı, Türkiye IP'si gereken kaynaklar için
"""
from __future__ import annotations

import argparse
import json
import logging
import os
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
    es = alt.add_parser("eslestir", help="mahalle listeleri değişmese de tüm kararları yeniden eşleştir")
    es.add_argument("--gerekirse", action="store_true",
                    help="yalnızca eşleştirme kuralları ya da mahalle/tarih düzeltme dosyaları değiştiyse")
    alt.add_parser("tohum-temizle", help="tohum/ dosyalarından T.C. kimlik ve cep telefonu numaralarını sil (yerinde yazar)")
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
    ap = alt.add_parser("api-ozet", help="kalan kararlara Claude API (Message Batches) ile Halk Özeti yaz")
    ap.add_argument("ilce", nargs="*", help="ilçe belediye kodları (istanbul-ibb: ilçesiz İBB kararları)")
    ap.add_argument("--sirayla", type=int, metavar="N",
                    help="özet dosyası olmayan ilçelerden en az bekleyeni olan N tanesi (0: hepsi)")
    ap.add_argument("--sinir", type=int, help="ilçe başına en fazla bu kadar karar (deneme için)")
    ap.add_argument("--model", default=None, help="varsayılan claude-opus-5-6; ortam: DT_API_MODEL")
    ap.add_argument("--efor", default="low", choices=["low", "medium", "high"], help="düşünme eforu")
    ap.add_argument("--kapsam", default="hepsi", choices=["hepsi", "mahalle", "genel"],
                    help="mahalle: yalnız mahalleye bağlı kararlar; genel: yalnız ilçe geneli ve ilçesiz İBB")
    ap.add_argument("--tahmin", action="store_true", help="API'ye gitmeden maliyet tahmini yazdır")
    ap.add_argument("--butce", type=float, metavar="DOLAR",
                    help="tahmini ücret bunu aşarsa hiçbir istek göndermeden dur")
    ap.add_argument("--sure", type=float, metavar="DAKIKA", help="toplu isteklerin bitmesini en fazla bu kadar bekle")
    ap.add_argument("--devam", action="append", metavar="MSGBATCH",
                    help="önceki çalıştırmanın toplu isteğinin sonuçlarını topla (yeni istek göndermeden)")
    kn = alt.add_parser("konum", help="kararlardaki yer adı ve mahalle sınırlarını sorgula (OpenStreetMap)")
    kn.add_argument("--sure", type=float, metavar="DAKIKA", help="en fazla bu kadar sorgula")
    kn.add_argument("--ilce", action="append", metavar="KOD", help="yalnız bu ilçe(ler); ör. istanbul-tuzla")
    kn.add_argument("--ilce-sinirlari", action="store_true",
                    help="yalnız ilçe sınırlarını yenile (tohum/konum/ilceler.json)")
    kn.add_argument("--dizin", default="veri/konum", help="sonuçların yazılacağı klasör")
    dn = alt.add_parser("denetle", help="kaynak listesini havuzla yıl yıl karşılaştır (belge indirmez)")
    dn.add_argument("belediye", nargs="*")
    dn.add_argument("--hepsi", action="store_true", help="adaptörü olan tüm belediyeler (Türkiye IP'si gerekenler hariç)")
    dn.add_argument("--turkiye", action="store_true",
                    help="yalnızca Türkiye IP'sinden açılan kaynaklar (Türkiye runner'ında)")
    dn.add_argument("--sure", type=float, metavar="DAKIKA", help="bir kaynağın listesine en fazla bu kadar dakika")
    g = alt.add_parser("gundem", help="kararlarını yayımlamayan belediyenin meclis gündemlerini tohum/gundem/'e yazar")
    g.add_argument("belediye", nargs="*", default=["istanbul-beykoz", "istanbul-beyoglu", "ankara-kizilcahamam", "izmir-balcova"])
    s = alt.add_parser("site")
    s.add_argument("--cikti", default="site")
    s.add_argument("--adres", default=os.environ.get("DT_SITE_ADRESI", ""),
                   help="yayın adresi (ör. https://ornek.com/): paylaşım önizlemesi, robots.txt, sitemap.xml")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if a.komut == "belediyeler":
        for b in belediyeler().values():
            print(f"{b['kod']:28} {b['adaptor'] or '-':10} {b['durum']}")
        return 0
    if a.komut == "gundem":
        from .gundem import dosya_guncelle
        for kod in a.belediye:
            yeni, toplam = dosya_guncelle(kod)
            print(f"{kod}: {yeni} yeni, toplam {toplam} toplantı gündemi")
        return 0
    if a.komut == "site":
        from .site import disa_aktar
        i = disa_aktar(a.veritabani, a.cikti)
        print(f"{i['toplam_karar']} karar, {i['mahalleli_karar']} mahalle eşleşmeli karar → {a.cikti}/veri")
        if a.adres:
            from .adres import adres_yaz
            print(f"yayın adresi: {adres_yaz(a.cikti, a.adres)}")
        return 0
    if a.komut == "denetle":
        from .denetle import rapor
        kodlar = list(a.belediye) or [
            k for k, b in belediyeler().items()
            if b.get("adaptor") and ((a.hepsi and b.get("erisim") != "türkiye")
                                     or (a.turkiye and b.get("erisim") == "türkiye"))]
        if not kodlar:
            p.error("belediye kodu verin ya da --hepsi / --turkiye kullanın")
        metin = rapor(kodlar, Depo(a.veritabani), a.sure * 60 if a.sure else None)
        print(metin)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            baslik = "Eksik karar denetimi" + (" (Türkiye kaynakları)" if a.turkiye else "")
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write(f"## {baslik}\n\n" + metin + "\n")
        return 0
    if a.komut == "konum":
        return main_konum(a)
    if a.komut == "tohum-temizle":
        from .tohum import tohumlari_temizle
        for yol in tohumlari_temizle():
            print("temizlendi:", yol)
        return 0
    depo = Depo(a.veritabani)
    if a.komut == "ozetle":
        return ozetle(depo, a)
    if a.komut == "api-ozet":
        return api_ozet(depo, a)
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
        if sil := depo.mukerrerleri_temizle():
            print(len(sil), "mükerrer kayıt silindi")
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
        if sil := depo.mukerrerleri_temizle():
            print(len(sil), "mükerrer kayıt silindi")
        print(eslestir(depo, zorla=not a.gerekirse), "karar yeniden eşleştirildi")
        return 0
    if a.komut == "ozet":
        for kod, n in sorted(depo.sayim().items()):
            print(f"{kod:28} {n}")
        for durum, n in sorted(depo.ozet_sayim().items()):
            print(f"halk özeti: {durum:18} {n}")
        return 0
    return 0


def main_konum(a) -> int:
    import sqlite3
    from collections import defaultdict
    from pathlib import Path

    from .konum import ihtiyaclar, ilce_sinirlari_topla, topla as konum_topla
    if a.ilce_sinirlari:
        eksik = ilce_sinirlari_topla()
        print("ilçe sınırları yenilendi" + (f"; eksik: {', '.join(eksik)}" if eksik else ""))
        return 0
    db = sqlite3.connect(a.veritabani)
    eslesme: dict[str, list] = defaultdict(list)
    for kid, bel, mah in db.execute("SELECT karar_id, belediye, mahalle FROM karar_mahalle ORDER BY rowid"):
        eslesme[kid].append((bel, mah))
    kararlar = (json.loads(v) for (v,) in db.execute("SELECT veri FROM karar"))
    ihtiyac = ihtiyaclar(kararlar, eslesme)
    db.close()
    if a.ilce:
        ihtiyac = {k: v for k, v in ihtiyac.items() if k in a.ilce}
    for kod, n in konum_topla(ihtiyac, sure=a.sure * 60 if a.sure else None, ilceler=a.ilce,
                              onbellek=Path(a.dizin)).items():
        print(f"{kod:28} {n} yeni konum")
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


def api_ozet(depo: Depo, a) -> int:
    import os

    from .ozet import api

    atla = api.tohumdaki_kimlikler() | api._ozetlenmis(depo)
    if a.ilce:
        kodlar = list(a.ilce)
    else:
        # "genel" kapsamında mahalleleri yazılmış (dosyası olan) ilçeler de sıraya girer
        sira = api.ilce_sirasi(depo, set(atla), baslanmamis=a.kapsam != "genel", kapsam=a.kapsam)
        for kod, n in sira:
            logging.info("sıra: %-28s %6d karar", kod, n)
        kodlar = [k for k, _ in sira]
        if a.sirayla:
            kodlar = kodlar[:a.sirayla]
    if a.tahmin:
        satirlar = api.tahmin(depo, [(k, 0) for k in kodlar], set(atla), a.kapsam)
        modeller = list(api.FIYAT)
        print("| İlçe | Karar | Girdi token | " + " | ".join(f"{m} ($)" for m in modeller) + " |")
        print("|---|---:|---:|" + "---:|" * len(modeller))
        for r in satirlar:
            print(f"| {r['ilce']} | {r['karar']} | {r['girdi_token']:,} | "
                  + " | ".join(f"{r[m]:,.2f}" for m in modeller) + " |")
        return 0
    isler = []
    for kod in kodlar:
        is_ = api.ilce_isi(depo, kod, atla, a.sinir, a.kapsam)
        atla |= set(is_.kimlikler)
        logging.info("%s: %d karar, %d grup", kod, len(is_.kimlikler), len(is_.gruplar))
        if is_.kimlikler:
            isler.append(is_)
    kimlikler = [k for is_ in isler for k in is_.kimlikler]
    if not kimlikler and not a.devam:
        print("özetlenecek karar yok")
        return 0
    if not os.environ.get("ANTHROPIC_API_KEY"):
        logging.error("ANTHROPIC_API_KEY tanımlı değil (GitHub'da depo sırrı olarak ekleyin)")
        return 1
    import anthropic

    model = a.model or os.environ.get("DT_API_MODEL") or api.VARSAYILAN_MODEL
    bitis = time.monotonic() + a.sure * 60 if a.sure else None
    if a.butce and not a.devam:
        beklenen = api.is_tahmini(depo, kimlikler, model)
        logging.info("%d karar, tahmini ücret $%.2f (sınır $%.2f)", len(kimlikler), beklenen, a.butce)
        if beklenen > a.butce:
            logging.error("tahmin bütçeyi aşıyor, istek gönderilmedi")
            return 1
    t = api.TopluOzetleyici(anthropic.Anthropic(), model, a.efor, bitis=bitis)
    try:
        if len(kimlikler) >= 100 and not a.devam:  # küçük işlerde ısıtma ücreti kazancından büyük
            t.isit(depo.getir(kimlikler[0]))
        sonuclar = t.calistir(depo, kimlikler, devam=a.devam)
    finally:
        print("toplu istekler:", " ".join(t.toplu_kimlikler))
    if a.devam:  # önceki çalıştırmanın kararları: etkiledikleri ilk ilçeye (yoksa kendi belediyesine) yazılır
        eksik = [k for k in sonuclar if k not in set(kimlikler)]
        if eksik:
            ek: dict[str, list[str]] = {}
            for kid in eksik:
                k = sonuclar[kid][0]
                kod = k.belediye if k.belediye not in api.buyuksehirler() else (sorted(k.ilce_mahalleler) or [k.belediye])[0]
                ek.setdefault(kod, []).append(kid)
            isler += [api.IlceIsi(kod, [("ek", ids)]) for kod, ids in ek.items()]
    yazilan = api.dosyalari_yaz(isler, sonuclar, model)
    sayac: dict[str, int] = {}
    for _, s in sonuclar.values():
        sayac[s.durum] = sayac.get(s.durum, 0) + 1
    sayac["yanitsiz"] = len(set(kimlikler) - set(sonuclar))
    u = t.kullanim
    print(f"halk özeti ({model}): {sayac}")
    print(f"token: girdi {u.girdi:,}, önbellek yazma {u.onbellek_yazma:,}, önbellek okuma {u.onbellek_okuma:,}, "
          f"çıktı {u.cikti:,} → yaklaşık ${u.dolar(model) + t.isitma.dolar(model, toplu=False):,.2f} (toplu istek fiyatı)")
    for y in yazilan:
        print("yazıldı:", y)
    return 0


if __name__ == "__main__":
    sys.exit(main())
