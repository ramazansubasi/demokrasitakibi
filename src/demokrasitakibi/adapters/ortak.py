"""Adaptörlerin paylaştığı yardımcılar: HTML'den metin, bağlantı toplama, toplu metni bölme."""
from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import replace

from ..metin import tarih_bul, tarih_cevir
from ..models import Karar


def html_metin(s: str) -> str:
    """HTML'i satır yapısını koruyarak düz metne çevirir."""
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s or "")
    s = re.sub(r"<\s*(br|/p|/li|/tr|/h\d|/div)\s*/?>", "\n", s, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return "\n".join(re.sub(r"[^\S\n]+", " ", x).strip() for x in s.splitlines() if x.strip())


def baglantilar(sayfa: str, taban: str, desen: str) -> list[tuple[str, str]]:
    """Sayfadaki, adresi `desen` ile eşleşen bağlantılar: [(mutlak adres, bağlantı metni)], sıra korunur."""
    gorulen, sonuc = set(), []
    for m in re.finditer(r'<a\b[^>]*?href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', sayfa, re.S | re.I):
        adres = html.unescape(m.group(1)).strip()
        if not re.search(desen, adres):
            continue
        adres = urllib.parse.urljoin(taban, adres)
        if adres in gorulen:
            continue
        gorulen.add(adres)
        sonuc.append((adres, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()))
    return sonuc


# Taranmış belgelerde OCR'ın rakam yerine okuduğu harfler
_OCR_RAKAM = str.maketrans({"l": "1", "I": "1", "|": "1", "O": "0", "o": "0"})

# Sık görülen karar başlıkları
BASLIK_KARAR_NO = r"Karar\s+No\s*[:.]?\s*(?P<yil>\d{4})\s*/\s*(?P<no>\d{1,4})\b"
# Özet tabloları: "06.03.2025 21 Refahiye ..." ya da "06.11.2026 2026/61 ..."
SATIR_OZET = (r"(?m)(?:^|(?<=\s))(?P<tarih>\d{1,2}[./]\d{1,2}[./]\d{4})\s+"
              r"(?:\d{4}\s*[/l|]\s*)?(?P<no>[\dlI|]{1,4})\s+(?=\S)(?!\d{1,2}[./]\d{1,2}[./]\d{4})")


def bol_kararlar(karar: Karar, metin: str, desen: str) -> list[Karar]:
    """Birçok karar içeren metni `desen`in her eşleşmesinden böler.

    `desen` bir `no` adlı grup içermeli; isteğe bağlı `tarih` grubu da kullanılır.
    Aynı karar numarası art arda gelirse (çok sayfalı karar, her sayfada başlık)
    parçalar birleştirilir. Eşleşme yoksa kayıt olduğu gibi tek karar sayılır.
    """
    eslesmeler = []
    for m in re.finditer(desen, metin, re.I | re.M):
        no = m.group("no").translate(_OCR_RAKAM)
        if no.isdigit():
            eslesmeler.append((m, int(no)))
    if not eslesmeler:
        karar.metin = metin
        return [karar]
    parcalar: list[Karar] = []
    for i, (m, no) in enumerate(eslesmeler):
        son = eslesmeler[i + 1][0].start() if i + 1 < len(eslesmeler) else len(metin)
        parca = metin[m.start():son].strip()
        if parcalar and parcalar[-1].karar_no == no:
            parcalar[-1].metin += "\n" + parca
            continue
        tarih = None
        if "tarih" in m.groupdict() and m.group("tarih"):
            tarih = tarih_cevir(m.group("tarih"))
        kid = f"{karar.kaynak_id}#{no}"
        if any(p.kaynak_id == kid for p in parcalar):
            kid = f"{kid}-{i}"
        parcalar.append(replace(
            karar,
            kaynak_id=kid,
            karar_no=no,
            tarih=tarih or tarih_bul(parca) or karar.tarih,
            metin=parca,
            konu="",
            ham={**karar.ham, "toplu_kaynak": karar.kaynak_id},
        ))
    return parcalar
