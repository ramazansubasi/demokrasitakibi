"""Ankara'nın OSM'de bulunamayan mahalle sınırlarını tohum/konum/ankara-*.json dosyalarına ekler.

Kaynak: Ankara Büyükşehir Belediyesi, Şeffaf Ankara (teo_maks_mahalle katmanı), CC BY 4.0
https://seffaf.ankara.bel.tr/resources/images/hakkimizda/lisans.pdf
GeoJSON kopyası: github.com/ttezer/turkiye-harita-verisi (23.04.2026 tarihli çekim)

    python araclar/ankara_sinirlari.py <mahalle-geometrileri-by-district-v2 klasörü>

Yalnız geometrisi olmayan mahalleler yazılır; eldeki OSM sınırları değişmez. Eklenen kayıt "s": "abb" taşır.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from demokrasitakibi import konum  # noqa: E402
from demokrasitakibi.kayit import ilceler, mahalleler  # noqa: E402

# Kaynakta alanının dörtte üçü komşu ilçede kalıyor (ikisi yer değiştirmiş görünüyor): eklenmez
SUPHELI = {("ankara-gudul", "Özçaltı"), ("ankara-kizilcahamam", "Bademli")}


def anahtar(s: str) -> str:
    return re.sub(r"[^a-zçğıöşü0-9]", "", konum._sade(s))


def main(klasor: str) -> None:
    kaynak: dict[str, dict[str, list]] = {}
    for f in sorted(Path(klasor).glob("TR-D-06-*.geojson")):
        for x in json.loads(f.read_text("utf-8"))["features"]:
            p = x["properties"]
            kaynak.setdefault(anahtar(p["district_name"]), {}).setdefault(anahtar(p["name"]), []).append(x["geometry"])
    toplam = 0
    for kod, (adlar, _) in sorted(ilceler("Ankara").items()):
        veri = konum.yukle(kod, onbellek=Path("/yok"))
        sinir = kaynak[anahtar(adlar[0])]
        eklenen, kalan = 0, []
        for m in mahalleler(kod):
            if "g" in veri["mahalle"].get(m, {}):
                continue
            geo = [] if (kod, m) in SUPHELI else sinir.get(anahtar(m), [])
            # Aynı adlı iki kayıttan hangisi olduğu bilinemez: eklenmez
            g = [h for h in konum.halkalar(geo[0], tol=0.00008) if len(h) >= 4] if len(geo) == 1 else []
            if g:
                veri["mahalle"][m] = {"g": g, "s": "abb"}
                eklenen += 1
            else:
                kalan.append(m)
        if eklenen:
            konum.yaz(kod, veri, konum.TOHUM)
        toplam += eklenen
        if eklenen or kalan:
            print(kod, eklenen, "eklendi; bulunamayan:", ", ".join(kalan) or "-")
    print("toplam", toplam)


if __name__ == "__main__":
    main(sys.argv[1])
