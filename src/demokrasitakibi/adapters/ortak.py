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
              # Şişli olağanüstü toplantıda tarihle numara arasına toplantının adını yazıyor
              r"(?:Olağanüstü\s+Meclis(?:\s+Sıfatlı\s+Encümen)?\s+)?"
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


def bol_belgeler(karar: Karar, metin: str, no: str, bas: str, *, uzaklik: int = 500,
                 tarih: str = r"\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{4}") -> list[Karar]:
    """Art arda duran karar belgelerini, her belgenin başlığının (`bas`, ör. "HAYMANA BELEDİYE BAŞKANLIĞI")
    başından böler; karar no'su (`no` deseni, `no` ve isteğe bağlı `yil` grubu) başlıktan sonra gelir.

    `bol_kararlar`dan farkı: karar no'dan önce yazan tarih bir önceki karara kaymaz ve metnin içinde anılan
    başka kararların "Karar No" ifadeleri (önünde belge başlığı olmadığı için) bölme noktası sayılmaz.
    Aynı numaralı ardışık sayfalar birleşir. Belge başlığı hiç yoksa boş liste döner."""
    baslar = [m.start() for m in re.finditer(bas, metin, re.I | re.M)]
    parcalar: list[dict] = []
    for i, b in enumerate(baslar):
        son = baslar[i + 1] if i + 1 < len(baslar) else len(metin)
        m = re.compile(no, re.I | re.M).search(metin, b, min(son, b + uzaklik))
        n = m.group("no").translate(_OCR_RAKAM) if m else ""
        if not n.isdigit():
            if parcalar:   # numarası okunamayan ya da devam sayfası: önceki karara eklenir
                parcalar[-1]["son"] = son
            continue
        if parcalar and parcalar[-1]["no"] == int(n):
            parcalar[-1]["son"] = son
            continue
        ust = metin[b:max(m.end() + 200, b + uzaklik)][:son - b]
        t = next((x for d in re.finditer(tarih, ust) if (x := tarih_cevir(re.sub(r"\s", "", d.group(0))))), None)
        yil = m.groupdict().get("yil")
        parcalar.append({"no": int(n), "bas": b, "son": son, "tarih": t, "yil": int(yil) if yil else None})
    sonuc, gorulen = [], set()
    for p in parcalar:
        kid = f"{karar.kaynak_id}#{p['no']}"
        while kid in gorulen:
            kid += "-2"
        gorulen.add(kid)
        sonuc.append(replace(karar, kaynak_id=kid, karar_no=p["no"], tarih=p["tarih"] or karar.tarih,
                             # sonraki belgenin "T.C." satırı bu kararda kalmasın
                             metin=re.sub(r"\s*T\.?\s?C\.?\s*$", "", metin[p["bas"]:p["son"]]).strip(), konu="",
                             ham={**karar.ham, "toplu_kaynak": karar.kaynak_id, **({"belge_yil": p["yil"]} if p["yil"] else {})}))
    return sonuc


_KONU_BAS = re.compile(
    r"^(?:Gündemin\s+[\w. ]{1,30}\s+maddesi(?:nde)?\s*(?:bulunan|olan)?[,;:]?\s*"
    r"|(?:Belediye(?:miz)?\s+)?Meclis(?:i(?:miz)?)?(?:in|nin)\s+[\d./ ]+\s*tarih(?:li)?\s*(?:ve)?\s*[\d/ ]*\s*(?:sayılı|nolu)?"
    r"(?:\s+(?:meclis\s+)?karar\w*(?:\s+ile)?|\s+(?:birleşim|toplantı|oturum)\w*)[^.;]{0,160}?(?:havale\s+(?:olunan|edilen)|gönderilen)\s*;?\s*)+",
    re.I)


def konu_cikar(metin: str, sinir: int = 300) -> str:
    """Belgede konu satırı yoksa karar gövdesinin ilk cümlesinden konu: "Gündemin beşinci maddesinde bulunan ..."
    ve havale geçmişi atlanır, "... ilişkin konunun görüşülmesine geçildi"ye kadar alınır."""
    m = re.search(r"(?m)^\s*(?:MECLİS\s+)?K\s*A\s*R\s*A\s*R\s*[:;.\-–—]*\s*$", metin)
    g = re.sub(r"\s+", " ", metin[m.end():] if m else metin).strip()
    g = _KONU_BAS.sub("", g)
    g = re.sub(r"^(?:konu)?nun\s+(?:görüşülmesine|müzakeresine)\s+geçildi\W*", "", g).strip()
    m = re.match(r"(.{20,450}?)\s*(?:,?\s*konu(?:nun|sunun)\s+(?:görüşül|müzakere)|(?<=ilişkin)\s|(?<=hakkında)\s"
                 r"|\s+(?:okundu|görüşül(?:dü|erek|mesine)|okunmasına|müzakeresine)\b)", g, re.I) \
        or re.match(r"(.{20,450}?[a-zçğıöşü’'”\")])\.\s", g)
    k = m.group(1) if m else g
    if len(k) > sinir:
        k = k[:sinir].rsplit(" ", 1)[0] + "…"
    return k.strip(" ,;:.")
