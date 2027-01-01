"""Ankara ve İstanbul'un OSM'de bulunamayan mahalle sınırlarını tohum/konum/<ilçe>.json dosyalarına ekler.

GeoJSON kaynağı: github.com/ttezer/turkiye-harita-verisi. Eklenen kayıt kökenini "s" alanında taşır:
    "abb"  Ankara: Ankara Büyükşehir Belediyesi, Şeffaf Ankara (teo_maks_mahalle katmanı), CC BY 4.0
           https://seffaf.ankara.bel.tr/resources/images/hakkimizda/lisans.pdf
    "thv"  İstanbul: deponun kendisi; orada kaynağı yalnız "Manuel Kaynak" diye geçer, lisansı belirtilmemiştir

    python araclar/eksik_sinirlar.py <mahalle-geometrileri-by-district-v2 klasörü>

Yalnız geometrisi olmayan mahalleler yazılır; eldeki sınırlar değişmez.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from demokrasitakibi import konum  # noqa: E402
from demokrasitakibi.kayit import ilceler, mahalleler  # noqa: E402

ILLER = {"Ankara": ("06", "abb"), "İstanbul": ("34", "thv")}
# Listemizdeki ad → kaynaktaki ad. Her birinin yeri, çevresindeki mahallelerin bıraktığı boşlukla örtüşür.
ES_AD = {
    ("ankara-haymana", "Kavak"): "Kavakköy",
    ("ankara-kizilcahamam", "Çeltikçi Akçaören"): "Akçaören",
    ("ankara-kizilcahamam", "Çeltikçi Kınık"): "Kınık",
    ("ankara-kizilcahamam", "Göl"): "Gölköy",
    ("ankara-kizilcahamam", "İnceğez"): "İnceğiz",
    ("ankara-kizilcahamam", "İyceler"): "İğciler",
    ("ankara-nallihan", "Alan"): "Alanköy",
    ("ankara-polatli", "Basri"): "Basrı",
    ("ankara-polatli", "Kabak"): "Kabakköy",
    ("ankara-sereflikochisar", "Akın"): "Akin",
}


def anahtar(s: str) -> str:
    return re.sub(r"[^a-zçğıöşü0-9]", "", konum._sade(s))


def main(klasor: str) -> None:
    for il, (plaka, kaynak_kodu) in ILLER.items():
        kaynak: dict[str, dict[str, list]] = {}
        for f in sorted(Path(klasor).glob(f"TR-D-{plaka}-*.geojson")):
            for x in json.loads(f.read_text("utf-8"))["features"]:
                p = x["properties"]
                kaynak.setdefault(anahtar(p["district_name"]), {}).setdefault(anahtar(p["name"]), []).append(x["geometry"])
        for kod, (adlar, _) in sorted(ilceler(il).items()):
            veri = konum.yukle(kod, onbellek=Path("/yok"))
            sinir = kaynak[anahtar(adlar[0])]
            eklenen, kalan = [], []
            for m in mahalleler(kod):
                if "g" in veri["mahalle"].get(m, {}):
                    continue
                geo = sinir.get(anahtar(ES_AD.get((kod, m), m)), [])
                # Aynı adlı iki kayıttan hangisi olduğu bilinemez: eklenmez
                g = [h for h in konum.halkalar(geo[0], tol=0.00008) if len(h) >= 4] if len(geo) == 1 else []
                if g:
                    veri["mahalle"][m] = {"g": g, "s": kaynak_kodu}
                    eklenen.append(m)
                else:
                    kalan.append(m)
            if eklenen:
                konum.yaz(kod, {**konum._oku(konum.TOHUM / f"{kod}.json"), "mahalle": veri["mahalle"]}, konum.TOHUM)
            if eklenen or kalan:
                print(kod, "eklendi:", ", ".join(eklenen) or "-", "| bulunamayan:", ", ".join(kalan) or "-")


if __name__ == "__main__":
    main(sys.argv[1])
