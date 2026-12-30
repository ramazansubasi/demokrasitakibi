"""Halk Özetlerini Anthropic Message Batches API ile toplu yazma.

Yerel model (Ollama) çalışmadığında kalan kararlar Claude API ile özetlenir.
Message Batches API normal fiyatın yarısına çalışır; istekler genellikle bir
saat içinde biter.

    demokrasitakibi api-ozet --tahmin                  # anahtar gerekmez: ilçe ilçe maliyet tahmini
    demokrasitakibi api-ozet --sirayla 1 --sinir 20    # başlanmamış en küçük ilçeden 20 karar (deneme)
    demokrasitakibi api-ozet istanbul-sultanbeyli      # bir ilçenin tamamı

Akış (Tuzla'da elle yazılan özetlerle aynı düzen):
1. İlçeler bekleyen karar sayısına göre küçükten büyüğe; ilçe içinde mahalleler
   de en az kararlıdan başlayarak sıralanır. Hiçbir mahalleyi anmayan kararlar
   "ilçe geneli" grubuna girer (site bunlara "İlçe geneli" etiketi koyar).
   İBB kararları etkilediği ilk işlenen ilçede bir kez yazılır.
2. tohum/halk-ozeti/ altında özeti olan ya da havuzda geçerli özeti olan
   kararlar atlanır.
3. Her yanıt yerel modelinkiyle aynı denetimden geçer (motor.py): uydurma
   sayı, cümle sayısı, muğlak ifade, metinde geçmeyen mahalle. Sorunlu
   yanıtlar sorunları bildirilerek ikinci bir toplu istekle yeniden yazılır.
4. Geçenler `tohum/halk-ozeti/<ilçe>-NN-<mahalle>.json` dosyalarına yazılır;
   `ice-aktar` bunları havuza yükler ve site gösterir.

Anahtar yalnızca ANTHROPIC_API_KEY ortam değişkeninden (GitHub'da depo sırrı) okunur.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..depo import Depo
from ..kayit import belediyeler
from ..metin import kucuk
from ..models import Karar
from . import istem
from .hazir import OZET_KLASORU, HazirSaglayici
from .usul import usul_temizle
from .motor import EN_AZ_METIN, HalkOzetiMotoru, OzetSonucu

log = logging.getLogger(__name__)

VARSAYILAN_MODEL = "claude-opus-5-6"
IBB = "istanbul-ibb"

# Standart fiyatlar ($ / milyon token: girdi, çıktı). Toplu istek bunun yarısı.
FIYAT = {
    "claude-opus-5-6": (4.00, 20.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}
# Önbellekten okuma girdi fiyatının bu katı (Opus/Sonnet 5.5: 0,05; diğerleri 0,1); 1 saatlik yazma 2 katı
ONBELLEK_OKUMA = {"claude-opus-5-6": 0.05, "claude-sonnet-5-6": 0.05, "claude-opus-5-5": 0.05,
                  "claude-sonnet-5-5": 0.05}

# Bir toplu isteğin sınırları: 100.000 istek ya da 256 MB
PARCA_ISTEK = 10_000
PARCA_BAYT = 180 * 1024 * 1024

# Tuzla kararlarından örnekler (konu → özet), yazım kılavuzunun güncel kurallarıyla
ORNEKLER = [
    ("Tuzla İlçesi, Aydınlı 4276 ve 4277 Parsellere ilişkin 1/1000 ölçekli Uygulama İmar Planı Değişikliği teklifi hk.",
     "Aydınlı Mahallesi'nde konut alanındaki 4276 ve 4277 parseller otopark alanına alındı; burada konut yerine "
     "otopark yapılabilecek.",
     [{"ilce": "Tuzla", "mahalle": "Aydınlı"}]),
    ("Tuzla İlçesi Aks Değişiklikleri Hk.",
     "Postane Mahallesi'nde Bayındır, Ağah ve Haber sokakları adres sisteminden kaldırıldı; 6 sokağın bir kısmı "
     "kaldırıldı, 2 yolun haritadaki çizgisi gerçek duruma göre düzeltildi.",
     [{"ilce": "Tuzla", "mahalle": "Postane"}]),
    ("Tuzla İlçesi, Aydınlı Mahallesi, 8-9 pafta, NİP-11669,1 Plan İşlem Numaralı 4496-4498-4499-4500-4501 parsellere "
     "ilişkin 1/5000 ölçekli Nazım İmar Planı değişikliği teklifi.",
     "Aydınlı Mahallesi'nde 4496, 4498, 4499, 4500 ve 4501 parsellerin küçük sanayi alanından ticaret, park, ibadet "
     "ve kamu hizmet alanına çevrilmesi onaylanmadı; parseller küçük sanayi alanı olarak kalıyor.",
     [{"ilce": "Tuzla", "mahalle": "Aydınlı"}]),
    ("Mülkiyeti Belediyemize Ait 3 Adet Taşınmazın Belediyemizin ve Tuz-Yap İnşaat Yatırım ve Pazarlama A.Ş.'nin "
     "Vergi Borcuna Mahsuben Maliye Hazinesine Devir Edilmesi/Satılması",
     "Belediyenin okul ve sağlık tesisi alanındaki toplam 11.421,14 m²'lik 3 arsası, belediyenin ve Tuz-Yap A.Ş.'nin "
     "vergi borcuna karşılık 145.222.317,50 ₺ bedelle Hazine'ye devredilecek (oy çokluğuyla).",
     []),
    ("Cadde, Sokak İsimlendirmeleri.",
     "Yeni yollara ad verildi: Aydınlı'da Fazlı Sokağı, İstasyon'da Bulancak ve Kırdemir sokakları, Mescit'te "
     "Ulugüney Sokağı, Tepeören'de Birtan, Bilek ve Nihal sokakları.",
     [{"ilce": "Tuzla", "mahalle": "Aydınlı"}, {"ilce": "Tuzla", "mahalle": "İstasyon"},
      {"ilce": "Tuzla", "mahalle": "Mescit"}, {"ilce": "Tuzla", "mahalle": "Tepeören"}]),
    ("Ek Ödenek",
     "Gelirler beklenenden fazla geldiği için 2023 bütçesine toplam 1.230.360.000,00 TL ek ödenek eklendi.",
     []),
    ("İsim Değişikliği",
     "Şifa Çay Evi'nin adı \"Tuzla Mekan Şifa\" oldu.",
     [{"ilce": "Tuzla", "mahalle": "Şifa"}]),
    ("Çevre, Sağlık ve Ulaşım Komisyonu Üye Seçimi",
     "Çevre, Sağlık ve Ulaşım Komisyonu'na İbrahim Nazmi İş, Mustafa Gedikoğlu, Erdal Yasin Tüysüz, Ekin Gökmen ve "
     "Musa Avyüzen seçildi.",
     []),
]

EK_KURALLAR = """

