# demokrasitakibi

Türkiye'deki il ve ilçe belediyelerinin yayımladığı **belediye meclis kararlarını** tek bir açık havuzda toplayan, her kararın hangi **mahalleleri** etkilediğini çıkaran ve kararlara herkesin anlayabileceği bir **Halk Özeti** ekleyen açık kaynak proje.

Bağımsız bir çalışmadır. Resmî kayıt için her kararın belediyenin kendi sitesindeki belgesi esas alınır; her kayıt kaynağına bağlantı verir.

## Durum

İlk pilot: **İstanbul** (İBB + 39 ilçe belediyesi). Yol haritası:

1. **Kaynaklar ve toplayıcı** (sürüyor): ortak karar şeması, belediye başına adaptör yapısı, SQLite havuz. Çalışan adaptörler: Ankara'da 22 (ABB, Akyurt, Altındağ, Ayaş, Balâ, Beypazarı, Çamlıdere, Çankaya, Çubuk, Elmadağ, Etimesgut, Gölbaşı, Haymana, Kahramankazan, Kalecik, Keçiören, Mamak, Nallıhan, Polatlı, Pursaklar, Sincan, Yenimahalle), İzmir'de 30 (Büyükşehir, Aliağa, Balçova, Bayındır, Bayraklı, Bergama, Bornova, Buca, Çeşme, Çiğli, Dikili, Foça, Gaziemir, Güzelbahçe, Karabağlar, Karaburun, Karşıyaka, Kemalpaşa, Kınık, Kiraz, Konak, Menderes, Menemen, Narlıdere, Ödemiş, Seferihisar, Selçuk, Tire, Torbalı, Urla), İstanbul'da 33: İBB, Adalar, Ataşehir, Avcılar, Bağcılar, Bahçelievler, Bakırköy, Başakşehir, Beşiktaş, Beylikdüzü, Büyükçekmece, Çatalca, Çekmeköy, Esenler, Esenyurt, Eyüpsultan, Fatih, Güngören, Kadıköy, Kağıthane, Kartal, Küçükçekmece, Maltepe, Pendik, Sarıyer, Sultanbeyli, Sultangazi, Şile, Şişli, Tuzla, Ümraniye, Üsküdar, Zeytinburnu. Yalnızca Türkiye IP'sinden açılan Pendik, Zeytinburnu ve Esenler, Türkiye'deki bir self-hosted runner'da toplanır: [docs/self-hosted-runner.md](docs/self-hosted-runner.md). Taranmış PDF'ler Tesseract ile OCR'lanır (`apt install tesseract-ocr tesseract-ocr-tur`); toplu PDF'ler karar karar bölünür. CityPlus e-Belediye kaynakları (Kadıköy, Maltepe, Beylikdüzü) ile Sarıyer, Kartal ve Çekmeköy gerçek tarayıcıyla okunur: `pip install -e .[tarayici]` ve `python -m playwright install chromium`. 39 ilçenin envanteri: [docs/istanbul-envanter.md](docs/istanbul-envanter.md)
2. **Mahalle eşleştirme** (İstanbul hazır): 39 ilçenin 975 mahallesi `mahalleler.json`'da. İBB kararlarında önce ilçe, sonra o ilçenin mahalleleri bulunur ve `karar_mahalle.belediye` sütununa ilçe kodu yazılır; böylece bir mahallenin sayfası hem ilçe hem İBB kararlarını gösterir. Liste değişince `topla` eski kararları kendiliğinden yeniden eşleştirir (elle: `python -m demokrasitakibi eslestir`).
3. **Yerel Halk Özeti motoru** (hazır): yerelde çalışan açık bir model (Ollama) ile sade dilde, kaynağa bağlı özet; mahalleleri metinden doğrular. Kurulum ve ayarlar: [docs/halk-ozeti-motoru.md](docs/halk-ozeti-motoru.md)
4. **Açık yayın**: mahalleye göre arama yapılan web sayfası ve açık veri (JSON/CSV/SQLite).

## Kurulum

Python 3.11+:

```
pip install -e ".[dev]"
pytest
```

## Kullanım

```
python -m demokrasitakibi belediyeler            # kayıt defteri ve adaptör durumu
python -m demokrasitakibi topla istanbul-tuzla   # bir belediyenin kararlarını havuza ekler
python -m demokrasitakibi topla --hepsi          # adaptörü olan tüm belediyeler
python -m demokrasitakibi topla istanbul-ibb --tam  # bilinen kararlarda durmadan tüm kaynağı tara
python -m demokrasitakibi ozet                   # havuzdaki karar ve özet sayıları
python -m demokrasitakibi ozetle                 # özeti olmayan kararlara Halk Özeti yaz (Ollama gerekir)
python -m demokrasitakibi topla istanbul-tuzla --halk-ozeti   # toplarken özet de yaz
python -m demokrasitakibi gundem                  # Beykoz ve Beyoğlu meclis gündemleri (tohum/gundem/)
python -m demokrasitakibi site --cikti site      # site için JSON üretir (site/veri/)
```

