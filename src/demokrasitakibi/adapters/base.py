from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Iterator

from ..models import Karar


class Adaptor(ABC):
    """Bir belediyenin karar kaynağı."""

    def __init__(self, belediye: str, ayarlar: dict | None = None,
                 getir: Callable[[str], object] | None = None):
        self.belediye = belediye
        self.ayarlar = ayarlar or {}
        # Testlerde ağ yerine sahte bir fonksiyon verilebilir.
        if getir is None:
            from ..http import get_json
            getir = get_json
        self.getir = getir

    @abstractmethod
    def kararlari_listele(self) -> Iterator[Karar]:
        """Kaynaktaki kararları (metinsiz) sırayla döndürür."""
