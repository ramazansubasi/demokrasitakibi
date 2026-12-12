"""Halk Özeti için dil modeli sağlayıcıları.

Varsayılan: kendi bilgisayarınızda çalışan açık bir model (Ollama). Ollama
yoksa ya da yanıt vermiyorsa isteğe bağlı bir yedek sağlayıcıya geçilebilir:
OpenAI uyumlu herhangi bir uç nokta (vLLM, llama.cpp sunucusu, LM Studio,
barındırılan servisler) ya da Anthropic API.

Her sağlayıcı aynı tek metodu uygular:

    uret(sistem: str, istem: str, sema: dict) -> str   # modelin JSON yanıtı (metin)

Ayarlar ortam değişkenlerinden okunur (bkz. `ortamdan`), böylece komut
satırına anahtar yazmak gerekmez.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

VARSAYILAN_OLLAMA_MODELI = "gemma3:12b"
VARSAYILAN_ANTHROPIC_MODELI = "claude-haiku-5-5"


class SaglayiciHatasi(RuntimeError):
    """Model sunucusuna ulaşılamadı ya da geçersiz yanıt verdi."""


class Saglayici(Protocol):
    ad: str
    model: str

    def uret(self, sistem: str, istem: str, sema: dict) -> str: ...


def _post_json(url: str, govde: dict, basliklar: dict | None = None, zaman_asimi: int = 600) -> dict:
    veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=veri, method="POST",
                                 headers={"Content-Type": "application/json", **(basliklar or {})})
    try:
        with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        ayrinti = e.read().decode("utf-8", errors="replace")[:500]
        raise SaglayiciHatasi(f"{url}: HTTP {e.code} {ayrinti}") from e
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
        raise SaglayiciHatasi(f"{url}: {e}") from e


def dusunceyi_at(s: str) -> str:
    """Düşünen modellerin (Qwen3 vb.) <think> bloğunu ve ```json çitlerini temizler."""
    s = re.sub(r"<think>.*?</think>", "", s or "", flags=re.S).strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, flags=re.S)
    return m.group(1) if m else s


@dataclass
class OllamaSaglayici:
    """Yerelde çalışan Ollama sunucusu (https://ollama.com). Varsayılan sağlayıcı."""

    model: str = VARSAYILAN_OLLAMA_MODELI
    adres: str = "http://localhost:11434"
    baglam: int = 8192          # num_ctx: Ollama'nın varsayılanı uzun kararlar için kısa kalır
    dusun: bool | None = None   # Qwen3 gibi düşünen modellerde False önerilir
    ad: str = "ollama"

    def uret(self, sistem: str, istem: str, sema: dict) -> str:
        govde = {
            "model": self.model,
            "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": istem}],
            "stream": False,
            "format": sema,  # yapılandırılmış çıktı: yanıt bu JSON şemasına uyar
            "options": {"temperature": 0, "num_ctx": self.baglam},
            "keep_alive": "10m",
        }
        if self.dusun is not None:
            govde["think"] = self.dusun
        d = _post_json(self.adres.rstrip("/") + "/api/chat", govde)
        try:
            return dusunceyi_at(d["message"]["content"])
        except (KeyError, TypeError) as e:
            raise SaglayiciHatasi(f"Ollama yanıtı beklenmedik: {str(d)[:300]}") from e


@dataclass
class OpenAIUyumluSaglayici:
    """`/v1/chat/completions` sunan her servis: vLLM, llama.cpp, LM Studio ya da barındırılan API'ler."""

    model: str
    adres: str = "http://localhost:8000/v1"
    anahtar: str = ""
    ad: str = "openai"

    def uret(self, sistem: str, istem: str, sema: dict) -> str:
        basliklar = {"Authorization": f"Bearer {self.anahtar}"} if self.anahtar else {}
        govde = {
            "model": self.model,
            "messages": [{"role": "system", "content": sistem}, {"role": "user", "content": istem}],
            "temperature": 0,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "halk_ozeti", "schema": sema}},
        }
        d = _post_json(self.adres.rstrip("/") + "/chat/completions", govde, basliklar)
        try:
            return dusunceyi_at(d["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as e:
            raise SaglayiciHatasi(f"yanıt beklenmedik: {str(d)[:300]}") from e


@dataclass
class AnthropicSaglayici:
    """Barındırılan yedek: Anthropic Messages API."""

    anahtar: str
    model: str = VARSAYILAN_ANTHROPIC_MODELI
    adres: str = "https://api.anthropic.com"
    ad: str = "anthropic"

    def uret(self, sistem: str, istem: str, sema: dict) -> str:
        sistem = sistem + "\n\nYalnızca şu JSON şemasına uyan tek bir JSON nesnesi döndür:\n" + json.dumps(
            sema, ensure_ascii=False)
        d = _post_json(self.adres.rstrip("/") + "/v1/messages",
                       # Güncel modeller temperature kabul etmiyor (400); düşünme payı düşük tutulur
                       {"model": self.model, "max_tokens": 4096, "output_config": {"effort": "low"},
                        "system": sistem, "messages": [{"role": "user", "content": istem}]},
                       {"x-api-key": self.anahtar, "anthropic-version": "2023-06-01"})
        try:
            return dusunceyi_at("".join(b.get("text", "") for b in d["content"] if b.get("type") == "text"))
        except (KeyError, TypeError) as e:
            raise SaglayiciHatasi(f"Anthropic yanıtı beklenmedik: {str(d)[:300]}") from e


@dataclass
class ZincirSaglayici:
    """Sırayla dener: birincisi ulaşılamazsa sonrakine geçer (ör. Ollama → yedek)."""

    halkalar: list = field(default_factory=list)
    son_kullanilan: object | None = None

    @property
    def ad(self) -> str:
        return (self.son_kullanilan or self.halkalar[0]).ad

    @property
    def model(self) -> str:
        return (self.son_kullanilan or self.halkalar[0]).model

    def uret(self, sistem: str, istem: str, sema: dict) -> str:
        hatalar = []
        for s in self.halkalar:
            try:
                yanit = s.uret(sistem, istem, sema)
                self.son_kullanilan = s
                return yanit
            except SaglayiciHatasi as e:
                hatalar.append(f"{s.ad}: {e}")
        raise SaglayiciHatasi("hiçbir sağlayıcı yanıt vermedi: " + " | ".join(hatalar))


def _ollama_adresi(host: str) -> str:
    """OLLAMA_HOST "0.0.0.0:11434" gibi sunucu tarafı biçimde de verilebilir."""
    host = (host or "http://localhost:11434").replace("0.0.0.0", "localhost")
    return host if "://" in host else "http://" + host


def olustur(ad: str, model: str | None = None, ortam: dict | None = None) -> Saglayici:
    """Ada göre sağlayıcı kurar. Ayrıntılar ortam değişkenlerinden okunur."""
    o = os.environ if ortam is None else ortam
    ad = (ad or "ollama").lower()
    if ad == "ollama":
        dusun = o.get("DT_OZET_DUSUN")
        return OllamaSaglayici(
            model=model or o.get("DT_OZET_MODEL") or VARSAYILAN_OLLAMA_MODELI,
            adres=_ollama_adresi(o.get("OLLAMA_HOST", "")),
            baglam=int(o.get("DT_OZET_BAGLAM", 8192)),
            dusun=None if dusun is None else dusun.lower() in ("1", "true", "evet"),
        )
    if ad == "openai":
        m = model or o.get("DT_OZET_YEDEK_MODEL") or o.get("DT_OZET_MODEL")
        if not m:
            raise SystemExit("openai sağlayıcısı için DT_OZET_YEDEK_MODEL (ya da --model) gerekli")
        return OpenAIUyumluSaglayici(model=m, adres=o.get("DT_OZET_API_ADRESI", "http://localhost:8000/v1"),
                                     anahtar=o.get("DT_OZET_API_ANAHTARI", ""))
    if ad == "anthropic":
        anahtar = o.get("ANTHROPIC_API_KEY")
        if not anahtar:
            raise SystemExit("anthropic sağlayıcısı için ANTHROPIC_API_KEY gerekli")
        return AnthropicSaglayici(anahtar=anahtar,
                                  model=model or o.get("DT_OZET_YEDEK_MODEL") or VARSAYILAN_ANTHROPIC_MODELI)
    raise SystemExit(f"bilinmeyen sağlayıcı: {ad} (ollama, openai, anthropic)")


def ortamdan(saglayici: str | None = None, model: str | None = None, yedek: str | None = None,
             ortam: dict | None = None) -> Saglayici:
    """Ortam değişkenlerine göre sağlayıcıyı (ve varsa yedeğini) kurar.

    DT_OZET_SAGLAYICI  birincil sağlayıcı (varsayılan: ollama)
    DT_OZET_YEDEK      birincil ulaşılamazsa denenecek sağlayıcı (boş: yedek yok)
    """
    o = os.environ if ortam is None else ortam
    birincil = olustur(saglayici or o.get("DT_OZET_SAGLAYICI", "ollama"), model, o)
    yedek = yedek if yedek is not None else o.get("DT_OZET_YEDEK", "")
    if not yedek:
        return birincil
    return ZincirSaglayici([birincil, olustur(yedek, None, o)])
