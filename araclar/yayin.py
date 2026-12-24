"""Site yayınında neyin yeniden üretileceğine karar verir (.github/workflows/site.yml).

Yayın iki parçadan oluşur: kararlardan üretilen veri (`site/veri/`, bütün kararlar işlendiği için uzun
sürer) ve sayfanın kendisi (`site/index.html`, simgeler). Veri, kendisini üreten girdilerin iziyle
birlikte Actions paketi olarak saklanır; girdiler değişmediyse yeniden üretilmez:

    yayin   yalnız sayfa değişti: son veri yeni sayfayla yayınlanır
    site    yalnız gösterim kodu değişti: hazır havuzdan site dosyaları yeniden yazılır
    tam     gerisi: havuz alınır, tohumlar aktarılır, kararlar eşleştirilir, site yazılır

İzler dosyaların git'teki içerik özetleridir. Kişisel bilgi temizliği (tckn.py, telefon.py), tohum
dosyaları ya da eşleştirme kuralları değişince iz de değişir ve tam üretim yapılır; eski veri hiçbir
zaman yeni kurallı bir sürümle yeniden yayınlanmaz. Yalnız EN SON üretilen veriye bakılır: bir değişiklik
geri alındığında daha eski bir veri paketine dönülmez.

    python araclar/yayin.py karar [--havuz ANAHTAR]   # HEAD için: yayin | site | tam
    python araclar/yayin.py surum --havuz ANAHTAR ... # üretilen verinin künyesini yazar
    python araclar/yayin.py sec [--uretti]            # yayınlanacak veri ve sayfanın commit'i
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

IS_AKISI = ".github/workflows/site.yml"
SURUM, VERI, HAVUZ = "site-surum", "site-veri", "site-havuz"  # paket adları
GIRDILER = ("src", "tohum", "pyproject.toml", IS_AKISI)
_P = "src/demokrasitakibi/"
# Veriye girmeyen, yayın anında çalışan kod
SAYFA = (_P + "adres.py",)
# Havuzu değiştirmeyen, yalnız site dosyalarını etkileyen girdiler (tests/test_yayin.py denetler).
# Listede olmayan her dosya havuzu etkiliyor sayılır.
GOSTERIM = (*SAYFA, *(_P + ad for ad in ("site.py", "konum.py", "parsel.py", "ilgili.py", "ilce.py", "denetle.py",
                                       "data/meclis_uyeleri.json")), "tohum/konum/", "tohum/gundem/")


def _git(*arg: str) -> str:
    return subprocess.run(["git", *arg], check=True, capture_output=True, text=True).stdout


def izler(commit: str = "HEAD") -> dict[str, str]:
    """Commit'teki girdilerin izleri: `veri` (site dosyalarını üreten her şey), `havuz` (gösterim kodu hariç)."""
    satirlar = [s for s in _git("ls-tree", "-r", "-z", commit, "--", *GIRDILER).split("\0") if s]

    def iz(haric: tuple[str, ...]) -> str:
        kalan = [s for s in satirlar if not s.split("\t", 1)[1].startswith(haric)]
        return hashlib.sha256("\n".join(kalan).encode()).hexdigest()

    return {"veri": iz(SAYFA), "havuz": iz(GOSTERIM)}


def kip(simdi: dict[str, str], surum: dict | None, havuz: str | None = None, havuz_paketi: bool = True) -> str:
    """Son verinin künyesine göre yapılacak iş. `havuz`: en yeni havuzun anahtarı (verilirse o da aynı olmalı)."""
    if not surum or (havuz is not None and havuz != surum["havuz_anahtari"]):
        return "tam"
    if simdi["veri"] == surum["veri"]:
        return "yayin"
    return "site" if simdi["havuz"] == surum["havuz"] and havuz_paketi else "tam"


