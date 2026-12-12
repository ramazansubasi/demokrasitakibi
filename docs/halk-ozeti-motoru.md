# Halk Özeti motoru

Her meclis kararına, mahallede oturan birinin tek okumada anlayacağı kısa (tek cümle esas, en fazla 2 cümle ve 250 karakter) bir **Halk Özeti** yazar ve kararın etkilediği mahalleleri doğrular. Varsayılan olarak **kendi bilgisayarınızda çalışan açık bir model** kullanır (Ollama); hiçbir veri dışarı gönderilmez. İsterseniz barındırılan bir servisi yedek olarak tanımlayabilirsiniz.

Yazım kuralları: [halk-ozeti-yazim-kilavuzu.md](halk-ozeti-yazim-kilavuzu.md). Özetler muğlak değil somut olur: sokak, park, ada/parsel, metrekare, tutar, süre metinde nasıl geçiyorsa öyle yazılır. Sonuç (kabul, ret, erteleme) açıkça söylenir; kararda adı geçen kişiler ad ve soyadıyla yazılır.

## Hızlı başlangıç

1. Ollama'yı kurun: <https://ollama.com/download> (macOS, Windows, Linux).
2. Türkçesi iyi bir açık model indirin:

   ```
   ollama pull gemma3:12b        # varsayılan; ~8 GB bellek
   ```

   Daha zayıf makinelerde `gemma3:4b`, alternatif olarak `qwen3:8b` kullanılabilir (aşağıya bakın).

   2 Aralık 2026'da `gemma3:4b` ile gerçek İBB kararları üzerinde denendi (yalnızca CPU, karar başına birkaç dakika): sayılar doğru aktarıldı, denetim bir uydurma sayıyı yakalayıp düzelttirdi; ancak 4b model sık sık 4 cümle yazdı ve bir kez JSON'u bozdu (artık reddediliyor). Toplu üretim için 12b ya da üstü ve mümkünse GPU önerilir.
3. Projeyi kurun ve havuzdaki kararlara özet yazın:

   ```
   pip install -e .
   python -m demokrasitakibi topla istanbul-tuzla --sinir 20   # birkaç karar toplayın
   python -m demokrasitakibi ozetle --sinir 5 --kuru           # 5 kararı deneyin, kaydetmeden yazdırır
   python -m demokrasitakibi ozetle                            # özeti olmayan tüm kararlar
   python -m demokrasitakibi ozet                              # karar ve özet sayıları
   ```

Toplarken özet de yazmak için: `python -m demokrasitakibi topla istanbul-tuzla --halk-ozeti`.

## Komutlar

| Komut | Ne yapar |
|---|---|
| `ozetle` | Özeti olmayan, hata alan ya da eski istem sürümüyle yazılmış kararlara özet yazar (yeniden eskiye). |
| `ozetle istanbul-ibb --sinir 100` | Yalnızca bir belediye, en fazla 100 karar. |
| `ozetle --karar 'istanbul-tuzla:abc123' --kuru` | Tek kararı dener; sonucu JSON olarak yazdırır, havuza dokunmaz. |
| `ozetle --yeniden` | Özeti olanlar dahil hepsini yeniden yazar. |
| `topla ... --halk-ozeti` | Yeni kararları toplarken özetini de yazar. |

Hepsi `--saglayici`, `--model`, `--yedek` seçeneklerini alır.

## Ayarlar (ortam değişkenleri)

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `DT_OZET_SAGLAYICI` | `ollama` | `ollama`, `openai` (OpenAI uyumlu herhangi bir sunucu) ya da `anthropic` |
| `DT_OZET_MODEL` | `gemma3:12b` | Ollama model adı |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama başka bir makinede çalışıyorsa |
| `DT_OZET_BAGLAM` | `8192` | Bağlam uzunluğu (`num_ctx`). Uzun kararlar için Ollama'nın varsayılanı kısa kalır. |
| `DT_OZET_DUSUN` | (boş) | Qwen3 gibi "düşünen" modellerde `0` yapın: daha hızlı, aynı kalite |
| `DT_OZET_YEDEK` | (boş) | Birincil sağlayıcıya ulaşılamazsa denenecek sağlayıcı (`openai` ya da `anthropic`) |
| `DT_OZET_YEDEK_MODEL` | | Yedek sağlayıcının modeli |
| `DT_OZET_API_ADRESI` | `http://localhost:8000/v1` | `openai` sağlayıcısının adresi (vLLM, llama.cpp `llama-server`, LM Studio, barındırılan servis) |
| `DT_OZET_API_ANAHTARI` | | `openai` sağlayıcısının anahtarı |
| `ANTHROPIC_API_KEY` | | `anthropic` sağlayıcısı için |

