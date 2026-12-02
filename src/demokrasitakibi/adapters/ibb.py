"""İstanbul Büyükşehir Belediyesi meclis kararları.

Kaynak: https://webapi.ibb.istanbul/api/meclis-kararlari (Strapi v4 REST API).
2 Aralık 2026'da incelendi: 31.489 karar, en eskisi 2010, en yenisi
12.11.2026. Her kayıtta kararın tam metni HTML olarak (`detay`) geliyor,
bu yüzden PDF indirmeye gerek yok.

Kayıt biçimi:
    {"id": 31911, "attributes": {"tarih": "2026-11-12", "kararNo": "1232",
     "dosyaNo": "1232", "ozet": "Fatih İlçesi, Karagümrük Mahallesi, ...",
     "detay": "<p>...</p>", "slug": "...", "updatedAt": "..."}}

Not: İBB kararları birçok ilçeyi ilgilendirir ("Fatih İlçesi, Karagümrük
Mahallesi"); mahalle eşleştirmede ilçe de metinden çıkarılmalı (2. adım).
"""
from __future__ import annotations

import html
import re
from typing import Iterator

from ..models import Karar
from .base import Adaptor


def html_metin(s: str) -> str:
    s = re.sub(r"<\s*(br|/p|/li|/tr|/h\d)\s*/?>", "\n", s or "", flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return "\n".join(re.sub(r"[^\S\n]+", " ", x).strip() for x in s.splitlines() if x.strip())


class IBBAdaptor(Adaptor):
    API = "https://webapi.ibb.istanbul/api/meclis-kararlari"
    SAYFA_BOYU = 100

    def kararlari_listele(self) -> Iterator[Karar]:
        api = self.ayarlar.get("api", self.API)
        sayfa = 1
        while True:
            # id'ye göre sıralı sayfalama: toplama sırasında yeni karar eklense de sayfalar kaymaz
            d = self.getir(f"{api}?sort=id:asc&pagination[page]={sayfa}&pagination[pageSize]={self.SAYFA_BOYU}")
            for r in d.get("data", []):
                a = r.get("attributes", {})
                no = str(a.get("kararNo") or "").strip()
                tarih = a.get("tarih")
                if tarih == "1970-01-01":  # kaynakta tarihi boş kayıtlar
                    tarih = None
                yield Karar(
                    belediye=self.belediye,
                    kaynak_id=str(r["id"]),
                    baslik=(a.get("ozet") or "").strip(),
                    konu=(a.get("ozet") or "").strip(),
                    tarih=tarih,
                    karar_no=int(no) if no.isdigit() else None,
                    kaynak_url=f"{api}/{r['id']}",
                    metin=html_metin(a.get("detay", "")),
                    ham={"id": r["id"], **{k: v for k, v in a.items() if k != "detay"}},
                )
            sayfalama = d.get("meta", {}).get("pagination", {})
            if sayfa >= sayfalama.get("pageCount", 0):
                break
            sayfa += 1
