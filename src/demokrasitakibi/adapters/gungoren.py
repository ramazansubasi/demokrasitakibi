"""Güngören Belediyesi: birleşim başına "Meclis Karar Özeti" PDF'leri.

Kaynak: https://www.gungoren.bel.tr/kurumsal/meclis-kararlari
Sayfa duyuruları herkese açık bir GraphQL uç noktasından alıyor
(`one.gungoren.bel.tr/graphql`, `announcements`, kategori
ParliamentDecisionAnnouncement). Her duyurunun `pdfIds` alanındaki ek
`one.gungoren.bel.tr/file/view/<id>` adresinden indiriliyor.
3 Aralık 2026'da 63 birleşim vardı (Ocak 2023 – Kasım 2026). PDF'te "S.No / Karar No /
Kararın Özü" tablosu var; 2023 belgeleri taranmış (OCR). Yalnızca özet.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterator

from ..metin import tarih_cevir
from ..models import Belge, Karar
from .ozet_pdf import TopluPdfAdaptor, yil_ay

GRAPHQL = "https://one.gungoren.bel.tr/graphql"
DOSYA = "https://one.gungoren.bel.tr/file/view/{id}"
SAYFA = "https://www.gungoren.bel.tr/duyurular/{id}"

SORGU = """query Announcements($filter: AnnouncementWhereInput, $orderBy: [AnnouncementOrderByWithRelationInput!],
  $after: String, $first: Int) {
  announcements(filter: $filter, orderBy: $orderBy, after: $after, first: $first) {
    pageInfo { hasNextPage endCursor }
    edges { node { id title description date pdfIds } }
  }
}"""

# Tablo satırı: sıra no ve karar no ayrı satırlarda ("1\\n55\\n…") ya da aynı satırda ("1 55");
# taranmış belgelerde OCR 1'i "l" okuyabiliyor.
SATIR = r"^[ \t]*[\dlI|]{1,3}[ \t]*(?:\n[ \t]*|[ \t]+)(?P<no>[\dlI|]{1,4})[ \t]*$"


class GungorenAdaptor(TopluPdfAdaptor):
    DESEN = SATIR
    OZET = True

    def gonder(self, url: str, govde: dict):
        from ..http import post_json
        return post_json(url, govde)

    def duyurular(self) -> Iterator[dict]:
        sonra = None
        for _ in range(100):
            j = self.gonder(GRAPHQL, {"operationName": "Announcements", "query": SORGU, "variables": {
                "first": 100, "after": sonra, "orderBy": {"date": "desc"},
                "filter": {"category": {"equals": "ParliamentDecisionAnnouncement"}}}})
            a = j["data"]["announcements"]
            for e in a["edges"]:
                yield e["node"]
            if not a["pageInfo"].get("hasNextPage"):
                break
            sonra = a["pageInfo"]["endCursor"]

    def kararlari_listele(self) -> Iterator[Karar]:
        for d in self.duyurular():
            baslik = (d.get("title") or "").strip()
            # "…02.11.2026 tarihli 1.Birleşiminde…"; yoksa duyuru tarihi
            m = re.search(r"(\d{1,2}[./]\d{1,2}[./]\d{4})\s*tarihli", d.get("description") or "")
            tarih = tarih_cevir(m.group(1)) if m else None
            if not tarih and d.get("date"):
                tarih = datetime.fromtimestamp(d["date"] / 1000, timezone.utc).date().isoformat()
            ya = yil_ay(baslik)
            for i, pid in enumerate(d.get("pdfIds") or []):
                url = DOSYA.format(id=pid)
                yield Karar(belediye=self.belediye, kaynak_id=url, baslik=baslik, tarih=tarih,
                            kaynak_url=SAYFA.format(id=d["id"]),
                            belgeler=[Belge(url=url, dosya_adi=f"{pid}.pdf")],
                            ham={"belge": baslik, "yil": ya[0] or None, "ay": ya[1] or None,
                                 "ozet_mi": True, "duyuru": d["id"], "ek": i + 1})
