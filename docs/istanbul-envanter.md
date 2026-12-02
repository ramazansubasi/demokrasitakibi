# İstanbul kaynak envanteri

Her belediyenin meclis kararlarını nerede ve hangi biçimde yayımladığı. Bu tablo
`src/demokrasitakibi/data/belediyeler.json` ile birlikte güncellenir. Son tarama: **2 Aralık 2026**,
bulut sunucusundan (yurt dışı IP).

Durum değerleri: **çalışıyor** (adaptör canlı denendi), **incelendi** (kaynak bulundu, adaptör yok),
**yayımlamıyor**, **erişilemedi** (bulut IP'sinden açılmıyor).

## Özet

| Durum | Sayı | Belediyeler |
|---|---|---|
| çalışıyor | 5 | İBB, Tuzla, Beşiktaş, Çatalca, Sultangazi |
| incelendi | 22 | Adalar, Ataşehir, Avcılar, Bağcılar, Bahçelievler, Bakırköy, Başakşehir, Beylikdüzü, Eyüpsultan, Fatih, Güngören, Kadıköy, Kartal, Küçükçekmece, Maltepe, Sarıyer, Silivri, Şile, Şişli, Sultanbeyli, Ümraniye, Üsküdar |
| yayımlamıyor | 2 | Beyoğlu, Beykoz |
| erişilemedi | 11 | Arnavutköy, Bayrampaşa, Büyükçekmece, Çekmeköy, Esenler, Esenyurt, Gaziosmanpaşa, Kağıthane, Pendik, Sancaktepe, Zeytinburnu |

## Ortak altyapılar (bir adaptör birden çok belediye)

- **CityPlus e-Belediye** (Beyaz Bilgisayar): meclis kararları modülü `…/ebelediye?cid=cp0204`.
  Liste (`epa.dgr.doms`, XML: tarih, karar no, gündem sırası, karar id) ve karar formu
  (`epa.egr.doms`, JSON: `KARAR_METIN` tam metin HTML) ile **tam metin**, ayrıca kararda oy
  kullanan üyelerin listesi geliyor. İstekler oturum açılırken üretilen şifreli `_ekey`
  parametresi taşıdığı için şimdilik yalnızca gerçek tarayıcıyla (Playwright) okunabiliyor.
  Doğrulanan: **Kadıköy** (`eybs.kadikoy.bel.tr`), **Maltepe** (`ebys.maltepe.bel.tr`),
  **Beylikdüzü** (`ebys.beylikduzu.bel.tr`), her biri ≥1000 karar. **Şişli** (`eybs.sisli.bel.tr`)
  ve **Silivri** (`ebys.silivri.bel.tr`) da CityPlus kullanıyor ama `cp0204` boş döndü; modül kodu
  farklı olabilir. Önerilen sonraki adaptör budur: 3–5 ilçeyi tam metinle birden açar.
- **Beyaz Bilgisayar `/tr/main/` site altyapısı**: Fatih (karar başına PDF) ve Eyüpsultan (karar
  başına HTML tam metin). Sayfa yapıları farklı, ama ortak bir HTML adaptörü ayarlarla iki ilçeyi kapsayabilir.
- **"/source/" site altyapısı**: Çatalca (tam arşiv, adaptör yazıldı) ve Silivri (yalnızca son kararlar).
- **"upload/pages" CMS**: Ataşehir ve Maltepe ana siteleri aynı yazılım (Maltepe'nin karar sayfası hata veriyor).
- **WordPress**: Adalar, Ümraniye, Sultanbeyli, Beyoğlu; yayın biçimleri birbirinden farklı.

## Tablo

| Belediye | Kaynak | Biçim | Kapsam | Durum |
|---|---|---|---|---|
| İBB | [webapi.ibb.istanbul/api/meclis-kararlari](https://webapi.ibb.istanbul/api/meclis-kararlari) | Strapi JSON API, tam metin HTML | 31.489 karar, 2010–2026 | çalışıyor (`ibb_api`) |
| Tuzla | [tuzla.bel.tr API](https://www.tuzla.bel.tr/api/public/kurumsal/meclis-encumen/meclis-kararlari) | JSON API + karar başına PDF | | çalışıyor (`tuzla_api`) |
| Beşiktaş | [besiktasplus.app API](https://webbackend.besiktasplus.app/api/councilDecisions/list) | JSON API + karar başına PDF (metinli) | 1.145 karar, 2006–2026 | çalışıyor (`besiktas_api`) |
| Çatalca | [belgeler/meclis-kararlari](https://catalca.bel.tr/belgeler/meclis-kararlari) | tek HTML liste (konu) + karar başına PDF (metinli) | 886 karar, 2014–2026 | çalışıyor (`catalca_html`) |
| Sultangazi | [meclis-kararlari](https://www.sultangazi.bel.tr/meclis-kararlari) | sayfalı tablo (no, tarih, konu, tür) + PDF (**taranmış**) | 1.077 karar, 2011–2026 | çalışıyor (`sultangazi_html`), metin için OCR gerekli |
| Adalar | [meclis-kararlari](https://adalar.bel.tr/meclis-kararlari) | yıl başına HTML sayfası, tam metin | 2015–2026 | incelendi |
| Ataşehir | [kurumsal/liste/meclis-kararlari](https://www.atasehir.bel.tr/kurumsal/liste/meclis-kararlari) | sayfalı liste (`?page=N`) → karar sayfası → PDF | 2017–2026 | incelendi |
| Avcılar | [meclis-kararlari](https://www.avcilar.bel.tr/meclis-kararlari) | yıl → ay başına bir PDF (taranmış, gürültülü OCR) | 2020–2026 | incelendi |
| Bağcılar | [meclis-karar](https://www.bagcilar.bel.tr/meclis-karar) | birleşim başına karar özetleri (HTML) | | incelendi |
| Bahçelievler | [meclis-kararlari](https://www.bahcelievler.istanbul/meclis-kararlari) | ay başına karar özeti PDF | 2023–2026 | incelendi |
| Bakırköy | [meclis-kararlari](https://www.bakirkoy.bel.tr/meclis-kararlari) | liste + karar başına PDF (adında no, konu, tarih) | son ~20 karar görünüyor | incelendi |
| Başakşehir | [meclis-karar-ozetleri](https://www.basaksehir.bel.tr/meclis-karar-ozetleri) | tek sayfada tüm özetler (HTML) | ~2016–2026 | incelendi |
| Beylikdüzü | [CityPlus](https://ebys.beylikduzu.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin | ≥1000 karar | incelendi |
| Eyüpsultan | [meclis-kararlari](https://eyupsultan.bel.tr/tr/main/pages/meclis-kararlari/28) | yıl → ay → karar sayfası, tam metin HTML | 2014–2026 | incelendi |
| Fatih | [meclis_kararlar](https://www.fatih.bel.tr/tr/main/meclis_kararlar) | `?yil=&ay=` liste → karar sayfası → PDF | 2010–2026 | incelendi |
| Güngören | [kurumsal/meclis-kararlari](https://www.gungoren.bel.tr/kurumsal/meclis-kararlari) | GraphQL, birleşim başına özet metni | <100 kayıt | incelendi |
| Kadıköy | [CityPlus](https://eybs.kadikoy.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin + oy listesi | ≥1000 karar | incelendi |
| Kartal | [e-belediye](https://e-belediye.kartal.bel.tr/BilgiSorgulama/MeclisKarar) | e-belediye tablosu (tarih, esas no, başlık, dosya); bot koruması | | incelendi (tarayıcı gerekli) |
| Küçükçekmece | [meclis-kararlari](https://www.kucukcekmece.bel.tr/icerikler/meclis-kararlari) | yıl → ay → aylık karar özetleri PDF | 2014–2026 | incelendi |
| Maltepe | [CityPlus](https://ebys.maltepe.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin | ≥1000 karar | incelendi |
| Sarıyer | [meclis-kararlari](https://sariyer.bel.tr/meclis-kararlari) | JSON API (sitenin token'ı gerekiyor) + PDF | 748 karar, 2000–2026 | incelendi |
| Silivri | [ana sayfa](https://www.silivri.bel.tr/) | son kararlar (PDF), arşiv bulunamadı; CityPlus da var | | incelendi |
| Şile | [meclis-kararlari](https://sile.bel.tr/tr/kurumsal/meclis-kararlari/) | ay başına bir PDF | ~2024–2026 | incelendi |
| Şişli | [meclis-kararlari](https://www.sisli.bel.tr/kurumsal/meclis-kararlari) | aylık karar özetleri PDF; CityPlus da var | | incelendi |
| Sultanbeyli | [meclis-kararlari](https://www.sultanbeyli.bel.tr/meclis-kararlari/) | birleşim başına PDF + karar özeti | 2022–2026 | incelendi |
| Ümraniye | [meclis-kararlari](https://umraniye.bel.tr/kurumsal/meclis-kararlari/) | 518 birleşim PDF'i (`YYYYAAGG-ilkNo-sonNo.pdf`) | 2007–2026 | incelendi |
| Üsküdar | [e-belediye](https://ebelediye.uskudar.bel.tr/bilgilendirme/meclisOturumlari/list) | e-belediye JSON API: dönem ve oturum listesi; karar metni uç noktası bulunamadı | 2013–2026 | incelendi |
| Beyoğlu | [belediye-meclisi](https://beyoglu.bel.tr/kurumsal/belediye-meclisi/) | düzenli karar listesi yok | | yayımlamıyor |
| Beykoz | [meclis-gundemi](https://www.beykoz.bel.tr/kurumsal/meclis/meclis-gundemi) | yalnızca gündemler | | yayımlamıyor |
| Çekmeköy | [meclis-gundemleri](https://cekmekoy.bel.tr/kurumsal/liste/meclis-gundemleri) | gündemler var; karar sayfası WAF ile engellendi | | erişilemedi |
| Arnavutköy, Bayrampaşa, Büyükçekmece, Esenler, Esenyurt, Gaziosmanpaşa, Kağıthane, Pendik, Sancaktepe, Zeytinburnu | | bulut IP'sinden açılmıyor (bağlantı sıfırlama, Cloudflare engeli, geçersiz sertifika, 5xx) | | erişilemedi |

## Önemli notlar

- **Yurt dışı IP engeli:** 11 belediye sitesi bulut sunucusundan açılmıyor. Bu siteler Türkiye'den
  büyük olasılıkla açılıyor; envanterleri Türkiye IP'li bir makineden tamamlanmalı. GitHub Actions
  da yurt dışında çalıştığı için günlük toplama bu belediyeler için Türkiye'de çalışan bir
  makineye (ör. kendi sunucu ya da self-hosted runner) ihtiyaç duyacak.
- **Taranmış PDF'ler:** Sultangazi ve Avcılar kararları görüntü PDF. Tam metin ve mahalle eşleştirme
  için OCR (ör. Tesseract `tur`) adımı gerekli.
- **Yalnızca özet yayımlayanlar:** Bahçelievler, Başakşehir, Bağcılar, Güngören, Küçükçekmece, Şişli.
  Özetler mahalle eşleştirmesi için çoğu zaman yeterli ama tam metin değil.
- **Toplu PDF'ler:** Avcılar, Şile (aylık), Ümraniye, Sultanbeyli (birleşim başına) tek PDF'te çok karar
  yayımlıyor; "Karar No" başlıklarından bölmek gerekiyor.

## Önerilen sıra

1. **CityPlus adaptörü** (Playwright): Kadıköy, Maltepe, Beylikdüzü; sonra Şişli ve Silivri modül kodu.
2. Kolay HTML adaptörleri: Adalar, Eyüpsultan (tam metin), Başakşehir (özet), Fatih, Ataşehir (PDF).
3. Toplu PDF bölücü: Ümraniye, Sultanbeyli, Avcılar, Şile.
4. Token/bot korumalı kaynaklar: Sarıyer, Kartal, Üsküdar.
5. Türkiye IP'sinden: erişilemeyen 11 belediyenin envanteri.

## İnceleme notları için şablon

- **Karar sayfası:** adres
- **Biçim:** JSON API / HTML liste + PDF / yalnızca PDF / taranmış PDF / e-belediye portalı
- **Kapsam:** hangi yıldan beri, eksik dönemler
- **Ortak altyapı:** başka belediyelerle aynı yazılım mı (aynı adaptör kullanılabilir mi)
