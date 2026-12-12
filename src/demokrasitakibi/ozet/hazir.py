"""Önceden yazılmış Halk Özetlerini (tohum/halk-ozeti/) havuza aktarma.

Yerel model çalışmadığında özetler başka yerde (ör. Claude ile, karar karar
okunarak) yazılıp depoya JSON olarak eklenir:

    {
      "saglayici": "claude",
      "model": "claude-opus-5-5",
      "kararlar": [
        {"id": "istanbul-tuzla:31f7becb2c55",
         "ozet": "…",
         "mahalleler": [{"ilce": "Tuzla", "mahalle": "Akfırat"}],   # boş: kalıpla bulunanlar kalır
         "ozet_belirsiz": false}
      ]
    }

Her özet yerel modelin yanıtı gibi `HalkOzetiMotoru` denetiminden geçer
(uydurma sayı, cümle sayısı, metinde geçmeyen mahalle); geçemeyen kaydedilmez.
Aynı özet aynı modelle zaten kayıtlıysa karara dokunulmaz.
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

from ..depo import Depo
from .motor import HalkOzetiMotoru

log = logging.getLogger(__name__)

OZET_KLASORU = Path("tohum/halk-ozeti")


class HazirSaglayici:
    """Tek bir hazır yanıtı döndüren sağlayıcı (model çağrısı yapılmaz)."""

    def __init__(self, ad: str, model: str):
        self.ad = ad
        self.model = model
        self.yanit = "{}"

    def uret(self, sistem: str, istem: str, sema: dict) -> str:
        return self.yanit


def _oku(yol: Path) -> dict:
    acici = gzip.open if yol.suffix == ".gz" else open
    with acici(yol, "rt", encoding="utf-8") as f:
        return json.load(f)


def ozet_dosyasi_uygula(depo: Depo, yol: str | Path) -> dict[str, int]:
    veri = _oku(Path(yol))
    saglayici = HazirSaglayici(veri.get("saglayici", "hazir"), veri.get("model", ""))
    motor = HalkOzetiMotoru(saglayici, en_fazla_deneme=1, hazir=True)
    sayac = {"yeni": 0, "ayni": 0, "karar_yok": 0, "reddedildi": 0}
    for r in veri.get("kararlar", []):
        k = depo.getir(r["id"])
        if k is None:
            sayac["karar_yok"] += 1
            continue
        if k.halk_ozeti == r["ozet"] and k.ozet_bilgi.get("model") == saglayici.model:
            sayac["ayni"] += 1
            continue
        saglayici.yanit = json.dumps({"ozet": r["ozet"], "mahalleler": r.get("mahalleler") or [],
                                      "ozet_belirsiz": bool(r.get("ozet_belirsiz"))}, ensure_ascii=False)
        onceki = (k.halk_ozeti, dict(k.ozet_bilgi))
        s = motor.uygula(k)
        if not s.basarili:
            log.warning("%s: hazır özet reddedildi: %s", k.id, "; ".join(s.uyarilar))
            sayac["reddedildi"] += 1
            if onceki[0]:  # eski geçerli özet varsa onu koru
                continue
        else:
            sayac["yeni"] += 1
        depo.kaydet(k)
    return sayac


def hazir_ozetleri_uygula(depo: Depo, yollar: list[str] | None = None) -> dict[str, dict[str, int]]:
    dosyalar = [Path(y) for y in yollar] if yollar else sorted(OZET_KLASORU.glob("*.json*"))
    return {y.name: ozet_dosyasi_uygula(depo, y) for y in dosyalar}
