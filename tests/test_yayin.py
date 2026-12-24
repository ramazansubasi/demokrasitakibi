"""Site yayınında hızlı yolun seçimi (araclar/yayin.py): kişisel bilgi temizliği atlanmamalı, eski veri dönmemeli."""
import ast
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("yayin", KOK / "araclar" / "yayin.py")
yayin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(yayin)

P = "src/demokrasitakibi/"
DOSYALAR = ["site/index.html", "README.md", "tests/test_x.py", P + "tckn.py", P + "telefon.py", P + "topla.py", P + "site.py",
            P + "adres.py", P + "konum.py", P + "data/mahalleler.json", "tohum/ankara-abb.json.gz", "tohum/konum/a.json",
            "tohum/halk-ozeti/a.json", "tohum/gundem/a.json", ".github/workflows/site.yml", "pyproject.toml"]


@pytest.fixture
def depo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(k, raising=False)

    def yaz(*yollar, icerik="1"):
        for y in yollar:
            Path(y).parent.mkdir(parents=True, exist_ok=True)
            Path(y).write_text(icerik)
        env = {**os.environ, **{f"GIT_{r}_{a}": "t@example.com" for r in ("AUTHOR", "COMMITTER") for a in ("NAME", "EMAIL")}}
        subprocess.run(["git", "add", "-A"], check=True)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-qm", "x"], check=True, env=env)
        return subprocess.run(["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    subprocess.run(["git", "init", "-q"], check=True)
    yaz(*DOSYALAR)
    return yaz


def _surum(**ek):
    return {**yayin.izler(), "havuz_anahtari": "havuz-1", "havuz_kosusu": "1", "kosu": "1", **ek}


@pytest.mark.parametrize("yol,beklenen", [
    ("site/index.html", "yayin"), ("README.md", "yayin"), ("tests/test_x.py", "yayin"), (P + "adres.py", "yayin"),
    (P + "site.py", "site"), (P + "konum.py", "site"), ("tohum/konum/a.json", "site"), ("tohum/gundem/a.json", "site"),
    # kişisel bilgi kuralları, tohumlar, özetler, eşleştirme ve bilinmeyen her yeni dosya: tam üretim
    (P + "tckn.py", "tam"), (P + "telefon.py", "tam"), (P + "topla.py", "tam"), (P + "data/mahalleler.json", "tam"),
    ("tohum/ankara-abb.json.gz", "tam"), ("tohum/halk-ozeti/a.json", "tam"), ("tohum/yeni.json.gz", "tam"),
    (P + "yeni.py", "tam"), (".github/workflows/site.yml", "tam"), ("pyproject.toml", "tam")])
def test_degisen_dosyaya_gore_yol(depo, yol, beklenen):
    surum = _surum()
    depo(yol, icerik="2")
    assert yayin.kip(yayin.izler(), surum) == beklenen


def test_silinen_tohum_tam_uretim_ister(depo):
    surum = _surum()
    Path("tohum/ankara-abb.json.gz").unlink()
    depo("README.md", icerik="2")
    assert yayin.kip(yayin.izler(), surum) == "tam"


def test_veri_yoksa_ya_da_havuz_yenilendiyse_tam(depo):
    surum, iz = _surum(), yayin.izler()
    assert yayin.kip(iz, None) == "tam"
    assert yayin.kip(iz, surum, "havuz-1") == "yayin"
    assert yayin.kip(iz, surum, "havuz-2") == "tam"
    depo(P + "site.py", icerik="2")
    assert yayin.kip(yayin.izler(), surum, "havuz-1", havuz_paketi=False) == "tam"


def test_temizlik_kurali_girdiyse_eski_veri_yayinlanmaz(depo):
    """Tasarım koşusu sıradayken temizlik kuralı main'e girerse eski veri yeniden yayınlanmaz."""
    surum = _surum()
    tasarim = depo("site/index.html", icerik="2")
    assert yayin.sayfa_commiti(surum, [tasarim], uretti=False) == tasarim
    temizlik = depo(P + "tckn.py", icerik="2")
    assert yayin.sayfa_commiti(surum, [temizlik, tasarim], uretti=False) is None


def test_uzun_uretim_araya_giren_tasarimi_geri_almaz(depo):
    surum = _surum()
    tasarim = depo("site/index.html", icerik="2")
    veri = depo("tohum/ankara-abb.json.gz", icerik="2")
    assert yayin.sayfa_commiti(surum, [veri, tasarim], uretti=True) == tasarim


def test_yalniz_kendi_deponun_main_paketleri():
    k = {"head_branch": "main", "repository_id": 1, "head_repository_id": 1}
    assert yayin.guvenilir({"expired": False, "workflow_run": k})
    assert not yayin.guvenilir({"expired": True, "workflow_run": k})
    assert not yayin.guvenilir({"expired": False, "workflow_run": {**k, "head_repository_id": 2}})  # çatal deponun PR'ı
    assert not yayin.guvenilir({"expired": False, "workflow_run": {**k, "head_branch": "deneme"}})
    assert not yayin.guvenilir({"expired": False})


def _ithal(yol: Path) -> set[Path]:
    """Dosyanın paket içinden ithal ettiği modüller (fonksiyon içindekiler dahil)."""
    kok, out = KOK / P, set()
    for n in ast.walk(ast.parse(yol.read_text("utf-8"))):
        if isinstance(n, ast.ImportFrom) and n.level:
            ust = yol.parents[n.level - 1].joinpath(*(n.module or "").split("."))
            adaylar = [ust, *(ust / a.name for a in n.names)]
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            assert "demokrasitakibi" not in ast.unparse(n), f"{yol}: göreli ithal kullanın"
            continue
        else:
            continue
        for a in adaylar:
            out |= {d for d in (a.with_suffix(".py"), a / "__init__.py") if d.exists() and kok in d.parents}
    return out


def test_gosterim_dosyalari_havuzu_etkilemez():
    """GOSTERIM'deki bir modül havuzu yazan kodca kullanılmaya başlarsa listeden çıkarılmalı."""
    kok = KOK / P
    bekleyen = {kok / a for a in ("tohum.py", "topla.py", "depo.py", "ozet/hazir.py")} | set((kok / "adapters").glob("*.py"))
    gorulen: set[Path] = set()
    while bekleyen:
        y = bekleyen.pop()
        gorulen.add(y)
        bekleyen |= _ithal(y) - gorulen
    havuz = {y.relative_to(KOK).as_posix() for y in gorulen}
    assert P + "tckn.py" in havuz and P + "telefon.py" in havuz
    assert not [y for y in havuz if y.startswith(yayin.GOSTERIM)]
    assert not [y for y in gorulen if "meclis_uyeleri" in y.read_text("utf-8")]
    for y in yayin.GOSTERIM:
        assert (KOK / y).exists(), y
