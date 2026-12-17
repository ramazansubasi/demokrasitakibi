from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Iterator

from ..models import Karar


class Adaptor(ABC):
    """Bir belediyenin karar kaynağı."""

    # True ise kararlar yeniden eskiye sıralı gelir; toplayıcı havuzda zaten olan
    # kararlardan uzun bir seri görünce durabilir (günlük artımlı toplama).
    yeniden_eskiye = False
    # True ise bir kayıt (ör. aylık PDF) birçok karar içerir ve `bol` ile ayrılır.
    toplu = False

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

    # İsteğe bağlı kancalar; None ise toplayıcı varsayılanı kullanır.
    # belge_getir(url) -> bytes: belgeyi yalnızca tarayıcı oturumuyla veren kaynaklar (ör. Kartal).
    # belge_metni(veri) -> str: özel OCR ayarı gereken kaynaklar (ör. Avcılar).
    belge_getir: Callable[[str], bytes] | None = None
    belge_metni: Callable[[bytes], str] | None = None
    # tarih_duzelt(karar) -> None: metni okunmuş kararın tarihini kaynağa özgü kuralla düzeltir;
    # topla.eslestir havuzdaki eski kararlar için de çağırır (ör. Büyükçekmece PDF başlık kutusu).
    tarih_duzelt: Callable[[Karar], None] | None = None
    # İlk tam taraması birkaç geceye yayılan kaynaklar için kaldığı yer. Süre dolunca
    # toplayıcı `devam_noktasi(karar)` değerini saklar, kaynak sonuna kadar taranana dek
    # sonraki çalıştırmalarda `self.devam` olarak geri verir (ör. Çekmeköy: yıl). Böylece
    # her gece en yeni kararlardan başlayıp aynı yılları yeniden listelemekle süre dolmaz.
    devam: str | None = None

    def devam_noktasi(self, karar: Karar) -> str | None:
        return None

    def hazirla(self, karar: Karar) -> None:
        """Havuzda olmayan bir karar indirilmeden hemen önce çağrılır.

        Listede yalnızca kararın sayfası olan kaynaklar (ör. Esenler) belge adresini
        burada doldurur; böylece bilinen kararların sayfaları her gece yeniden açılmaz.
        """

    def bol(self, karar: Karar, metin: str) -> list[Karar]:
        """Belgeleri okunmuş kaydı kararlara ayırır. Varsayılan: kayıt tek karardır.

        `metin` satır sonları korunmuş ham metindir; toplu belgeler için
        alt sınıflar bunu "Karar No" başlıklarından böler (bkz. ortak.bol_kararlar).
        """
        karar.metin = metin
        return [karar]
