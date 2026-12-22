# İstanbul kaynak envanteri

Her belediyenin meclis kararlarını nerede ve hangi biçimde yayımladığı. Bu tablo
`src/demokrasitakibi/data/belediyeler.json` ile birlikte güncellenir. İlk tarama: **2 Aralık 2026**,
bulut sunucusundan (yurt dışı IP). Erişilemeyen siteler **3 Aralık 2026**'da yeniden ölçüldü
(aşağıda "Erişim doğrulaması").

Durum değerleri: **çalışıyor** (adaptör canlı denendi), **incelendi** (kaynak bulundu, adaptör yok),
**yayımlamıyor**, **erişilemedi** (bulut ve yurt dışı ağlardan açılmıyor).

## Özet

| Durum | Sayı | Belediyeler |
|---|---|---|
| çalışıyor | 33 | İBB, Adalar, Ataşehir, Avcılar, Bağcılar, Bahçelievler, Bakırköy, Başakşehir, Beşiktaş, Beylikdüzü, Büyükçekmece, Çatalca, Çekmeköy, Esenler\*, Esenyurt, Eyüpsultan, Fatih, Güngören, Kadıköy, Kağıthane, Kartal, Küçükçekmece, Maltepe, Pendik\*, Sarıyer, Sultanbeyli, Sultangazi, Şile, Şişli, Tuzla, Ümraniye, Üsküdar, Zeytinburnu\* |
| tohum | 2 | Gaziosmanpaşa (düzenli liste yok; duyuru ve askı ilanlarında geçen 5 karar, 2026), Arnavutköy (reCAPTCHA: otomatik toplanmaz; 3.090 karar elle indirilip tohum dosyası olarak eklendi) |
| yayımlamıyor | 2 | Beykoz (yalnızca gündem), Silivri (ana sitedeki "kararlar" aslında gündem; e-Devlet'te yalnız kısa özetler) |

\* Yalnızca Türkiye IP'sinden açılıyor; Türkiye'deki self-hosted runner'da toplanıyor ([self-hosted-runner.md](self-hosted-runner.md)).

## Ortak altyapılar (bir adaptör birden çok belediye)

- **CityPlus e-Belediye** (Beyaz Bilgisayar): meclis kararları modülü `…/ebelediye?cid=cp0204`.
  Liste (`epa.dgr.doms`, XML: tarih, karar no, gündem sırası, karar id) ve karar formu
  (`epa.egr.doms`, JSON: `KARAR_METIN` tam metin HTML) ile **tam metin**, ayrıca kararda oy
  kullanan üyelerin listesi geliyor. İstekler oturum açılırken üretilen şifreli `_ekey`
  parametresi taşıdığı için `cityplus` adaptörü sayfayı gerçek tarayıcıda (Playwright) açar,
  listedeki satırlara tıklar ve sayfanın yüklediği karar formunu okur. Liste en fazla 1000 satır
  veriyor (Kadıköy'de 2019'a kadar).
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
| Tuzla | [tuzla.bel.tr API](https://www.tuzla.bel.tr/api/public/kurumsal/meclis-encumen/meclis-kararlari) | JSON API + karar başına PDF | çalışıyor (`tuzla_api`) |
| Beşiktaş | [besiktasplus.app API](https://webbackend.besiktasplus.app/api/councilDecisions/list) | JSON API + karar başına PDF (metinli) | 1.145 karar, 2006–2026 | çalışıyor (`besiktas_api`) |
| Çatalca | [belgeler/meclis-kararlari](https://catalca.bel.tr/belgeler/meclis-kararlari) | tek HTML liste (konu) + karar başına PDF (metinli) | 886 karar, 2014–2026 | çalışıyor (`catalca_html`) |
| Sultangazi | [meclis-kararlari](https://www.sultangazi.bel.tr/meclis-kararlari) | sayfalı tablo (no, tarih, konu, tür) + PDF (**taranmış**) | 1.077 karar, 2011–2026 | çalışıyor (`sultangazi_html`) |
| Adalar | [meclis-kararlari](https://adalar.bel.tr/meclis-kararlari) | yıl başına HTML sayfası, tam metin | 2015–2026 | çalışıyor (`adalar_html`) |
| Ataşehir | [kurumsal/liste/meclis-kararlari](https://www.atasehir.bel.tr/kurumsal/liste/meclis-kararlari) | sayfalı liste (`?page=N`) → karar sayfası → PDF | 2017–2026 | çalışıyor (`atasehir_html`) |
| Avcılar | [meclis-kararlari](https://www.avcilar.bel.tr/meclis-kararlari) | yıl → ay başına bir PDF (taranmış, tam metin); zorla OCR + karar tablosundan bölme | 2020–2026 | çalışıyor (`avcilar_pdf`) |
| Bağcılar | [meclis-karar](https://www.bagcilar.bel.tr/meclis-karar) | birleşim başına karar özetleri (HTML) | çalışıyor (`bagcilar_html`) |
| Bahçelievler | [meclis-kararlari](https://www.bahcelievler.istanbul/meclis-kararlari) | ay başına karar özeti: 2025'ten beri PDF, öncesinde tablo sayfada | 2023–2026 | çalışıyor (`bahcelievler_pdf`) |
| Bakırköy | [meclis-kararlari](https://www.bakirkoy.bel.tr/meclis-kararlari) | liste + karar başına PDF (adında no, konu, tarih), sayfa başına 20 (`/meclis-kararlari/N`) | 2013–2026 (~1.400) | çalışıyor (`bakirkoy_son`) |
| Başakşehir | [meclis-karar-ozetleri](https://www.basaksehir.bel.tr/meclis-karar-ozetleri) | tek sayfada tüm özetler (HTML) | ~2016–2026 | çalışıyor (`basaksehir_html`) |
| Beylikdüzü | [CityPlus](https://ebys.beylikduzu.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin | yalnız içinde bulunulan yıl (Aralık 2026'da 118 karar; eski yıllar listeden kalkıyor) | çalışıyor (`cityplus`) |
| Eyüpsultan | [meclis-kararlari](https://eyupsultan.bel.tr/tr/main/pages/meclis-kararlari/28) | yıl → ay → karar sayfası, tam metin HTML | 2014–2026 | çalışıyor (`eyupsultan_html`) |
| Fatih | [meclis_kararlar](https://www.fatih.bel.tr/tr/main/meclis_kararlar) | `?yil=&ay=` liste → karar sayfası → PDF | 2010–2026 | çalışıyor (`fatih_html`) |
| Güngören | [kurumsal/meclis-kararlari](https://www.gungoren.bel.tr/kurumsal/meclis-kararlari) | GraphQL duyuru listesi + birleşim başına karar özeti PDF'i (`one.gungoren.bel.tr/file/view/<id>`) | 63 birleşim, 2023–2026 | çalışıyor (`gungoren_pdf`) |
| Kadıköy | [CityPlus](https://eybs.kadikoy.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin + oy listesi | ≥1000 karar | çalışıyor (`cityplus`) |
| Kartal | [e-belediye](https://e-belediye.kartal.bel.tr/BilgiSorgulama/MeclisKarar) | e-belediye tablosu (tarih, esas no, başlık, PDF); tarayıcı dışı istemciler reddediliyor, tablo ve PDF'ler tarayıcı oturumuyla | 2.567 karar, 2023–2026 | çalışıyor (`kartal_tarayici`) |
| Küçükçekmece | [meclis-kararlari](https://www.kucukcekmece.bel.tr/icerikler/meclis-kararlari) | yıl → ay → aylık karar özetleri PDF | 2014–2026 | çalışıyor (`kucukcekmece_pdf`) |
| Maltepe | [CityPlus](https://ebys.maltepe.bel.tr/ebelediye?cid=cp0204) | CityPlus, tam metin | yalnız içinde bulunulan yıl (Aralık 2026'da 118 karar; eski yıllar listeden kalkıyor) | çalışıyor (`cityplus`) |
| Sarıyer | [meclis-kararlari](https://sariyer.bel.tr/meclis-kararlari) | sayfalı liste (API yalnızca sitenin ön yüzüne açık; sayfa tarayıcıda gezilir) + karar başına PDF | 748 karar, 2000–2026 | çalışıyor (`sariyer_tarayici`) |
| Silivri | [ana sayfa](https://www.silivri.bel.tr/) | son kararlar (PDF), arşiv bulunamadı; CityPlus da var | yayımlamıyor |
| Şile | [meclis-kararlari](https://sile.bel.tr/tr/kurumsal/meclis-kararlari/) | ay başına bir PDF | ~2024–2026 | çalışıyor (`sile_pdf`) |
| Şişli | [meclis-kararlari](https://www.sisli.bel.tr/kurumsal/meclis-kararlari) | aylık karar özetleri PDF; CityPlus da var | çalışıyor (`sisli_pdf`) |
| Sultanbeyli | [meclis-kararlari](https://www.sultanbeyli.bel.tr/meclis-kararlari/) | birleşim başına karar özeti (PDF ya da Word, "SIRA NO" maddeleri, "(K:101)"); yalnız komisyona havaleler alınmaz | 2026 (sayfada yalnız bu yıl ve bir 2022 belgesi) | çalışıyor (`sultanbeyli_pdf`) |
| Ümraniye | [meclis-kararlari](https://umraniye.bel.tr/kurumsal/meclis-kararlari/) | 518 birleşim PDF'i (`YYYYAAGG-ilkNo-sonNo.pdf`) | 2007–2026 | çalışıyor (`umraniye_pdf`) |
| Üsküdar | [e-belediye](https://ebelediye.uskudar.bel.tr/bilgilendirme/meclisOturumlari/list) | e-belediye JSON API: dönem → oturum → karar (`uskapi…/api/YiMeclisKarar/select`), tam metin RTF | 2004–2026 | çalışıyor (`uskudar_api`) |
| Beyoğlu | [e-Belediye](https://ebelediye.beyoglu.bel.tr/MeclisEncumenKararlari/Index/) | Universal Yazılım formu (Esenyurt ile aynı), metin yok | yalnız 2026 (6 karar) | çalışıyor (`beyoglu_form`, Türkiye runner'ı); düzenli karar yayını yok, [duyurulardaki](https://beyoglu.bel.tr/kategori/duyurular/) gündemler `gundem` komutuyla alınıyor |
| Beykoz | [meclis-gundemi](https://www.beykoz.bel.tr/kurumsal/meclis/meclis-gundemi) | yalnızca gündemler (.docx, Haziran 2025'ten beri) | yayımlamıyor; gündemler `gundem` komutuyla alınıyor |
| Büyükçekmece | [meclis-kararlari](https://www.bcekmece.bel.tr/kurumsal/liste/meclis-kararlari) | tek HTML tablo + karar başına PDF | 1.827 karar, 2009–2026 | çalışıyor (`buyukcekmece_html`) |
| Kağıthane | [2026 kararları](https://www.kagithane.istanbul/kagithane_belediyesi/meclis-2026/2026-Meclis-Kararlari/672/0/0) | yıl başına HTML (tarih, no, özet) + karar başına taranmış JPEG/PNG ya da PDF (OCR) | 725 karar, 2019–2026 | çalışıyor (`kagithane_html`) |
| Esenyurt | [e-belediye](https://ebelediye.esenyurt.bel.tr/MeclisEncumenKararlari/Index/) | ASP.NET form → tablo (no, tarih, konu, kısa metin) | yalnızca Kasım ve Aralık 2026; eskilerden 17 karar tohumda | çalışıyor (`esenyurt_form`) |
| Çekmeköy | [Kararlar Takip Sistemi](https://webportal.cekmekoy.bel.tr/engine/index.php?param=kararlar) | Saysis portalı: tarayıcıda MECLİS + yıl + ay formu → tablo (no, tarih, özet) + karar PDF'i | en az 2012–2026 | çalışıyor (`cekmekoy_saysis`) |
| Arnavutköy | [e-hizmetler](https://e-hizmetler.arnavutkoy.bel.tr/meclisencumenkararlari) | yıl/ay formu → API; her sorguda reCAPTCHA | 1990'lara kadar | tohum (CAPTCHA yüzünden otomatik toplanamaz; 2010–2026'dan 3.090 karar elle indirildi) |
| Pendik | [meclis-kararlari](https://www.pendik.bel.tr/tr/meclis-kararlari) | ay başına RAR/ZIP, içinde karar başına PDF (dosya adı: no + konu) | 191 arşiv, 2007–2026 | çalışıyor (`pendik_arsiv`, Türkiye IP) |
| Zeytinburnu | [meclis-kararlari](https://zeytinburnu.istanbul/zeytinburnu-kurumsal/belediye-meclisi/meclis-kararlari/) | tek sayfada oturum başına toplu PDF; künyede no, tarih, konu, özet | ~1.400 PDF, 2006–2026 (2019–2021 kısmen taranmış) | çalışıyor (`zeytinburnu_pdf`, Türkiye IP) |
| Esenler | [meclis-karar-ve-ozetleri](https://esenler.bel.tr/e-belediye/meclis-karar-ve-ozetleri/) | oturum ya da karar başına sayfa + gömülü PDF; oturumlarda kısa özet tablosu | ~960 sayfa, 2014–2026 | çalışıyor (`esenler_html`, Türkiye IP) |
| Bayrampaşa | [meclis-karar-ozetleri](https://www.bayrampasa.bel.tr/kurumsal/meclis-karar-ozetleri) | JSON API + oturum başına Word (.docx) karar özeti | 2021 öncesi–2026 | incelendi (Cloudflare Python istemcisine 403 veriyor) |
| Sancaktepe | [Duyurular (arama)](https://www.sancaktepe.bel.tr/search/results/?query=meclis+karar) | aylık "Meclis Karar Özeti ve Raporu" PDF'i + komisyon raporları; gündemle eşleştirilir | Ekim 2024– | çalışıyor (`sancaktepe_duyuru`, Türkiye runner'ı) |
| Gaziosmanpaşa | [Duyurular](https://gaziosmanpasa.bel.tr/guncel/duyurular) | aylık gündemler; tek karar PDF'i (2026/9) ve karar numarası anan plan ilanları | kararlar 2026, gündemler 2021– | tohum (5 karar, 38 toplantı gündemi: `tohum/gundem/`) |

## Önemli notlar

- **Yurt dışı IP engeli (3 Aralık 2026'da düzeltildi):** İlk taramada 11 site "yalnızca Türkiye'den
  açılıyor" diye işaretlenmişti; bu sonuç büyük ölçüde yanlıştı. Ayrıntı aşağıda "Erişim doğrulaması"nda.
  Gerçek coğrafi engel 5 sitede var (Pendik, Zeytinburnu, Sancaktepe, Esenler, Gaziosmanpaşa); bunlar
  için toplama Türkiye IP'li bir makinede (ör. self-hosted runner) çalışmalı.
- **Taranmış PDF'ler:** metin katmanı olmayan sayfalar Tesseract (`tur`) ile OCR'lanıyor (sayfa başına
  ~2,5 sn). Sultangazi, Ataşehir, Bahçelievler, Sultanbeyli bu yolla okunuyor. Avcılar'ın PDF'lerinde
  bozuk bir OCR katmanı var; zorla OCR gerekecek.
- **Yalnızca özet yayımlayanlar:** Bahçelievler, Başakşehir, Bağcılar, Güngören, Küçükçekmece, Şişli.
  Özetler mahalle eşleştirmesi için çoğu zaman yeterli ama tam metin değil.
- **Toplu PDF'ler:** Şile (aylık), Ümraniye, Sultanbeyli (birleşim başına), aylık özet PDF'leri ve
  Adalar/Başakşehir/Bağcılar sayfaları tek belgede çok karar yayımlıyor. `adapters/ortak.py` içindeki
  `bol_kararlar` bunları "Karar No" başlıklarından ya da özet tablosu satırlarından bölüyor; işlenen
  toplu belge `islenen` tablosuna yazılıp bir daha indirilmiyor (son aylar her çalıştırmada yeniden okunur).

## Önerilen sıra

1. **CityPlus**: 1000 satırdan eski kararlar için tarih süzgeci; Şişli ve Silivri'nin modül kodu.
2. ~~Token/bot korumalı ya da uç noktası bulunamayan kaynaklar: Sarıyer, Kartal, Üsküdar, Güngören.~~ (3 Aralık 2026, aşağıda "Tarayıcıyla okunan kaynaklar")
3. ~~Avcılar: zorla OCR ile aylık PDF bölme.~~ (3 Aralık 2026)
4. ~~Türkiye IP'sinden: coğrafi engelli 5 belediye ve Bayrampaşa.~~ (3 Aralık 2026: Pendik, Zeytinburnu, Esenler toplanıyor; Sancaktepe ve Gaziosmanpaşa yayımlamıyor)
5. Bayrampaşa: belediyeden açık veri ya da erişim izni (Word özetleri hazır, yalnızca istemci engeli var).

## Tarayıcıyla okunan kaynaklar (3 Aralık 2026)

Bazı siteler kararları yalnızca JavaScript ile çizilen sayfalarda gösteriyor. Bunlar
`adapters/tarayici.py` ile gerçek bir tarayıcıda (Playwright/Chromium) sıradan bir
ziyaretçi gibi açılıyor; adaptör sayfanın gösterdiğini ya da kendi yüklediğini okuyor.
CAPTCHA gibi insan doğrulaması isteyen kaynaklar (Arnavutköy) bu yolla toplanmıyor.

- **Sarıyer:** liste API'si sitenin ön yüzüne özel bir başlık bekliyor. Sayfa açılıp "Sonraki sayfa"
  düğmesiyle gezilir; sayfanın yüklediği liste yanıtları (no, tarih, başlık, PDF yolu) okunur.
  PDF'ler herkese açık.
- **Kartal:** e-belediye sitesi bir web uygulaması güvenlik duvarının arkasında; tarayıcı olmayan
  istemciler "Request Rejected" alıyor. Tablonun "Hepsi" seçeneğiyle 2.567 satır bir kerede okunur;
  PDF'ler (yonsis.kartal.bel.tr) aynı tarayıcı oturumuyla indirilir.
- **Çekmeköy:** Saysis portalının istekleri oturumda şifrelenen parametreler taşıyor. Form
  (MECLİS, yıl, ay) her ay için doldurulur; boş aylarda çıkan "Kayıt Bulunamadı" uyarısı kapatılır.
  "Kararı yazdır" simgesi yeni kayıtlarda PDF'i indirir; eski kayıtlarda PDF'i tarayıcının
  görüntüleyicisinde açıyor, aynı portal işlevi "indir" bayrağıyla (`xxindir='E'`) çağrılınca dosya
  indirme olarak geliyor. 2012, 2019, 2025 ve 2026 kararları canlı denendi. Portal ara sertifikayı göndermediği için portal istekleri
  tarayıcıdan Python'un doğrulayan bağlantısına aktarılıyor (`TarayiciOturumu(aracili=…)`).

Tarayıcı gerekmeyenler:

- **Üsküdar:** oturumun "Gündem" düğmesi kararları `uskapi.uskudar.bel.tr/api/YiMeclisKarar/select`
  uç noktasından (POST, oturum açmadan) yüklüyor; karar metni base64 RTF. `metin.rtf_metin` ile düz metne çevriliyor.
- **Güngören:** duyuruların `pdfIds` alanı ek dosyanın kimliği; dosya `one.gungoren.bel.tr/file/view/<id>`.
- **Avcılar:** aylık PDF'ler taranmış görüntü. Görüntülü her sayfa OCR'lanır (`zorla`); Tesseract'ın
  sütun kipi (psm 4) karar başlığı tablosundaki numarayı varsayılan kipten daha iyi okuyor.

## İnceleme notları için şablon

- **Karar sayfası:** adres
- **Biçim:** JSON API / HTML liste + PDF / yalnızca PDF / taranmış PDF / e-belediye portalı
- **Kapsam:** hangi yıldan beri, eksik dönemler
- **Ortak altyapı:** başka belediyelerle aynı yazılım mı (aynı adaptör kullanılabilir mi)

## Erişim doğrulaması (3 Aralık 2026)

Önceki taramada "erişilemedi" denen 11 site üç yerden ölçüldü: bu projenin bulut oturumu
(ABD, Google Cloud), Türkiye'deki bir ev bağlantısı (İstanbul, TurkNet, tarayıcı) ve
[check-host.net](https://check-host.net) üzerinden 8 sunucu (TR×2, DE, NL, UK, US, BG, AZ).
Ayrıca GitHub Actions (ABD, Microsoft) üzerinde bir sonda çalıştırıldı. Farklı User-Agent'lar ve
HTTP/1.1 ile HTTP/2 hiçbir sitede sonucu değiştirmedi, yani engeller bot tanımaya değil ağa bağlı.

| İlçe | Bulut | Türkiye (ev) | Diğer ülkeler | GitHub Actions | Gerçek neden |
|---|---|---|---|---|---|
| Büyükçekmece | ✗ | ✗ | – | ✓ (doğru adres) | yanlış alan adı: doğrusu `bcekmece.bel.tr` (`buyukcekmece.bel.tr` NXDOMAIN) |
| Kağıthane | ✗ | ✗ | – | ✓ (yeni adres) | `kagithane.bel.tr` sertifikası 8 Haziran 2026'da dolmuş; site `kagithane.istanbul`'a taşınmış |
| Esenyurt | ✗ | ✓ | – | ✗ | sunucu Sectigo ara sertifikasını göndermiyor; tarayıcı tamamlıyor, kodda düzeltildi |
| Çekmeköy | ✓ | ✓ | – | ✓ | engel yok; karar portalı (Saysis) aynı ara sertifika eksikliğine sahip |
| Arnavutköy | ✗ | ✓ | ✓ DE, NL, UK, US | ✓ | yalnızca Google Cloud ağı engelli; karar listesi reCAPTCHA arkasında |
| Bayrampaşa | ✗ | ✓ | ✓ DE, NL, UK, US | ✗ | Cloudflare 1005: veri merkezi ağları (Google, Microsoft) engelli |
| Pendik | ✗ | ✓ | ✗ yalnız TR | ✗ | coğrafi engel |
| Zeytinburnu | ✗ | ✓ | ✗ yalnız TR | ✗ | coğrafi engel (bir TR veri merkezi de engelli) |
| Sancaktepe | ✗ | ✓ | ✗ yalnız TR | ✗ | coğrafi engel |
| Esenler | ✗ | ✓ | ✗ yalnız TR | ✗ | coğrafi engel (Cloudflare kuralı) |
| Gaziosmanpaşa | ✗ | ✓ | ✗ ("TR7 Forbidden") | ✗ | coğrafi engel + veri merkezi engeli |

Not: Bulut oturumunun çıkışı bir vekil sunucudan geçiyor, ama bu siteler için TLS uçtan uca
geçiriliyor (openssl ile sitenin kendi sertifikası görüldü), yani sertifika bulguları gerçek.

## Kararı olmayan ilçeler (16 Aralık 2026)

- **Arnavutköy**: e-hizmetler.arnavutkoy.bel.tr/meclisencumenkararlari her sorguda görünmez reCAPTCHA doğrulaması yapıyor (`RecaptchaVerify`), yalnız karar başlığı veriyor; otomatik toplanmaz. e-Devlet'te "Encümen / Meclis Gündem ve Karar Sorgulama" hizmeti var (2021–2026, karar no, özet, sonuç), ama birkaç istekten sonra bağlantıyı kesiyor.
- **Silivri**: aynı e-Devlet hizmeti var; ana sitede yalnız gündem.
- **Beykoz, Gaziosmanpaşa**: düzenli yayın yalnız gündem belgeleri (Gaziosmanpaşa'nın duyuru ve ilanlarından 5 karar tohuma eklendi); e-Belediye'de karar modülü yok, e-Devlet'te hizmet yok.
- **Sancaktepe**: e-Belediye'deki karar modülü giriş istiyor, ama kararlar Ekim 2024'ten beri Duyurular'da aylık özet + komisyon raporu PDF'i olarak yayımlanıyor (17 Aralık 2026). Meclis gündemleri de Duyurular'da; `gundem.py` maddeleri kararlarla eşleştirir.
- Bu ilçeler için gerçekçi yol: 5393 sayılı Kanun md. 23 (kesinleşen karar özetlerinin halka duyurulması) ve 4982 sayılı Bilgi Edinme Kanunu ile belediyeden karar özetlerini istemek.

## Kişisel veri: T.C. kimlik ve cep telefonu numaraları

Bazı belediyeler kararlarda kişileri T.C. kimlik numarasıyla tanımlıyor. Numara ve çevresindeki ibare
("… T.C. kimlik numaralı") havuza, siteye ve tohum dosyalarına girmez (`src/demokrasitakibi/tckn.py`);
kişinin adı ve kararın geri kalanı kalır. Numara içeren belge toplama önbelleğinde de saklanmaz.
Bilirkişi, muhtarlık ve komisyon listelerindeki cep telefonları da silinir (`telefon.py`); sabit hatlar ve
kurumların kendi hatları kalır.
Yeni tohum dosyası ekledikten sonra `python -m demokrasitakibi tohum-temizle` çalıştırın; testler
numara içeren tohum dosyasını reddeder.
