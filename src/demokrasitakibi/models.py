"""Tüm belediyeler için ortak karar şeması.

Her adaptör kendi kaynağını bu şemaya çevirir; sonraki adımlar (mahalle
eşleştirme, Halk Özeti) yalnızca bu şemayı bilir.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib


@dataclass
class Belge:
    """Karara ekli bir dosya (çoğunlukla PDF)."""

    url: str
    dosya_adi: str = ""


@dataclass
class Karar:
    belediye: str               # kayıt defterindeki kısa ad, ör. "istanbul-tuzla"
    kaynak_id: str              # kaynağın kendi kimliği (API id'si, URL vb.)
    baslik: str = ""
    tarih: str | None = None    # YYYY-AA-GG
    karar_no: int | None = None
    konu: str = ""
    kaynak_url: str = ""        # kararın yayınlandığı sayfa
    belgeler: list[Belge] = field(default_factory=list)
    metin: str = ""             # belgelerden çıkarılan tam metin
    # İlçe belediyesi kararlarında "Aydınlı"; büyükşehir kararlarında "Fatih/Karagümrük"
    mahalleler: list[str] = field(default_factory=list)
    # Büyükşehir kararları için: ilçe belediye kodu → mahalleler (ör. {"istanbul-kadikoy": ["Moda"]})
    ilce_mahalleler: dict[str, list[str]] = field(default_factory=dict)
    halk_ozeti: str = ""
    ozet_belirsiz: bool = False  # metinde somut yer adı yoktu; özet genel kaldı
    ozet_bilgi: dict = field(default_factory=dict)  # model, istem sürümü, tarih, uyarılar (ozet/motor.py)
    ham: dict = field(default_factory=dict)  # kaynağın döndürdüğü özgün kayıt

    @property
    def id(self) -> str:
        """Belediyeler arasında benzersiz, kararlı kimlik."""
        h = hashlib.sha1(self.kaynak_id.encode("utf-8")).hexdigest()[:12]
        return f"{self.belediye}:{h}"

    def mahalle_satirlari(self) -> list[tuple[str, str, str]]:
        """karar_mahalle tablosu için (karar_id, belediye, mahalle) satırları.

        Büyükşehir kararında belediye sütunu mahallenin bağlı olduğu ilçe kodudur,
        böylece bir mahallenin sayfası hem ilçe hem büyükşehir kararlarını bulur.
        """
        if self.ilce_mahalleler:
            return [(self.id, ilce, m) for ilce, ms in self.ilce_mahalleler.items() for m in ms]
        return [(self.id, self.belediye, m) for m in self.mahalleler]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Karar":
        d = {k: v for k, v in d.items() if k != "id"}
        d["belgeler"] = [Belge(**b) for b in d.get("belgeler", [])]
        return cls(**d)
