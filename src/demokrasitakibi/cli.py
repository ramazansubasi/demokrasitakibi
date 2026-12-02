"""Komut satırı.

    demokrasitakibi belediyeler              # kayıt defterini listeler
    demokrasitakibi topla istanbul-tuzla     # bir belediyenin kararlarını toplar
    demokrasitakibi topla --hepsi            # adaptörü olan tüm belediyeler
    demokrasitakibi eslestir                 # havuzdaki kararların mahallelerini yeniden bulur
    demokrasitakibi ozet                     # havuzdaki karar sayıları
    demokrasitakibi site --cikti site        # statik site için JSON üretir
"""
from __future__ import annotations

import argparse
import logging
import sys

from .depo import Depo
from .kayit import belediyeler
from .topla import eslestir, topla


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="demokrasitakibi")
    p.add_argument("--veritabani", default="veri/kararlar.sqlite")
    alt = p.add_subparsers(dest="komut", required=True)
    alt.add_parser("belediyeler")
    t = alt.add_parser("topla")
    t.add_argument("belediye", nargs="*")
    t.add_argument("--hepsi", action="store_true")
    t.add_argument("--sinir", type=int, help="en fazla bu kadar yeni karar işle (deneme için)")
    t.add_argument("--tam", action="store_true",
                   help="bilinen kararlarda durmadan kaynağın tamamını tara (eksik tamamlama)")
    alt.add_parser("eslestir", help="mahalle listeleri değişmese de tüm kararları yeniden eşleştir")
    alt.add_parser("ozet")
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
    if a.komut == "topla":
        kodlar = [k for k, b in belediyeler().items() if b.get("adaptor")] if a.hepsi else a.belediye
        if not kodlar:
            p.error("belediye kodu verin ya da --hepsi kullanın")
        eslestir(depo)  # mahalle listeleri güncellendiyse eski kararlar da güncellenir
        hata = 0
        for kod in kodlar:
            try:
                print(kod, topla(kod, depo, sinir=a.sinir, tam=a.tam))
            except Exception as e:  # bir belediyedeki sorun diğerlerini durdurmasın
                logging.error("%s: %s", kod, e)
                hata += 1
        return 1 if hata == len(kodlar) else 0
    if a.komut == "eslestir":
        print(eslestir(depo, zorla=True), "karar yeniden eşleştirildi")
        return 0
    if a.komut == "ozet":
        for kod, n in sorted(depo.sayim().items()):
            print(f"{kod:28} {n}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
