from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Iterator

from ..models import Karar


class Adaptor(ABC):
    """Bir belediyenin karar kaynağı."""

    # True ise kararlar yeniden eskiye sıralı gelir; toplayıcı havuzda zaten olan
    # kararlardan uzun bir seri görünce durabilir (günlük artımlı toplama).
    yeniden_eskiye = False

    def __init__(self, belediye: str, ayarlar: dict | None = None,
                 getir: Callable[[str], object] | None = None,
                 getir_metin: Callable[[str], str] | None = None):
        self.belediye = belediye
        self.ayarlar = ayarlar or {}
        # Testlerde ağ yerine sahte bir fonksiyon verilebilir.
        if getir is None:
            from ..http import get_json
            getir = get_json
        self.getir = getir
        # HTML sayfası okuyan adaptörler için
        if getir_metin is None:
            from ..http import get_text
            getir_metin = get_text
        self.getir_metin = getir_metin

    @abstractmethod
    def kararlari_listele(self) -> Iterator[Karar]:
        """Kaynaktaki kararları (metinsiz) sırayla döndürür."""
