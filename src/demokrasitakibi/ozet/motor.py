"""Halk Özeti motoru: karar metni → sade özet + doğrulanmış mahalleler.

    motor = HalkOzetiMotoru(ortamdan())     # varsayılan: yerel Ollama
    sonuc = motor.uygula(karar)             # karar.halk_ozeti, karar.mahalleler güncellenir

Akış:
1. Metin yoksa (ör. taranmış PDF, OCR yok) modele gidilmez: durum "metin_yok".
2. Modelden JSON istenir: özet, mahalleler, ozet_belirsiz.
3. Yanıt denetlenir (denetim.py). Uydurma sayı, fazla cümle, muğlak ifade
   bulunursa sorunlar modele bildirilip bir kez daha istenir.
4. Mahalleler ancak metinde mahalle olarak geçiyorsa kabul edilir; büyükşehir
   kararlarında ilçe de metinde geçmeli ve kayıt defterinde bulunmalı.
5. Sayı uydurması düzelmezse özet kaydedilmez ("reddedildi"); kayıt sonra
   yeniden denenebilir.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..kayit import belediyeler, ilceler, mahalleler
from ..metin import kucuk, metin_parmak_izi
from ..models import Karar
from . import denetim, istem
from .saglayici import Saglayici, SaglayiciHatasi

log = logging.getLogger(__name__)

EN_AZ_METIN = 40  # bundan kısa metinden özet yazılmaz


@dataclass
class OzetSonucu:
    durum: str                      # tamam | uyarili | metin_yok | reddedildi | hata
    ozet: str = ""
    mahalleler: list[str] = field(default_factory=list)   # doğrulanmış mahalle adları
    # Büyükşehir kararlarında ilçe belediye kodu → mahalleler (Karar.ilce_mahalleler ile aynı biçim)
    ilce_mahalleler: dict[str, list[str]] = field(default_factory=dict)
    belirsiz: bool = False
    uyarilar: list[str] = field(default_factory=list)
    saglayici: str = ""
    model: str = ""
    deneme: int = 0

    @property
    def basarili(self) -> bool:
        return self.durum in ("tamam", "uyarili")


class HalkOzetiMotoru:
    def __init__(self, saglayici: Saglayici, en_fazla_deneme: int = 2, hazir: bool = False):
        """hazir=True: önceden yazılmış özetler (tohum/halk-ozeti) içe aktarılıyor.

        Bu özetler yazıldıkları anda denetlenmiştir; kurallar sonradan sıkılaştığında
        sitedeki metin kendiliğinden değişmesin diye kısaltılmaz, dolgu cümlesi atılmaz
        ve yalnızca uydurma sayı ya da bozuk yanıt gibi ağır sorunlarda reddedilir.
        Yeni kurallara uymayanlar "uyarili" kaydedilir.
        """
        self.saglayici = saglayici
        self.en_fazla_deneme = en_fazla_deneme
        self.hazir = hazir

    # -- yardımcılar -------------------------------------------------------
    @staticmethod
    def _belediye(k: Karar) -> dict:
        return belediyeler().get(k.belediye, {"ad": k.belediye, "tur": "ilçe", "il": None})

    def _yaniti_coz(self, ham: str) -> dict:
        d = json.loads(ham)
        if not isinstance(d, dict):
            raise ValueError("JSON nesnesi değil")
        return d

    def _mahalleleri_dogrula(self, k: Karar, bel: dict, onerilen: list
                             ) -> tuple[list[str], dict[str, list[str]], list[str]]:
        kabul, ilce_kabul, uyari = [], {}, []
        buyuksehir = bel.get("tur") == "büyükşehir"
        il_ilceleri = ({kucuk(ad): kod for kod, (adlar, _) in ilceler(bel.get("il")).items() for ad in adlar}
                       if buyuksehir else {})
        for m in onerilen if isinstance(onerilen, list) else []:
            if isinstance(m, str):
                m = {"ilce": "", "mahalle": m}
            if not isinstance(m, dict):
                continue
            ad = str(m.get("mahalle") or "").strip()
            if buyuksehir:
                kod = denetim.ilce_dogrula(str(m.get("ilce") or ""), k.metin, il_ilceleri)
                if not kod:
                    uyari.append(f"ilçesi doğrulanamayan mahalle atlandı: {m.get('ilce')}/{ad}")
                    continue
                dogru = denetim.mahalle_dogrula(ad, k.metin, mahalleler(kod))
                if dogru:
                    kabul.append(dogru)
                    ilce_kabul.setdefault(kod, set()).add(dogru)
                else:
                    uyari.append(f"metinde bulunmayan mahalle atlandı: {m.get('ilce')}/{ad}")
            else:
                dogru = denetim.mahalle_dogrula(ad, k.metin, mahalleler(k.belediye))
                if dogru:
                    kabul.append(dogru)
                else:
                    uyari.append(f"metinde bulunmayan mahalle atlandı: {ad}")
        return sorted(set(kabul)), {kod: sorted(v) for kod, v in sorted(ilce_kabul.items())}, uyari

    def _denetle(self, d: dict, kaynak: str, bilinen: list[str] | None = None) -> tuple[list[str], list[str]]:
        """(ağır sorunlar, hafif sorunlar). Ağır sorun varsa özet kaydedilmez."""
        agir, hafif = [], []
        ozet = d.get("ozet")
        if not isinstance(ozet, str) or not ozet.strip():
            return ["özet boş"], []
        resmi_disi = denetim.resmi_olmayan_mahalleler(ozet, bilinen or [])
        if resmi_disi:
            hafif.append("resmî mahalle listesinde olmayan ad mahalle gibi yazılmış: " + ", ".join(resmi_disi)
                         + " (listedeki resmî adı kullan; metin vermiyorsa \"tapuda '...' olarak geçen bölge\" de)")
        if denetim.json_artigi(ozet):
            agir.append("özet metninin içine JSON alanları karışmış; yalnızca özet cümlelerini yaz")
        n = len(denetim.cumleler(ozet))
        if n > 4:
            agir.append(f"özet {n} cümle; en fazla 3 cümle yaz")
        elif n > 2:
            hafif.append(f"özet {n} cümle; tek cümle esas, en fazla 2 cümle yaz")
        sinir = denetim.ozet_siniri(kaynak)
        if len(ozet) > sinir:
            hafif.append(f"özet {len(ozet)} karakter; en fazla {sinir} karakter yaz, "
                         "yalnızca nerede ne değiştiğini söyle")
        eksik_kisi = denetim.eksik_kisi_adlari(ozet, kaynak)
        if eksik_kisi:
            hafif.append("karar metninde adı geçen kişiler özette yok: " + ", ".join(eksik_kisi)
                         + " (bu kişileri ad ve soyadıyla özete yaz)")
        if denetim.bos_sonuc(ozet):
            hafif.append("özet yalnızca 'onaylandı' diyor; ne değiştiğini (hizmet, fiyat, kimler, şart) yaz, "
                         "ayrıntı metinde yoksa 'karar ekinde, metinde yazmıyor' de")
        mevzuat = denetim.mevzuat_atiflari(ozet)
        if mevzuat:
            hafif.append("kanun ya da madde atfı: " + ", ".join(mevzuat) + " (mevzuat yazma)")
        dolgu = denetim.dolgu_cumleleri(ozet)
        if dolgu:
            hafif.append("metinde yazmayan amaç ya da fayda yorumu (dolgu): " + " | ".join(dolgu)
                         + " (bu cümleyi çıkar; yalnızca metindeki somut bilgiyi yaz)")
        uydurma = denetim.uydurma_sayilar(ozet, kaynak)
        if uydurma:
            agir.append("metinde olmayan sayılar: " + ", ".join(uydurma)
                        + " (sayıları metindekiyle birebir aynı ver)")
        yabanci = denetim.metinde_olmayan_adlar(ozet, kaynak)
        if yabanci:
            (hafif if self.hazir else agir).append("karar metninde geçmeyen adlar: " + ", ".join(yabanci)
                        + " (yalnızca metindeki adları kullan)")
        muglak = denetim.muglak_ifadeler(ozet)
        if muglak:
            hafif.append("muğlak ya da resmî ifadeler: " + ", ".join(muglak)
                         + " (metindeki somut yer, ad ve sayıları kullan)")
        return agir, hafif

    # -- ana işlev ---------------------------------------------------------
    def ozetle(self, k: Karar) -> OzetSonucu:
        bel = self._belediye(k)
        kaynak = "\n".join(x for x in (k.konu, k.metin) if x)
        temel = OzetSonucu(durum="metin_yok", saglayici=self.saglayici.ad, model=self.saglayici.model)
        if len(kaynak.strip()) < EN_AZ_METIN:
            temel.uyarilar.append("karar metni yok ya da okunamadı (taranmış belge olabilir)")
            return temel
        # Kararın künyesi (tarih, numara) özette geçebilir; sayı denetimine eklenir
        kunye = " ".join(str(x) for x in (k.tarih, k.karar_no, k.baslik) if x)
        if k.ilce_mahalleler:
            bel_ad = {kod: b.get("ilce") or kod for kod, b in belediyeler().items()}
            aday = [f"{bel_ad.get(kod, kod)}/{m}" for kod, ms in k.ilce_mahalleler.items() for m in ms]
        else:
            aday = list(k.mahalleler)
        bilinen = mahalleler(k.belediye)
        duzeltme: list[str] | None = None
        son: OzetSonucu | None = None
        for deneme in range(1, self.en_fazla_deneme + 1):
            iste = istem.kullanici_istemi(k, k.metin or kaynak, bel.get("ad", k.belediye), aday, bilinen,
                                          duzeltme)
            try:
                ham = self.saglayici.uret(istem.SISTEM, iste, istem.SEMA)
            except SaglayiciHatasi as e:
                return OzetSonucu(durum="hata", uyarilar=[str(e)], saglayici=self.saglayici.ad,
                                  model=self.saglayici.model, deneme=deneme)
            try:
                d = self._yaniti_coz(ham)
            except (ValueError, json.JSONDecodeError) as e:
                agir, hafif, d = [f"yanıt geçerli JSON değil ({e})"], [], {}
            else:
                agir, hafif = self._denetle(d, kaynak + "\n" + kunye, bilinen)
            mah, ilce_mah, mah_uyari = self._mahalleleri_dogrula(k, bel, d.get("mahalleler", []))
            son = OzetSonucu(
                durum="reddedildi" if agir else ("uyarili" if hafif or mah_uyari else "tamam"),
                ozet=re.sub(r"\s+", " ", str(d.get("ozet", ""))).strip() if not agir else "",
                mahalleler=mah,
                ilce_mahalleler=ilce_mah,
                belirsiz=bool(d.get("ozet_belirsiz")),
                uyarilar=agir + hafif + mah_uyari,
                saglayici=self.saglayici.ad,  # zincirde yanıtı veren sağlayıcı
                model=self.saglayici.model,
                deneme=deneme,
            )
            if not agir and not hafif:
                break
            duzeltme = agir + hafif
            log.info("%s: özet yeniden isteniyor (%s)", k.id, "; ".join(duzeltme))
        assert son is not None
        # Yeniden istemeye rağmen kalan dolgu cümleleri kayda geçmeden atılır (hazır özet olduğu gibi kalır)
        if not self.hazir and son.ozet and denetim.dolgu_cumleleri(son.ozet):
            son.ozet = denetim.dolguyu_at(son.ozet)
            son.uyarilar.append("dolgu cümlesi özetten çıkarıldı")
        # Uzunluk sınırı yeniden istemeye rağmen aşıldıysa baştaki cümleler tutulur
        sinir = denetim.ozet_siniri(kaynak)
        if not self.hazir and son.ozet and (len(denetim.cumleler(son.ozet)) > 2 or len(son.ozet) > sinir):
            kisa = denetim.kisalt(son.ozet, en_uzun=sinir)
            # kısaltma özetteki kişi adlarını düşürecekse özet olduğu gibi kalır
            if len(denetim.eksik_kisi_adlari(kisa, kaynak)) > len(denetim.eksik_kisi_adlari(son.ozet, kaynak)):
                son.uyarilar.append("kişi adları düşmesin diye özet kısaltılmadı")
            else:
                son.ozet = kisa
                son.uyarilar.append("özet sınıra göre kısaltıldı")
        if son.durum == "uyarili" and any(u.startswith("muğlak") for u in son.uyarilar):
            son.belirsiz = True
        return son

    def uygula(self, k: Karar) -> OzetSonucu:
        """Özeti üretir ve kararın üzerine yazar (kaydetmek çağıranın işi)."""
        s = self.ozetle(k)
        bilgi = {
            "durum": s.durum, "saglayici": s.saglayici, "model": s.model, "istem_surumu": istem.ISTEM_SURUMU,
            "uretildi": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "metin_izi": metin_parmak_izi(k.metin), "uyarilar": s.uyarilar, "deneme": s.deneme,
            "kaynak_url": k.kaynak_url,
        }
        k.ozet_bilgi = bilgi
        if s.basarili:
            k.halk_ozeti = s.ozet
            k.ozet_belirsiz = s.belirsiz
            # Model metinde doğrulanmış bir liste verdiyse o esas alınır (ör. başvuru sahibinin
            # adresi gibi tesadüfen geçen mahalleler elenir). Boş liste verdiyse kalıpla
            # bulunanlar korunur: küçük modelin atlaması bir mahalleyi kaybettirmesin.
            if s.ilce_mahalleler:
                once = {(i, m) for i, ms in k.ilce_mahalleler.items() for m in ms}
                sonra = {(i, m) for i, ms in s.ilce_mahalleler.items() for m in ms}
                elenen = sorted(f"{i}/{m}" for i, m in once - sonra)
                k.ilce_mahalleler = s.ilce_mahalleler
                k.mahalleler = s.mahalleler
            elif s.mahalleler:
                elenen = sorted(set(k.mahalleler) - set(s.mahalleler))
                k.mahalleler = s.mahalleler
            else:
                elenen = []
            if elenen:
                bilgi["elenen_adaylar"] = elenen
        return s


__all__ = ["HalkOzetiMotoru", "OzetSonucu", "metin_parmak_izi"]
