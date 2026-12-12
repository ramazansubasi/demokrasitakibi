"""Belediye kayıt defteri ve mahalle listelerini yükler."""
from __future__ import annotations

import json
from functools import cache
from importlib import resources


def _yukle(ad: str):
    return json.loads(resources.files(__package__).joinpath("data", ad).read_text("utf-8"))


@cache
def belediyeler() -> dict[str, dict]:
    return {b["kod"]: b for b in _yukle("belediyeler.json")["belediyeler"]}


@cache
def tarih_duzeltmeleri() -> dict[str, str]:
    """Kaynağın kendi belgesinde yanlış yazılmış karar tarihleri: karar kimliği → doğru tarih."""
    return {k: v["tarih"] for k, v in _yukle("tarih_duzeltme.json")["kararlar"].items()}


@cache
def mahalleler(belediye: str) -> list[str]:
    return _yukle("mahalleler.json").get(belediye, [])


@cache
def ilceler(il: str) -> dict[str, tuple[list[str], list[str]]]:
    """İldeki ilçe belediyeleri: kod → (ilçenin adları, mahalle listesi)."""
    from .mahalle import ESKI_ILCE_ADLARI
    return {b["kod"]: ([b["ilce"], *ESKI_ILCE_ADLARI.get(b["ilce"], [])], mahalleler(b["kod"]))
            for b in belediyeler().values() if b.get("il") == il and b.get("tur") == "ilçe"}
