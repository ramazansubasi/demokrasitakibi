"""Hazır karar dosyalarını (tohum) havuza aktarma.

    python -m demokrasitakibi ice-aktar                 # tohum/ klasöründeki bütün dosyalar
    python -m demokrasitakibi ice-aktar tohum/istanbul-tuzla.json.gz

Dosya adı belediye kodudur (`istanbul-tuzla.json.gz`); içerik `Karar` alanlarını
taşıyan kayıtların listesidir. `kaynak_id` adaptörün kullandığıyla aynı olmalı
(Tuzla'da API kaydının kimliği); böylece adaptör aynı kararı sonradan bulduğunda
yinelenmez, yalnızca tohumda olmayan yeni kararları ekler.

İlk tohum: önceki demokrasitakip (yalnızca Tuzla) projesinde toplanan 634 Tuzla
kararı (Nisan 2021 – Ekim 2026; ikisi bugünkü sitede olmayan, Wayback arşivinden
alınmış kararlar). Sonradan eklenenler: bugünkü sitede olmayan 140 eski karar
(Ekim 2006 – Eylül 2020), belediyenin eski sitesinin Wayback Machine kopyalarından
(`kaynak_id` = `wayback-<yıl>-<karar no>`).

Çekmeköy (`istanbul-cekmekoy.json.gz`): Saysis portalındaki 2010–2013 meclis kararları
(1.106 karar, PDF metinleriyle; `kaynak_id` = `<yıl>/<karar no>`, adaptörünkiyle aynı).
Gece işi bu yıllara ulaşamadan kaynağa ayrılan süreyi dolduruyordu.

Silivri (`istanbul-silivri.json.gz`): e-Devlet karar sorgulamasındaki 2021–2026 meclis
kararları (855 karar, tam metinle; `kaynak_id` = `<oturum tarihi>/<karar no>`, adaptörünkiyle
aynı). e-Devlet karar başına ~8 sn sürdüğü için ilk tarama 17.12.2026'da tek oturumla yapıldı.
16/10/2026, 17/10/2025 ve 13/05/2022 oturumlarının listesi e-Devlet'te açılmıyor ("FAILED").

Gaziosmanpaşa (`istanbul-gaziosmanpasa.json.gz`): belediye karar listesi yayımlamıyor; sitesindeki
tek karar belgesi (2026/9) ile plan askı ilanları ve duyurularda numarasıyla geçen 4 karar
(`kaynak_id` = `<yıl>/<karar no>`; metin, `ham.kaynak`ta yazan belgenin metnidir).

Esenyurt (`istanbul-esenyurt.json.gz`): karar formu yalnızca Kasım 2026'dan sonrasını gösteriyor. Belediyenin
müdürlük sayfalarında, faaliyet raporlarında ve yeni kararlarında tarihi ve numarasıyla geçen 17 eski karar
(2007 – Nisan 2026; `kaynak_id` = `alinti-<yıl>-<karar no>`; metin kararın kendisi değil, onu anan metindir,
belgenin adı `ham.kaynak`ta).

Bayrampaşa (`istanbul-bayrampasa.json.gz`): "Meclis Karar Özetleri" sayfasındaki 187 Word belgesinin
tamamı, 2017 – Aralık 2026 (1.064 karar; `kaynak_id` = `<belge adresi>#<karar no>`, adaptörünkiyle aynı).
Site runner'daki otomatik tarayıcıya veri vermediği için 21.12.2026'da normal tarayıcıda okundu.

Aralık 2026 eksik karar taraması (kaynak listesi havuzla karşılaştırıldı):
- Kartal: 2009–2015'in 1.005 kararı; belgeleri PDF değil Word/RTF/HTM olduğundan okunamıyordu.
- Ataşehir: 2018–2023'ün 364 kararı; listede açılmayan (404) tek bir sayfa her gece toplamayı durduruyordu.
- Adalar: 2006–2017 yıl sayfaları "Karar No : 12" (yılsız) yazımı yüzünden bölünemiyordu; 939 karar,
  bölünmemiş 11 yıl kaydı `kaldir` ile siliniyor.
- Ümraniye: 2007–2017 birleşim PDF'leri "Sayfa: 1/2 09/08/2012 2012/88" başlığından bölündü; 1.892 karar,
  326 bölünmemiş kayıt `kaldir` ile siliniyor.
- Küçükçekmece: 2017'nin özet tabloları PDF'te değil ay sayfasında; 114 karar.
- Kadıköy (859, 2019–2026), Beylikdüzü (88), Maltepe (18): CityPlus listesi yavaş yüklenince erken
  bitiyor, büyük karar formları da JSON hatasıyla sessizce atlanıyordu.

22.12.2026'da özetsiz kalan kararlar elden geçti: Şişli'nin 2025 "Meclis Sıfatlı Encümen" listeleri karar
karar ayrıldı, Sultanbeyli'nin Temmuz 2026'da bir satır kaymış 13 kararı PDF'ten düzeltildi; Arnavutköy'ün
27 belgesi kaynakta da boş olduğundan metin yerine karar konusu yazıldı.

Arnavutköy (`istanbul-arnavutkoy.json.gz`): aynı gün 2010'un 1–103 numaralı kararları ile 2012, 2013, 2016,
2017 ve 2020 eklendi (724 karar; tarih, karar metnindeki oturum tarihidir). Belediyenin listesinde 2008 ve 2009
için kayıt yok. Belediyenin listesindeki tarih (büyük olasılıkla saat dilimi yüzünden) çoğu kararda bir gün erken geliyordu; önceki
kayıtlardan 2.139'unun tarihi karar metnindeki oturum tarihine (yoksa "Karar Tarihi" alanına) göre düzeltildi.
Belgesi boş 27 kararın tarihi doğrulanamadığı için listedeki gibi duruyor.

23.12.2026, kaynağın başka kararın metnini koyduğu kararlar: İBB'nin sitesinde (2010-2022) bazı kararların altında
çoğunlukla bir önceki kararın metni duruyor (başlık doğru, metin yanlış); Çatalca (2014-2016), Büyükçekmece ve
Fatih'te de aynı belge birkaç karara bağlanmış. İçeriği başka bir kararda anlatılan 7 İBB kararının metnine o anlatım,
ötekilere yalnızca konusu ve metnin yayımlanmadığı yazıldı. Çatalca'da karar no yanlış belgeden okunduğundan silindi.
İki kayıtta (İBB 2016/1638, Çatalca 2015/48) yanlış olan başlıktı. İBB 2013/1409'un altındaki Gaziosmanpaşa metni
ayrı kayıt oldu (`18442-metin`; karar no bilinmiyor).

Ankara (`ankara-*.json.gz`): 24.12.2026'da kaynakların tamamı tarandı. Kayıt defterinde `tohum_tam` olan belediyede
tohumdaki toplu belgeler (`ham.toplu_kaynak`) işlenmiş, kaynak da sonuna kadar taranmış sayılır; gece işi binlerce
taranmış sayfayı yeniden okumadan yalnız yeni belgeleri alır.

24.12.2026, birbirine karışan özet tablosu satırları: Küçükçekmece'de (2014-2026) ve Şişli'de (2026/16-17) tarihi
bozuk ya da konusu tarihle başlayan satırlar bir önceki kararın metnine eklenmişti; 37 karar ayrı kayıt oldu, önceki
kararların metni düzeltildi. Küçükçekmece 2024'te kaynak iki karara da 55 numarasını vermiş; ikincisi `#55-2`.
Bahçelievler (`istanbul-bahcelievler.json.gz`): karar özeti PDF'lerinin metin katmanı bozuk olduğundan kararlar
karışıyor, bir kısmı hiç görünmüyordu. Şubat 2025 – Kasım 2026 belgeleri (Şubat 2025 görüntü, Aralık 2025 ayrı sayfada)
sayfa görüntüsünden okundu: 143 karar, bunların 99'u yeni; karışık 8 kayıt `kaldir` ile siliniyor. 2026/47
ve 2025/6 numaralı kararlar yayımlanan belgelerin hiçbirinde yok.

Bir kayıtta `"duzeltme": true` varsa ve havuzdaki metin/karar no farklıysa,
havuzdaki kayıt tohumdakiyle değiştirilir (sitedeki yanlış PDF gibi durumlar için). Metin aynı, yalnız
başlık ya da konu farklıysa ikisi güncellenir, Halk Özeti'ne dokunulmaz.
`"tarih_duzeltme": true` olan kayıtta yalnızca tarih ve başlık havuza yazılır; metin ve Halk Özeti'ne dokunulmaz.
`"kaldir": true` olan kayıt havuzdan silinir: metni okunamadığı için bölünemeyen toplu
belgeler (ör. taranmış aylık karar PDF'i) sonradan OCR ile bölününce, belgenin metinsiz
tek kaydı yerine karar karar kayıtlar gelir.

25.12.2026, Ankara ve İstanbul'da kişilerin özel bilgileri: yardım, engelli, taziye, bilirkişi ve itiraz kararlarının metninde
geçen sağlık durumu, ev adresi (mahalle adı kalır) ve baba adları silindi; değişen kayıtlar `duzeltme` işaretli.

İzmir (`izmir-*.json.gz`): 25-26.12.2026'da kaynakların tamamı tarandı (`tohum_tam`); aynı özel bilgiler metinden önceden
çıkarıldı. Metni olmayan `kaldir` kayıtları, içindeki kararların hepsi başka belgeden alınmış ya da kaynaktan silinmiş
belgelerdir; gece işi onları yeniden istemez. Tohumu yeniden üretirken metinleri kaynaktaki hâliyle ezmeyin.
"""
from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path

