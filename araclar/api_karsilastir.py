"""Aynı kararları iki modele Claude API ile özetletir; sonuçlar yalnız JSON'a yazılır, siteye gitmez.

    python araclar/api_karsilastir.py --tahmin
    python araclar/api_karsilastir.py --cikti sonuc.json --sinir-dolar 7
"""
import argparse
import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demokrasitakibi.depo import Depo
from demokrasitakibi.models import Belge, Karar
from demokrasitakibi.ozet import api
from demokrasitakibi.tckn import karari_temizle
from demokrasitakibi.tohum import _oku
from demokrasitakibi.topla import eslestir

MODELLER = ["claude-opus-5-6", "claude-sonnet-5-6"]


def depo_kur(kimlikler: set[str], yol: Path) -> Depo:
    """Yalnız seçilen kararları tohumdan okuyup mahalleleriyle eşleştirir (bütün havuz gerekmez)."""
    depo = Depo(yol)
    for kod in sorted({i.split(":")[0] for i in kimlikler}):
        for r in _oku(Path("tohum") / f"{kod}.json.gz"):
            k = Karar(belediye=kod, kaynak_id=str(r["kaynak_id"]), baslik=r.get("baslik") or "", tarih=r.get("tarih"),
                      karar_no=r.get("karar_no"), konu=r.get("konu") or "", kaynak_url=r.get("kaynak_url") or "",
                      belgeler=[Belge(**b) for b in r.get("belgeler") or []], metin=r.get("metin") or "",
                      ham=r.get("ham") or {})
            if k.id in kimlikler and not r.get("kaldir"):
                karari_temizle(k)
                depo.kaydet(k)
    eslestir(depo, zorla=True)
    return depo


def tahmin(depo: Depo, kimlikler: list[str], model: str) -> float:
    """Kötümser tahmin: karar başına 600 çıktı tokenı, %30 yeniden yazma, ısıtma dahil."""
    sis = len(api.sistem_istemi()) / api.KARAKTER_TOKEN
    girdi = sum(len(api.kullanici_istemi(depo.getir(i))) for i in kimlikler) / api.KARAKTER_TOKEN
    n = len(kimlikler)
    u = api.Kullanim(girdi=int(girdi), onbellek_okuma=int(sis * n), cikti=600 * n)
    return u.dolar(model) * 1.3 + api.Kullanim(onbellek_yazma=int(sis), cikti=600).dolar(model, toplu=False)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--liste", default="araclar/deneme/kararlar-200.json")
    p.add_argument("--cikti", default="sonuc.json")
    p.add_argument("--efor", default="low")
    p.add_argument("--sinir-dolar", type=float, default=7)
    p.add_argument("--tahmin", action="store_true")
    a = p.parse_args()
    grup = json.loads(Path(a.liste).read_text("utf-8"))
    vt = Path(tempfile.mkdtemp()) / "deneme.sqlite"
    depo = depo_kur(set(grup), vt)
    kimlikler = [i for i in grup if depo.getir(i)]
    top = {m: tahmin(depo, kimlikler, m) for m in MODELLER}
    print(len(kimlikler), "karar; tahmin ($):", {m: round(v, 2) for m, v in top.items()}, round(sum(top.values()), 2))
    if a.tahmin:
        return
    if sum(top.values()) > a.sinir_dolar:
        raise SystemExit("tahmin sınırı aşıyor, çalıştırılmadı")
    import anthropic

    def calis(model: str) -> tuple[str, dict]:
        t = api.TopluOzetleyici(anthropic.Anthropic(), model, a.efor, bekleme=30, bitis=time.monotonic() + 300 * 60)
        d = Depo(vt)
        t.isit(d.getir(kimlikler[0]))
        try:
            s = t.calistir(d, kimlikler)
        finally:
            print(model, "toplu istekler:", " ".join(t.toplu_kimlikler), flush=True)
        dolar = t.kullanim.dolar(model) + t.isitma.dolar(model, toplu=False)
        print(model, vars(t.kullanim), f"${dolar:.2f}", flush=True)
        return model, {"dolar": dolar, "kullanim": vars(t.kullanim), "isitma": vars(t.isitma),
                       "toplu_istekler": t.toplu_kimlikler,
                       "kararlar": {i: {**api.kayit(k, r), "durum": r.durum, "uyarilar": r.uyarilar}
                                    for i, (k, r) in s.items()}}

    with ThreadPoolExecutor(2) as h:
        sonuc = dict(h.map(calis, MODELLER))
    Path(a.cikti).write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