Havuz `veri/kararlar.sqlite` dosyasıdır; indirilen belgeler `cache/` altında tutulur. Toplama her çalıştırmada yalnızca havuzda olmayan kararları işler. Yeniden eskiye sıralı kaynaklarda havuzda zaten olan 200 ardışık karar görülünce durur; `--sinir` ile yapılmış ya da yarıda kalmış bir ilk toplamadan sonra eksikleri tamamlamak için `--tam` kullanın. `.github/workflows/topla.yml` bunu her gün GitHub Actions'ta çalıştırır.

## Web sitesi

`site/index.html` mahalle odaklı sayfadır: önce ilçe, sonra mahalle seçilir; mahalleyi adıyla anan kararlar en eski kayda kadar yıl yıl listelenir. Her kararda Halk Özeti, konu, oylama sonucu, resmî metin ve kaynak bağlantısı yer alır. Sayfa, `site` komutunun ürettiği JSON dosyalarını okur:

| Dosya | İçerik |
|---|---|
| `veri/index.json` | ilçeler, mahalleler ve karar sayıları, konu dağılımı, en çok karar çıkan mahalleler |
| `veri/gundem/<ilçe>.json` | kararlarını yayımlamayan belediyenin meclis gündemleri, listede ayrı görünümlü kart (`tohum/gundem/<kod>.json`); karar sayılmaz |
| `veri/mahalle/<ilçe>/<mahalle>.json.gz` | o mahalleyi anan kararlar, yeniden eskiye (gzip) |

Yerelde denemek için: `python -m demokrasitakibi site --cikti site && python -m http.server -d site`. `.github/workflows/site.yml` siteyi her `main` güncellemesinden ve her gece toplamadan sonra GitHub Pages'e yayınlar. Yalnız sayfa (`site/index.html`) değiştiyse kararlar yeniden işlenmez, son üretilen veri yeni sayfayla yayınlanır; yalnız gösterim kodu (`site.py`, `konum.py` vb.) değiştiyse hazır havuzdan site dosyaları yazılır. Kişisel bilgi kuralları, tohumlar ya da eşleştirme değişince tam üretim yapılır (`araclar/yayin.py`). Hızlı yayın için tasarım değişikliğini veri, tohum ve özet değişiklikleriyle aynı PR'a koymayın. Kendi alan adına taşıma: [docs/alan-adi.md](docs/alan-adi.md). Halk Özeti yazım kuralları: [docs/halk-ozeti-yazim-kilavuzu.md](docs/halk-ozeti-yazim-kilavuzu.md).

## Yapı

| Yol | İçerik |
|---|---|
| `src/demokrasitakibi/models.py` | Ortak `Karar` şeması |
| `src/demokrasitakibi/adapters/` | Belediye adaptörleri (her kaynak için bir tane) |
| `src/demokrasitakibi/data/belediyeler.json` | Belediye kayıt defteri: site, adaptör, durum |
| `src/demokrasitakibi/data/mahalleler.json` | İlçe başına mahalle listeleri |
| `src/demokrasitakibi/mahalle.py` | Metinden mahalle çıkarma |
| `src/demokrasitakibi/depo.py` | SQLite havuz: `karar`, `karar_mahalle` ve `halk_ozeti` tabloları |
| `src/demokrasitakibi/topla.py` | Toplama hattı: listele → indir → metin (gerekirse OCR) → mahalle → Halk Özeti → kaydet |
| `src/demokrasitakibi/ozet/` | Halk Özeti motoru: istem, denetim, model sağlayıcıları (Ollama, OpenAI uyumlu, Anthropic) |
| `src/demokrasitakibi/site.py` | Havuzdan site için JSON dışa aktarma |
| `site/index.html` | Mahalle odaklı web sayfası |

## Yeni belediye eklemek

1. `adapters/` altında `Adaptor` sınıfından türeyen bir sınıf yazın (`kararlari_listele` metodu `Karar` nesneleri döndürür).
2. `adapters/__init__.py` içindeki `ADAPTORLER` sözlüğüne ekleyin.
3. `data/belediyeler.json` içinde belediyenin `adaptor` alanını doldurun, `durum` alanını güncelleyin.
4. Sahte yanıtla bir test ekleyin (`tests/test_adaptorler.py` örneklerine bakın).

Aynı yazılım altyapısını kullanan belediyeler aynı adaptörü `ayarlar` alanıyla paylaşabilir.

## Kökeni

Bu proje, yalnızca Tuzla için yapılmış [demokrasitakip](https://github.com/ramazansubasi/demokrasitakip) denemesinin genelleştirilmiş halidir. Tuzla API'si, PDF okuma ve mahalle kalıpları oradan taşındı.

## Lisans

MIT. Bkz. [LICENSE](LICENSE).

`tohum/konum/` altındaki sınırlar MIT kapsamında değildir: mahalle, ilçe ve yer sınırları OpenStreetMap'ten (ODbL);
`"s": "abb"` taşıyan Ankara mahalleleri [Ankara Büyükşehir Belediyesi, Şeffaf Ankara](https://seffaf.ankara.bel.tr/)
verisidir ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.tr)), sadeleştirilerek alınmıştır.
`"s": "thv"` taşıyan 8 İstanbul mahallesi [ttezer/turkiye-harita-verisi](https://github.com/ttezer/turkiye-harita-verisi)
deposundandır; depo bu sınırların ilk kaynağını ve lisansını belirtmiyor.
