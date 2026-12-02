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
def mahalleler(belediye: str) -> list[str]:
    return _yukle("mahalleler.json").get(belediye, [])
