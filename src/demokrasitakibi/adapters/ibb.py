"""İstanbul Büyükşehir Belediyesi meclis kararları API'si.

DİKKAT: Bu adaptör henüz canlı API'ye karşı doğrulanmadı. Alan adları,
önceki projede İBB API'sinden toplanan kayıtlardaki alanlara (id, slug,
karar no, tarih, konu) göre tahmin edildi. Ağ erişimi açıldığında ilk iş
gerçek yanıtla karşılaştırılıp `ALANLAR` güncellenecek.
"""
from __future__ import annotations

from typing import Iterator

from ..models import Belge, Karar
from .base import Adaptor
from .tuzla import _tarih


def _ilk(r: dict, adlar: tuple[str, ...]):
    for a in adlar:
        if r.get(a) not in (None, ""):
            return r[a]
    return None


class IBBAdaptor(Adaptor):
    API = "https://webapi.ibb.istanbul/api/meclis-kararlari"
    SITE = "https://www.ibb.istanbul"
    ALANLAR = {
        "id": ("id", "Id", "kararId"),
        "no": ("kararNo", "karar_no", "number", "no"),
        "tarih": ("kararTarihi", "tarih", "date", "meetingDate"),
        "konu": ("konu", "subject", "title", "baslik"),
        "slug": ("slug", "Slug"),
        "belgeler": ("documents", "dosyalar", "files", "pdf", "pdfUrl"),
    }

    def _kayitlar(self, d) -> list[dict]:
        if isinstance(d, list):
            return d
        for k in ("data", "items", "result", "results"):
            if isinstance(d.get(k), list):
                return d[k]
        return []

    def kararlari_listele(self) -> Iterator[Karar]:
        api = self.ayarlar.get("api", self.API)
        sayfa = 1
        while True:
            d = self.getir(f"{api}?page={sayfa}&pageSize=100")
            kayitlar = self._kayitlar(d)
            if not kayitlar:
                break
            for r in kayitlar:
                A = self.ALANLAR
                ham_belge = _ilk(r, A["belgeler"]) or []
                if isinstance(ham_belge, (str, dict)):
                    ham_belge = [ham_belge]
                belgeler = []
                for b in ham_belge:
                    url = b if isinstance(b, str) else (b.get("url") or b.get("path") or "")
                    if url.startswith("/"):
                        url = self.SITE + url
                    if url:
                        belgeler.append(Belge(url=url, dosya_adi=url.rsplit("/", 1)[-1]))
                no = _ilk(r, A["no"])
                konu = _ilk(r, A["konu"]) or ""
                slug = _ilk(r, A["slug"])
                yield Karar(
                    belediye=self.belediye,
                    kaynak_id=str(_ilk(r, A["id"]) or slug),
                    baslik=konu,
                    konu=konu,
                    tarih=_tarih(str(_ilk(r, A["tarih"]) or "")),
                    karar_no=int(no) if str(no or "").isdigit() else None,
                    kaynak_url="",  # karar sayfası adresi API doğrulanınca eklenecek
                    belgeler=belgeler,
                    ham=r,
                )
            if isinstance(d, dict) and d.get("pagination", {}).get("hasMore") is False:
                break
            sayfa += 1