from .adapters.ortak import konu_cikar
from .depo import Depo
from .kayit import belediyeler
from .metin import bosluk, karar_no_bul, konu_bul, norm, tarih_bul
from .models import Belge, Karar
from .tckn import karari_temizle, tc_temizle
from .topla import _mahalle_kaynagi, mahalleleri_ata

log = logging.getLogger(__name__)

TOHUM_KLASORU = Path("tohum")


def _oku(yol: Path) -> list[dict]:
    acici = gzip.open if yol.suffix == ".gz" else open
    with acici(yol, "rt", encoding="utf-8") as f:
        return json.load(f)


def tohumlari_temizle(klasor: Path = TOHUM_KLASORU) -> list[Path]:
    """Tohum dosyalarındaki T.C. kimlik ve cep telefonu numaralarını siler; değişen dosyaları döndürür."""
    degisen = []
    for yol in sorted(klasor.glob("**/*.json*")):
        ham = gzip.decompress(yol.read_bytes()) if yol.suffix == ".gz" else yol.read_bytes()
        veri = json.loads(ham)
        yeni = tc_temizle(veri)
        if yeni == veri:
            continue
        cikti = json.dumps(yeni, ensure_ascii=False, indent=None if yol.suffix == ".gz" else 1).encode()
        yol.write_bytes(gzip.compress(cikti, 9, mtime=0) if yol.suffix == ".gz" else cikti)
        degisen.append(yol)
    return degisen