EK KURALLAR (denetimden geçmek için)
- Özetteki her rakam karar metninde aynen geçmeli. Metinde yazmayan bir sayıyı (ör. "5 yol", "3 parsel") kendin sayıp yazma; sayıyı vermeden anlat.
- "Dr.", "Av.", "vb." gibi noktalı kısaltmalar kullanma; cümle sonu sanılıyor.
- "muhtelif", "bazı yerler", "çeşitli", "ilgili alan" gibi muğlak sözler yazma.
- Kararın konusunda ya da sonucunda adı geçen kişileri (seçilen üyeler, yetki verilen başkan, adına yer verilen kişi, başvuran ya da teklif veren kişi) ad ve soyadıyla yaz. Katılımcı listesindeki ve imzalardaki adları yazma.
- Özel kişilerin sağlık durumunu, hastalığını, engelini, ev adresini (sokak ve kapı no), doğum bilgisini, anne ya da baba adını ve kimlik ya da telefon numarasını yazma. Yardım kararlarında mahalle yeter. Kadın sığınma evinin adresini yazma.
- Sonuç meclisin son karar cümlesidir. Komisyon raporu "... şeklinde", "... tarzında" ya da "... suretiyle" değiştirilerek oylandıysa rapordakini değil, değişmiş halini yaz. Kabul edilen rapor konunun sonra görüşülmesini ya da uygun olmadığını söylüyorsa bunu yaz.
- Toplantıyı yöneten başkanı, divan ve kâtip üyeleri, imza atanları, kabul ya da ret oyu verenleri ve yalnız raporu yazan komisyon üyelerini ad ad yazma; adları verilen listede geçse bile.
- Halka "sen" diye hitap edebilirsin ("Mahallendeki …", "Riskli bir binada oturuyorsan …").