def sayfa_commiti(surum: dict, commitler: list[str], uretti: bool, iz=izler) -> str | None:
    """Verinin birlikte yayınlanacağı commit (yeniden eskiye sıralı listeden); yoksa None.

    Bu koşu veriyi üretmediyse yalnız en son commit kabul edilir: araya yeni veri ya da temizlik
    kuralı girdiyse eski veri yayınlanmaz, o değişikliğin kendi koşusu beklenir. Üreten koşu, veriyle
    uyumlu en yeni sayfayı seçer; üretim sürerken yayınlanan tasarım geri alınmaz."""
    for c in commitler if uretti else commitler[:1]:
        if iz(c)["veri"] == surum["veri"]:
            return c
    return None


def guvenilir(p: dict) -> bool:
    """Paket bu deponun main dalından mı? (Çatal depoların PR koşuları da paket yükleyebilir.)"""
    k = p.get("workflow_run") or {}
    return (not p.get("expired") and k.get("head_branch") == "main"
            and k.get("repository_id") is not None and k["repository_id"] == k.get("head_repository_id"))


def _api(yol: str) -> dict:
    return json.loads(subprocess.run(["gh", "api", yol], check=True, capture_output=True, text=True).stdout)


def _paketler(ad: str) -> list[dict]:
    """Güvenilir paketler, yeniden eskiye."""
    liste = _api(f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts?name={ad}&per_page=100")["artifacts"]
    return sorted(filter(guvenilir, liste), key=lambda p: p["created_at"], reverse=True)


def _is_akisindan(kosu) -> bool:
    return _api(f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{kosu}")["path"].split("@")[0] == IS_AKISI


def _kosunun(ad: str, kosu) -> bool:
    return any(str(p["workflow_run"]["id"]) == str(kosu) for p in _paketler(ad))


def son_surum() -> dict | None:
    """En son üretilen verinin künyesi; paketleri silinmişse None."""
    if not (paketler := _paketler(SURUM)):
        return None
    kosu = paketler[0]["workflow_run"]["id"]
    if not _is_akisindan(kosu) or not _kosunun(VERI, kosu):
        return None
    klasor = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / f"surum-{paketler[0]['id']}"
    if not (klasor / "surum.json").exists():
        subprocess.run(["gh", "run", "download", str(kosu), "-n", SURUM, "-D", str(klasor),
                        "-R", os.environ["GITHUB_REPOSITORY"]], check=True)
    surum = json.loads((klasor / "surum.json").read_text("utf-8"))
    return surum if str(surum["kosu"]) == str(kosu) else None


def _cikti(**degerler) -> None:
    for k, v in degerler.items():
        print(f"{k}={v}")
    if yol := os.environ.get("GITHUB_OUTPUT"):
        with open(yol, "a", encoding="utf-8") as f:
            f.writelines(f"{k}={v}\n" for k, v in degerler.items())


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="yayin")
    alt = p.add_subparsers(dest="komut", required=True)
    k = alt.add_parser("karar")
    k.add_argument("--havuz", help="en yeni havuzun önbellek anahtarı")
    s = alt.add_parser("surum")
    s.add_argument("--havuz", required=True)
    s.add_argument("--havuz-kosusu", required=True, help="site-havuz paketini yükleyen koşu")
    s.add_argument("--cikti", required=True)
    c = alt.add_parser("sec")
    c.add_argument("--uretti", action="store_true", help="veriyi bu koşu üretti")
    a = p.parse_args(argv)
    if a.komut == "surum":
        iz = izler()
        Path(a.cikti).write_text(json.dumps({**iz, "havuz_anahtari": a.havuz, "havuz_kosusu": a.havuz_kosusu,
                                             "kosu": os.environ["GITHUB_RUN_ID"]}), "utf-8")
        return
    surum = son_surum()
    if a.komut == "karar":
        paketli = bool(surum) and _kosunun(HAVUZ, surum["havuz_kosusu"])
        _cikti(kip=kip(izler(), surum, a.havuz, paketli), havuz_kosusu=surum["havuz_kosusu"] if surum else "")
        return
    commit = surum and sayfa_commiti(surum, _git("rev-list", "--first-parent", "-n", "50", "HEAD").split(), a.uretti)
    if not commit:
        print("::notice::Son veri bu sürümle uyumlu değil; yeni verinin kendi koşusu yayınlayacak.")
    _cikti(commit=commit or "", kosu=surum["kosu"] if commit else "")


if __name__ == "__main__":
    main()