def belediye_kodu(yol: Path) -> str:
    return yol.name.split(".", 1)[0]


def ice_aktar(depo: Depo, yol: str | Path) -> dict:
    """Bir tohum dosyasını havuza ekler; havuzda zaten olan kararlara dokunmaz."""
    yol = Path(yol)
    kod = belediye_kodu(yol)
    mah, ilce_listesi = _mahalle_kaynagi(kod)
    sonuc = {"yeni": 0, "atlandi": 0}
    tam = belediyeler().get(kod, {}).get("tohum_tam")
    for r in _oku(yol):
        k = Karar(
            belediye=kod,
            kaynak_id=str(r["kaynak_id"]),
            baslik=r.get("baslik") or "",
            tarih=r.get("tarih"),
            karar_no=r.get("karar_no"),
            konu=r.get("konu") or "",
            kaynak_url=r.get("kaynak_url") or "",
            belgeler=[Belge(**b) for b in r.get("belgeler") or []],
            metin=bosluk(norm(r.get("metin") or "")),
            ham=r.get("ham") or {},
        )
        karari_temizle(k)
        if tam and (toplu := k.ham.get("toplu_kaynak")) and not depo.islendi_mi(kod, toplu):
            depo.islendi(kod, toplu)
        if r.get("kaldir"):
            depo.islendi(k.belediye, k.kaynak_id)  # topla aynı belgeyi yeniden indirmesin
            if depo.sil(k.id):
                sonuc["kaldirildi"] = sonuc.get("kaldirildi", 0) + 1
            continue
        if depo.var_mi(k.id):
            eski = depo.getir(k.id)
            if r.get("tarih_duzeltme") and eski and k.tarih and eski.tarih != k.tarih:
                eski.tarih, eski.baslik = k.tarih, k.baslik or eski.baslik
                depo.kaydet(eski)
                sonuc["tarihi_duzeltildi"] = sonuc.get("tarihi_duzeltildi", 0) + 1
                continue
            if (r.get("duzeltme") and eski and eski.metin == k.metin
                    and (eski.baslik != k.baslik or (k.konu and eski.konu != k.konu))):
                # yalnız başlığı ya da konusu düzeltilmiş; özet ve eşleşme aynen kalır
                eski.baslik, eski.konu = k.baslik, k.konu or eski.konu
                depo.kaydet(eski)
                sonuc["basligi_duzeltildi"] = sonuc.get("basligi_duzeltildi", 0) + 1
                continue
            if not r.get("duzeltme") or (eski and eski.metin == k.metin):
                sonuc["atlandi"] += 1
                continue
            # "duzeltme": tohumdaki kayıt düzeltildi (ör. yanlış PDF); havuzdakinin üstüne yaz
            sonuc["duzeltildi"] = sonuc.get("duzeltildi", 0) + 1
        else:
            sonuc["yeni"] += 1
        k.konu = k.konu or konu_bul(k.metin) or konu_cikar(k.metin)
        k.karar_no = k.karar_no if k.karar_no is not None else karar_no_bul(k.metin)
        if not k.ham.get("tarih_bilinmiyor"):
            k.tarih = k.tarih or tarih_bul(k.metin)
        mahalleleri_ata(k, mah, ilce_listesi)
        depo.kaydet(k)
    if tam and depo.ayar(f"sonuna_kadar_tarandi:{kod}") is None:
        depo.ayarla(f"sonuna_kadar_tarandi:{kod}", tam)
    return sonuc


def hepsini_ice_aktar(depo: Depo, yollar: list[str] | None = None) -> dict[str, dict]:
    dosyalar = [Path(y) for y in yollar] if yollar else sorted(TOHUM_KLASORU.glob("*.json*"))
    return {belediye_kodu(y): ice_aktar(depo, y) for y in dosyalar}