ÖRNEKLER (Konu → beklenen yanıt)"""


def sistem_istemi() -> str:
    parca = [istem.SISTEM, EK_KURALLAR]
    for konu, ozet, mah in ORNEKLER:
        parca.append(f"\nKonu: {konu}\nYanıt: " + json.dumps(
            {"ozet": ozet, "mahalleler": mah, "ozet_belirsiz": False}, ensure_ascii=False))
    return "\n".join(parca)


def cikti_semasi() -> dict:
    """Yapılandırılmış çıktı için şema (her nesnede additionalProperties: false gerekir)."""
    s = copy.deepcopy(istem.SEMA)
    s["additionalProperties"] = False
    s["properties"]["mahalleler"]["items"]["additionalProperties"] = False
    return s


# -- seçim ---------------------------------------------------------------------
def slug(s: str) -> str:
    from ..site import slug as _slug
    return _slug(s)


def tohumdaki_kimlikler(klasor: Path = OZET_KLASORU) -> set[str]:
    from .hazir import _oku
    return {r["id"] for y in sorted(Path(klasor).glob("*.json*")) for r in _oku(y).get("kararlar", [])}


def ilce_kodlari(il: str | None = None) -> list[str]:
    """İlin (verilmezse bütün illerin) ilçe belediyelerinin kodları."""
    return [k for k, b in belediyeler().items() if (il is None or b.get("il") == il) and b.get("tur") == "ilçe"]


def buyuksehirler() -> list[str]:
    return [k for k, b in belediyeler().items() if b.get("tur") == "büyükşehir"]


@dataclass
class IlceIsi:
    """Bir ilçenin özetlenecek kararları, yazılacağı gruplara (dosyalara) ayrılmış halde."""

    kod: str
    gruplar: list[tuple[str, list[str]]] = field(default_factory=list)   # (mahalle | "İlçe geneli", kimlikler)

    @property
    def kimlikler(self) -> list[str]:
        return [k for _, ks in self.gruplar for k in ks]


def _ozetlenmis(depo: Depo) -> set[str]:
    return {r[0] for r in depo.db.execute("SELECT karar_id FROM halk_ozeti WHERE durum IN ('tamam', 'uyarili')")}


def _metinli(depo: Depo, kosul: str, arg: tuple) -> list[str]:
    return [r[0] for r in depo.db.execute(
        f"SELECT id FROM karar WHERE {kosul} AND length(COALESCE(konu, '') || COALESCE(metin, '')) >= ? "
        "ORDER BY tarih DESC, id", (*arg, EN_AZ_METIN))]


def ilce_isi(depo: Depo, kod: str, atla: set[str], sinir: int | None = None, kapsam: str = "hepsi") -> IlceIsi:
    """İlçenin bekleyen kararları: mahalleler az karardan çoğa, en sonda ilçe geneli.

    `kod` büyükşehir ise (istanbul-ibb, ankara-abb): hiçbir ilçe mahallesiyle eşleşmeyen kararları.
    `kapsam`: "mahalle" yalnız mahalleye bağlı kararlar, "genel" yalnız ilçe geneli (ve ilçesiz İBB), "hepsi".
    """
    if kod in buyuksehirler() and kapsam == "mahalle":
        return IlceIsi(kod)
    if kod in buyuksehirler():
        eslesen = {r[0] for r in depo.db.execute("SELECT DISTINCT karar_id FROM karar_mahalle")}
        ids = [i for i in _metinli(depo, "belediye = ?", (kod,)) if i not in eslesen and i not in atla]
        is_ = IlceIsi(kod)
        if sinir:
            ids = ids[:sinir]
        for n in range(0, len(ids), 1000):
            is_.gruplar.append((f"{belediyeler()[kod].get('kisa') or 'Büyükşehir'} genel", ids[n:n + 1000]))
        return is_
    mah: dict[str, list[str]] = {}
    for kid, m in depo.db.execute("SELECT karar_id, mahalle FROM karar_mahalle WHERE belediye = ?", (kod,)):
        mah.setdefault(kid, []).append(m)
    sira = [i for i in _metinli(depo, "(belediye = ? OR id IN (SELECT karar_id FROM karar_mahalle WHERE belediye = ?))",
                                (kod, kod)) if i not in atla]
    say: dict[str, int] = {}
    for i in sira:
        for m in mah.get(i, []):
            say[m] = say.get(m, 0) + 1
    mahalle_sirasi = sorted(say, key=lambda m: (say[m], kucuk(m)))
    yer = {m: n for n, m in enumerate(mahalle_sirasi)}
    gruplar: dict[str, list[str]] = {m: [] for m in mahalle_sirasi}
    genel: list[str] = []
    for i in sira:
        ms = mah.get(i)
        if ms:
            gruplar[min(ms, key=lambda m: yer[m])].append(i)
        elif i.startswith(kod + ":"):  # mahallesiz İBB kararı bu ilçeye ait değil
            genel.append(i)
    is_ = IlceIsi(kod, ([(m, ks) for m, ks in gruplar.items() if ks] if kapsam != "genel" else [])
                  + ([("İlçe geneli", genel)] if genel and kapsam != "mahalle" else []))
    if sinir:
        kalan, kirpik = sinir, []
        for ad, ks in is_.gruplar:
            if kalan <= 0:
                break
            kirpik.append((ad, ks[:kalan]))
            kalan -= len(ks[:kalan])
        is_.gruplar = kirpik
    return is_


def ilce_sirasi(depo: Depo, atla: set[str], baslanmamis: bool = True, kapsam: str = "hepsi"
                ) -> list[tuple[str, int]]:
    """(ilçe kodu, bekleyen karar sayısı) az bekleyenden çoğa; büyükşehirlerin ilçesiz kararları en sonda."""
    dosyali = {p.name.split("-")[0] + "-" + p.name.split("-")[1] for p in OZET_KLASORU.glob("*.json*")}
    sonuc = []
    for kod in ilce_kodlari():
        if baslanmamis and kod in dosyali:
            continue
        n = len(ilce_isi(depo, kod, atla, kapsam=kapsam).kimlikler)
        if n:
            sonuc.append((kod, n))
    sonuc.sort(key=lambda x: (x[1], x[0]))
    for kod in buyuksehirler():
        n = len(ilce_isi(depo, kod, atla, kapsam=kapsam).kimlikler)
        if n and not (baslanmamis and kod in dosyali):
            sonuc.append((kod, n))
    return sonuc


# -- istekler ------------------------------------------------------------------
def ozel_kimlik(karar_id: str) -> str:
    return karar_id.replace(":", "__")


def karar_kimligi(ozel: str) -> str:
    return ozel.replace("__", ":", 1)


def kullanici_istemi(k: Karar, duzeltme: list[str] | None = None) -> str:
    from ..kayit import mahalleler
    bel = belediyeler().get(k.belediye, {"ad": k.belediye})
    if k.ilce_mahalleler:
        bel_ad = {kod: b.get("ilce") or kod for kod, b in belediyeler().items()}
        aday = [f"{bel_ad.get(kod, kod)}/{m}" for kod, ms in k.ilce_mahalleler.items() for m in ms]
    else:
        aday = list(k.mahalleler)
    kaynak = "\n".join(x for x in (k.konu, k.metin) if x)
    return istem.kullanici_istemi(k, k.metin or kaynak, bel.get("ad", k.belediye), aday, mahalleler(k.belediye),
                                  duzeltme)


def istek(k: Karar, model: str, efor: str, duzeltme: list[str] | None = None) -> dict:
    return {
        "custom_id": ozel_kimlik(k.id),
        "params": {
            "model": model,
            "max_tokens": 8000,
            "system": [{"type": "text", "text": sistem_istemi(), "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
            "messages": [{"role": "user", "content": kullanici_istemi(k, duzeltme)}],
            "output_config": {"effort": efor, "format": {"type": "json_schema", "schema": cikti_semasi()}},
        },
    }


def denetle(k: Karar, ham: str, model: str) -> OzetSonucu:
    """Yanıtı yerel modelin yanıtıyla aynı denetimden geçirir (karara dokunmaz)."""
    s = HazirSaglayici("anthropic", model)
    s.yanit = ham
    return HalkOzetiMotoru(s, en_fazla_deneme=1).ozetle(copy.deepcopy(k))


def duzeltilecekler(s: OzetSonucu) -> list[str]:
    """Yeniden yazdırmayı gerektiren sorunlar.

    Mahalle uyarıları ve "adı geçen kişiler özette yok" tek başına gerektirmez: istemdeki listeye rağmen
    yazılmayan adlar çoğunlukla imza, kâtip ve toplantı başkanıdır; ısrar edilince özete giriyorlar."""
    if s.durum not in ("reddedildi", "uyarili"):
        return [] if s.basarili else list(s.uyarilar)
    return [u for u in s.uyarilar if not u.startswith(("metinde bulunmayan mahalle", "ilçesi doğrulanamayan",
                                                       "karar metninde adı geçen kişiler özette yok"))]


def kayit(k: Karar, s: OzetSonucu) -> dict:
    """tohum/halk-ozeti/ dosyasındaki biçim; mahalleler yalnız doğrulanmış olanlar."""
    bel = belediyeler()
    if s.ilce_mahalleler:
        mah = [{"ilce": bel.get(kod, {}).get("ilce") or kod, "mahalle": m}
               for kod, ms in s.ilce_mahalleler.items() for m in ms]
    else:
        ilce = bel.get(k.belediye, {}).get("ilce") or ""
        mah = [{"ilce": ilce, "mahalle": m} for m in s.mahalleler]
    return {"id": k.id, "ozet": usul_temizle(s.ozet), "mahalleler": mah, "ozet_belirsiz": bool(s.belirsiz)}


# -- maliyet -------------------------------------------------------------------
@dataclass
class Kullanim:
    girdi: int = 0
    onbellek_yazma: int = 0
    onbellek_okuma: int = 0
    cikti: int = 0

    def ekle(self, u) -> None:
        self.girdi += getattr(u, "input_tokens", 0) or 0
        self.onbellek_yazma += getattr(u, "cache_creation_input_tokens", 0) or 0
        self.onbellek_okuma += getattr(u, "cache_read_input_tokens", 0) or 0
        self.cikti += getattr(u, "output_tokens", 0) or 0

    def dolar(self, model: str, toplu: bool = True) -> float:
        g, c = FIYAT.get(model, FIYAT[VARSAYILAN_MODEL])
        oran = 0.5 if toplu else 1.0
        okuma = ONBELLEK_OKUMA.get(model, 0.1)
        return oran * (self.girdi * g + self.onbellek_yazma * g * 2 + self.onbellek_okuma * g * okuma
                       + self.cikti * c) / 1e6


# Sultanbeyli denemesinde (10.12.2026, Opus 5.5) ölçülen: Türkçe karar metninde ~1,7 karakter = 1 token,
# karar başına ~390 çıktı tokenı (düşünme dahil)
KARAKTER_TOKEN = 1.7


def tahmin(depo: Depo, kodlar: list[tuple[str, int]], atla: set[str], kapsam: str = "hepsi") -> list[dict]:
    """Anahtarsız maliyet tahmini (oranlar gerçek bir denemeden)."""
    sistem_tok = len(sistem_istemi()) / KARAKTER_TOKEN
    satirlar = []
    for kod, _ in kodlar:
        ids = ilce_isi(depo, kod, atla, kapsam=kapsam).kimlikler
        atla |= set(ids)
        girdi = 0.0
        for kid in ids:
            k = depo.getir(kid)
            girdi += len(kullanici_istemi(k)) / KARAKTER_TOKEN
        satirlar.append({"ilce": kod, "karar": len(ids), "girdi_token": int(girdi)})
    toplam_karar = sum(s["karar"] for s in satirlar)
    for model, cikti_tok in ((m, 400) for m in FIYAT):
        for s in satirlar:
            u = Kullanim(girdi=int(s["girdi_token"]), onbellek_okuma=int(sistem_tok * s["karar"]),
                         cikti=cikti_tok * s["karar"])
            s[model] = round(u.dolar(model) * 1.05, 2)  # %5 yeniden yazma payı
    satirlar.append({"ilce": "TOPLAM", "karar": toplam_karar,
                     "girdi_token": sum(s["girdi_token"] for s in satirlar),
                     **{m: round(sum(s[m] for s in satirlar), 2) for m in FIYAT}})
    return satirlar


def is_tahmini(depo: Depo, kimlikler: list[str], model: str) -> float:
    """Seçilen kararların tahmini ücreti ($): bütçe sınırı istek gönderilmeden bununla denetlenir."""
    girdi = sum(len(kullanici_istemi(k)) for i in kimlikler if (k := depo.getir(i)) is not None) / KARAKTER_TOKEN
    n = len(kimlikler)
    u = Kullanim(girdi=int(girdi), onbellek_okuma=int(len(sistem_istemi()) / KARAKTER_TOKEN * n), cikti=400 * n)
    return u.dolar(model) * 1.05


# -- toplu çalıştırma ----------------------------------------------------------
class TopluOzetleyici:
    def __init__(self, istemci, model: str = VARSAYILAN_MODEL, efor: str = "low", bekleme: float = 60,
                 bitis: float | None = None):
        self.c = istemci
        self.model = model
        self.efor = efor
        self.bekleme = bekleme
        self.bitis = bitis
        self.kullanim = Kullanim()
        self.isitma = Kullanim()
        self.toplu_kimlikler: list[str] = []

    def _gonder(self, istekler: list[dict]) -> list[str]:
        kimlikler, parca, boyut = [], [], 0
        for i in istekler:
            b = len(json.dumps(i, ensure_ascii=False).encode("utf-8"))
            if parca and (len(parca) >= PARCA_ISTEK or boyut + b > PARCA_BAYT):
                kimlikler.append(self.c.messages.batches.create(requests=parca).id)
                parca, boyut = [], 0
            parca.append(i)
            boyut += b
        if parca:
            kimlikler.append(self.c.messages.batches.create(requests=parca).id)
        self.toplu_kimlikler += kimlikler
        log.info("toplu istek gönderildi: %s (%d istek)", ", ".join(kimlikler), len(istekler))
        return kimlikler

    def isit(self, k: Karar) -> None:
        """Ortak sistem istemini önbelleğe yazar: toplu istekler aynı anda başlayınca her biri ayrı yazıp
        2 kat ücret ödemesin. Gerçek isteğin aynısı tek başına gönderilir, yanıtı kullanılmaz."""
        m = self.c.messages.create(**istek(k, self.model, self.efor)["params"])
        self.isitma.ekle(m.usage)

    def _bekle(self, kimlikler: list[str]) -> None:
        kalan = list(kimlikler)
        while kalan:
            for kid in list(kalan):
                b = self.c.messages.batches.retrieve(kid)
                if b.processing_status == "ended":
                    kalan.remove(kid)
                else:
                    log.info("%s: %s (işleniyor %s, biten %s)", kid, b.processing_status,
                             b.request_counts.processing, b.request_counts.succeeded)
            if not kalan:
                return
            if self.bitis is not None and time.monotonic() > self.bitis:
                raise TimeoutError("toplu istekler süre içinde bitmedi: " + ", ".join(kalan)
                                   + " (sonuçlar 29 gün saklanır; --devam ile toplanabilir)")
            time.sleep(self.bekleme)

    def _sonuclar(self, kimlikler: list[str]) -> dict[str, str | None]:
        """custom_id → yanıt metni (JSON); hata, iptal ya da ret için None."""
        out: dict[str, str | None] = {}
        for kid in kimlikler:
            for r in self.c.messages.batches.results(kid):
                if r.result.type != "succeeded":
                    log.warning("%s: %s", r.custom_id, r.result.type)
                    out[r.custom_id] = None
                    continue
                m = r.result.message
                self.kullanim.ekle(m.usage)
                if m.stop_reason in ("refusal", "max_tokens", "schema_enforcement_failed"):
                    log.warning("%s: yanıt tamamlanmadı (%s)", r.custom_id, m.stop_reason)
                    out[r.custom_id] = None
                    continue
                out[r.custom_id] = "".join(b.text for b in m.content if b.type == "text")
        return out

    def calistir(self, depo: Depo, kimlikler: list[str], devam: list[str] | None = None,
                 tur: int = 2) -> dict[str, tuple[Karar, OzetSonucu]]:
        """Kararları özetler; karar kimliği → (karar, en iyi sonuç)."""
        kararlar = {kid: k for kid in kimlikler if (k := depo.getir(kid)) is not None}
        en_iyi: dict[str, tuple[Karar, OzetSonucu]] = {}
        bekleyen: dict[str, list[str] | None] = {kid: None for kid in kararlar}  # kimlik → düzeltme notları
        for n in range(tur):
            if not bekleyen:
                break
            if n == 0 and devam:
                toplu = devam
                self.toplu_kimlikler += devam
            else:
                istekler = [istek(kararlar[kid], self.model, self.efor, d) for kid, d in bekleyen.items()]
                try:
                    toplu = self._gonder(istekler)
                except Exception as e:  # ör. bakiye bitti
                    if n == 0:
                        raise
                    log.error("düzeltme turu gönderilemedi, ilk turun özetleri yazılıyor (%d karar düzeltilemedi): %s",
                              len(istekler), e)
                    break
            try:
                self._bekle(toplu)
            except TimeoutError as e:
                if n == 0:
                    raise
                log.error("düzeltme turu bitmedi, ilk turun özetleri yazılıyor: %s", e)
                break
            yanitlar = self._sonuclar(toplu)
            sonraki: dict[str, list[str] | None] = {}
            for ozel, ham in yanitlar.items():
                kid = karar_kimligi(ozel)
                if kid not in kararlar:
                    if n == 0 and devam:  # önceki çalıştırmanın kararı: havuzdan yüklenir
                        k = depo.getir(kid)
                        if k is None:
                            continue
                        kararlar[kid] = k
                    else:
                        continue
                k = kararlar[kid]
                if ham is None:
                    sonraki[kid] = None
                    continue
                s = denetle(k, ham, self.model)
                onceki = en_iyi.get(kid)
                if s.basarili and (onceki is None or not onceki[1].basarili or onceki[1].durum == "uyarili"):
                    en_iyi[kid] = (k, s)
                elif onceki is None:
                    en_iyi[kid] = (k, s)
                if not s.basarili or duzeltilecekler(s):
                    sonraki[kid] = duzeltilecekler(s) or None
            bekleyen = sonraki
        return en_iyi


def dosyalari_yaz(isler: list[IlceIsi], sonuclar: dict[str, tuple[Karar, OzetSonucu]], model: str,
                  klasor: Path = OZET_KLASORU) -> list[Path]:
    """Başarılı özetleri ilçe/mahalle sırasıyla tohum dosyalarına yazar (var olanların numarasından devam)."""
    klasor.mkdir(parents=True, exist_ok=True)
    yazilan = []
    for is_ in isler:
        var = [int(m.group(1)) for p in klasor.glob(f"{is_.kod}-*.json*")
               if (m := re.match(re.escape(is_.kod) + r"-(\d+)-", p.name))]
        no = max(var, default=0)
        for ad, ks in is_.gruplar:
            satir = [kayit(*sonuclar[k]) for k in ks if k in sonuclar and sonuclar[k][1].basarili]
            if not satir:
                continue
            no += 1
            yol = klasor / f"{is_.kod}-{no:02d}-{slug(ad)}.json"
            veri = {"saglayici": "anthropic", "model": model, "kararlar": satir}
            yol.write_text(json.dumps(veri, ensure_ascii=False, indent=1) + "\n", "utf-8")
            yazilan.append(yol)
    return yazilan
