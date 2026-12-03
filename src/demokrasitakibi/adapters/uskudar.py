"""Üsküdar Belediyesi: e-belediye "Meclis - Encümen Oturumları" (tam metin).

Kaynak: https://ebelediye.uskudar.bel.tr/bilgilendirme/meclisOturumlari/list
Sayfanın kullandığı herkese açık uç noktalar (oturum açmak gerekmiyor):
  - dönemler: GET uskapiv2…/bilgilenme/meclis-donem?encumen=false (2004'ten bu yana)
  - oturumlar: GET uskapiv2…/bilgilenme/meclis-oturum?encumen=false&donemId=…
  - kararlar: POST uskapi…/api/YiMeclisKarar/select {"ObjectFilter": {"YI_MEC_ENC_OTURUM_ID": …}}
Kararlar sayfada bir oturumun "Gündem" düğmesine basınca bu son istekle yükleniyor.
Her kararda karar no, tarih, teklif (konu) ve RTF biçiminde (base64) tam metin var.
"""
from __future__ import annotations

import base64
import logging
from typing import Iterator

from ..metin import bosluk, rtf_metin, tarih_cevir
from ..models import Karar
from .base import Adaptor

log = logging.getLogger(__name__)

API2 = "https://uskapiv2.uskudar.bel.tr/api/ebelediye/bilgilenme"
KARAR_API = "https://uskapi.uskudar.bel.tr/api/YiMeclisKarar/select"
SAYFA = "https://ebelediye.uskudar.bel.tr/bilgilendirme/gundemler/{oturum}/0"


def rtf_coz(b64: str | None) -> str:
    if not b64:
        return ""
    try:
        ham = base64.b64decode(b64)
    except ValueError:
        return ""
    if not ham.lstrip().startswith(b"{\\rtf"):
        return ham.decode("utf-8", "replace")
    return rtf_metin(ham.decode("latin-1"))


def konu_duzelt(s: str) -> str:
    """"ÖZEL KALEM MÜDÜRLÜĞÜNÜN, … TEKLİFİ." gibi tamamı büyük harfli teklifi olduğu gibi bırakır, boşlukları toplar."""
    return bosluk(s or "").rstrip(" .")


class UskudarAdaptor(Adaptor):
    yeniden_eskiye = True

    def gonder(self, url: str, govde: dict):
        from ..http import post_json
        return post_json(url, govde)

    def kararlari_listele(self) -> Iterator[Karar]:
        donemler = self.getir(f"{API2}/meclis-donem?encumen=false").get("Results") or []
        for donem in donemler:
            oturumlar = self.getir(f"{API2}/meclis-oturum?encumen=false&donemId={donem['ID']}").get("Results") or []
            oturumlar.sort(key=lambda o: o.get("OTURUM_TARIHI") or "", reverse=True)
            for o in oturumlar:
                try:
                    j = self.gonder(KARAR_API, {"Entity": {"ID": 0}, "AuthTicket": "",
                                                "ObjectFilter": {"YI_MEC_ENC_OTURUM_ID": o["ID"]}})
                except Exception as e:
                    log.warning("Üsküdar oturumu %s okunamadı: %s", o.get("ID"), e)
                    continue
                kararlar = (j or {}).get("Results") or []
                kararlar.sort(key=lambda x: x.get("KARAR_NO") or 0, reverse=True)
                for x in kararlar:
                    if x.get("INT_YAYINLANSIN") is False:
                        continue
                    k = self._karar(x, o, donem)
                    if k:
                        yield k

    def _karar(self, x: dict, oturum: dict, donem: dict) -> Karar | None:
        konu = konu_duzelt(x.get("KONU") or x.get("TEKLIF") or "")
        metin = rtf_coz(x.get("KARAR_METNI")) or x.get("KARAR_METNI_STR") or konu
        if not metin:
            return None
        return Karar(
            belediye=self.belediye,
            kaynak_id=f"{oturum['ID']}/{x.get('ID')}",
            baslik=konu,
            konu=konu,
            tarih=tarih_cevir(x.get("TARIH") or oturum.get("OTURUM_TARIHI")),
            karar_no=x.get("KARAR_NO") if isinstance(x.get("KARAR_NO"), int) else None,
            metin=metin,
            kaynak_url=SAYFA.format(oturum=oturum["ID"]),
            ham={"donem": donem.get("ADI"), "oturum": oturum.get("ACIKLAMA"),
                 "rapor_no": x.get("RAPOR_NO"), "komisyon": x.get("KomisyonIsim")},
        )
