"""Halk Özeti motoru: her karara sade Türkçe özet ve doğrulanmış mahalle listesi.

Varsayılan olarak yerelde çalışan açık bir model (Ollama) kullanılır; bkz.
docs/halk-ozeti-motoru.md.
"""
from .istem import ISTEM_SURUMU
from .motor import HalkOzetiMotoru, OzetSonucu
from .saglayici import (AnthropicSaglayici, OllamaSaglayici, OpenAIUyumluSaglayici, SaglayiciHatasi,
                        ZincirSaglayici, ortamdan)

__all__ = ["ISTEM_SURUMU", "HalkOzetiMotoru", "OzetSonucu", "AnthropicSaglayici", "OllamaSaglayici",
           "OpenAIUyumluSaglayici", "SaglayiciHatasi", "ZincirSaglayici", "ortamdan"]