Örnekler:

```
# Qwen3 ile, düşünme kapalı
DT_OZET_MODEL=qwen3:8b DT_OZET_DUSUN=0 python -m demokrasitakibi ozetle

# Kendi sunucunuzda vLLM / llama-server
DT_OZET_SAGLAYICI=openai DT_OZET_API_ADRESI=http://sunucu:8000/v1 DT_OZET_YEDEK_MODEL=Qwen/Qwen3-8B \
  python -m demokrasitakibi ozetle

# Yerel model esas, Ollama kapalıysa barındırılan yedek
DT_OZET_YEDEK=anthropic ANTHROPIC_API_KEY=... python -m demokrasitakibi ozetle
```

## Taranmış belgeler (OCR)

Bazı belediyeler (ör. Sultangazi) kararları taranmış PDF olarak yayınlıyor. Metin katmanı olmayan sayfalar [Tesseract](https://tesseract-ocr.github.io/) kuruluysa otomatik okunur:

```
sudo apt install tesseract-ocr tesseract-ocr-tur     # Debian/Ubuntu
brew install tesseract tesseract-lang                # macOS
```

Tesseract yoksa bu kararlar havuza yine girer, özetleri `metin_yok` olarak işaretlenir. Sonradan OCR kurup belgeleri yeniden işlediğinizde metin değiştiği için `ozetle` onları kendiliğinden yeniden dener.

## Nasıl çalışır

1. **Metin**: Kararın tam metni (İBB'de API'den, ilçelerde PDF'ten; gerekirse OCR). 14.000 karakterden uzun metinlerde baş ve son korunur; meclisin verdiği karar genellikle sondadır.
2. **İstem**: Yazım kılavuzunun kuralları, belediye adı, karar tarihi/no, konu, kalıpla bulunan aday mahalleler ve ilçenin mahalle listesi modele verilir ([`ozet/istem.py`](../src/demokrasitakibi/ozet/istem.py)). Sıcaklık 0, yanıt JSON şemasına bağlı: `ozet`, `mahalleler` (`ilce`, `mahalle`), `ozet_belirsiz`.
3. **Denetim** ([`ozet/denetim.py`](../src/demokrasitakibi/ozet/denetim.py)):
   - Özette geçen her sayı karar metninde (ya da künyesinde) geçmeli. Geçmiyorsa uydurmadır.
   - Tek cümle esas, en fazla 2 cümle ve 250 karakter (kişi adları sınıra sayılmaz); 5 ve üstü cümle reddedilir, fazlası uyarı. Yeniden yazdırmaya rağmen sınır aşılırsa baştaki cümleler tutulur (kişi adları düşecekse kısaltılmaz).
   - Kararın asıl bölümünde adı geçen kişiler ("Ad SOYAD", "Sayın Ad Soyad") özette yoksa uyarı; toplantıya katılanların listesi, komisyon raporu imzaları ve kararın altındaki imzalar sayılmaz.
   - Kanun/madde atfı, metinde yazmayan amaç ya da fayda yorumu (dolgu) ve "ücretler onaylandı" gibi içi boş sonuç uyarı sayılır; kalan dolgu cümleleri kayda geçmeden atılır.
   - Özette karar metninde geçmeyen bir ad varsa (ör. istemdeki örnek adlar) reddedilir.
   - Özetin içine JSON alan adları karışmışsa (bozuk yanıt) reddedilir.
   - Kılavuzdaki muğlak kalıplar ("bir park ya da oyun alanı", "düzenleme yapıldı", "çeşitli") ve hukuk dili ("mezkur", "istinaden") uyarı sayılır.
   - Sorun bulunursa model sorunların listesiyle bir kez daha çağrılır.
   - Sayı uydurması düzelmezse özet **kaydedilmez** (`reddedildi`); bir sonraki `ozetle` çalıştırmasında yeniden denenir.
4. **Mahalleler**: Model yalnızca karar metninde "X Mahallesi / X Mah." olarak geçen mahalleleri ekleyebilir; ilçenin resmi listesi varsa ad listede de olmalı. Model doğrulanmış bir liste verirse esas alınır (başvuru sahibinin adresi gibi tesadüfen geçen mahalleler elenir ve `elenen_adaylar` olarak kaydedilir); boş verirse kalıpla bulunanlar korunur.
5. **Büyükşehir kararları**: İBB kararları ilçe + mahalle adlarıyla gelir ("Fatih İlçesi, Karagümrük Mahallesi"). Toplayıcı önce ilçeyi, sonra o ilçenin mahallelerini kalıpla bulur (`Karar.ilce_mahalleler`). Model ilçeyi de verir; ilçe metinde geçmeli ve kayıt defterinde bulunmalı, mahalle de o ilçenin resmi listesinde olmalı. Sonuç `ilce_mahalleler` olarak yazılır ve `karar_mahalle` tablosunda **ilçe belediyesinin** (`istanbul-fatih`) mahallesine bağlanır; böylece mahalle sayfası hem ilçe hem büyükşehir kararlarını gösterir.

## Havuzda nerede

- `karar.halk_ozeti`: özet metni (web sitesi bunu gösterir); `karar.kaynak_url`: kararın resmî kaynağı.
- `karar.veri` JSON'unda `ozet_belirsiz` ve `ozet_bilgi` (model, istem sürümü, tarih, uyarılar).
- `halk_ozeti` tablosu: karar başına `durum` (`tamam`, `uyarili`, `metin_yok`, `reddedildi`, `hata`), `saglayici`, `model`, `istem_surumu`, `metin_izi`, `uyarilar`, `kaynak_url`, `uretildi`.

Kalite kontrolü için uyarılı özetler:

```
sqlite3 veri/kararlar.sqlite "SELECT karar_id, ozet, uyarilar FROM halk_ozeti WHERE durum='uyarili' LIMIT 20"
```

## İstemi değiştirmek

`ozet/istem.py` içindeki `SISTEM` metnini değiştirdiğinizde `ISTEM_SURUMU` değerini artırın. `ozetle` eski sürümle yazılmış özetleri yeniden yazar.

## Testler

`tests/test_halk_ozeti.py` gerçek bir model gerektirmez: sahte sağlayıcı ve sahte HTTP sunucusuyla istem, denetim, yeniden deneme, yedek sağlayıcı, havuz kaydı ve komut satırı sınanır.

```
pytest tests/test_halk_ozeti.py
```

## Hazır özetler (`tohum/halk-ozeti/`)

Yerel model çalışmadığında özetler başka bir yerde yazılıp (ör. Claude ile, karar metni okunarak)
`tohum/halk-ozeti/*.json` dosyalarına eklenebilir. `ice-aktar` (ya da yalnızca `ozet-ice-aktar`)
bu dosyaları okur; her özet modelden gelmiş gibi aynı denetimden geçer (metinde olmayan sayı,
cümle sayısı, metinde geçmeyen mahalle) ve `halk_ozeti` tablosuna dosyadaki model adıyla yazılır.
İstem sürümü güncel kaydedildiği için Ollama işi bu kararları yeniden özetlemez.

İlk dosyalar: Tuzla mahalleleri, karar sayısı en az olandan başlayarak (`istanbul-tuzla-01-fatih.json` …).

## Claude API ile toplu özet (`api-ozet`)

Yerel model çalışmadığında kalan kararlar Anthropic Message Batches API ile (normal fiyatın yarısı) özetlenir:
GitHub Actions → **Halk Özeti (Claude API)** iş akışı (`.github/workflows/api-ozet.yml`). Anahtar depo sırrı
`ANTHROPIC_API_KEY`'den okunur; koda ya da komut satırına yazılmaz.

- Sıra: özet dosyası olmayan ilçeler, bekleyen karar sayısı en az olandan; ilçe içinde mahalleler en az kararlıdan,
  en sonda "ilçe geneli". İlçesiz İBB kararları (`istanbul-ibb`) en sonda.
- Aynı sistem istemi (kılavuz + Tuzla örnekleri), aynı denetim (motor.py). Sorunlu yanıtlar sorunları bildirilerek
  ikinci bir toplu istekle yeniden yazılır; yine geçemeyen yazılmaz, sonraki çalıştırmada tekrar denenir.
- Sonuç: `tohum/halk-ozeti/<ilçe>-NN-<mahalle>.json`. Varsayılan model `claude-opus-5-5`, düşünme eforu `low`.
- `api-ozet --tahmin` anahtarsız maliyet tahmini verir; çalıştırma sonunda gerçek token kullanımı ve tutar yazılır.
- İş 320 dakikada toplu isteklerin bitmesini beklemeyi bırakır; kimlikleri (`msgbatch_…`) iş özetinde görünür ve
  `devam` girdisiyle sonuçları sonradan toplanabilir (29 gün saklanır).
