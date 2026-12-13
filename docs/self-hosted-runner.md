# Türkiye'deki self-hosted runner

Bazı belediye siteleri yalnızca Türkiye IP'lerinden açılıyor (Pendik, Zeytinburnu, Esenler; ayrıntı:
[istanbul-envanter.md](istanbul-envanter.md)). GitHub'ın kendi sunucuları ABD'de olduğu için bu kaynaklar
Türkiye'deki bir bilgisayarda, GitHub Actions **self-hosted runner** olarak toplanır. Aynı makine
Halk Özetlerini yerel modelle (Ollama) yazar.

## Gece akışı

1. `topla.yml` (GitHub, Ubuntu, 06:00): Türkiye kaynakları hariç tüm belediyeler (`topla --hepsi`).
2. `turkiye.yml` (bu makine): 1. iş bitince başlar. Havuzu Actions önbelleğinden alır,
   `topla --turkiye` ile Türkiye kaynaklarını ekler, `ozetle --sure 960` ile en fazla 16 saat
   özet yazar (yeniden eskiye) ve havuzu önbelleğe geri kaydeder.
3. `site.yml`: her iki işten sonra siteyi havuzdan yeniden üretir; yeni özetler sitede görünür.

İki iş aynı `havuz` eşzamanlılık grubunda olduğu için havuzu aynı anda yazmaz. Makine kapalıysa
2. iş kuyrukta bekler (GitHub en fazla 24 saat bekletir), site yine Ubuntu toplamasıyla güncellenir.
**Makine gece ve gündüz açık kalmalı**; uyku modu kapalı olmalı.

Ayarlar (depo → Settings → Secrets and variables → Actions → Variables):

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `DT_OZET_MODEL` | `gemma3:4b` | Ollama modeli (bu makinede 12b belleğe sığmıyor, aşağıya bakın) |
| `DT_OZET_DAKIKA` | `0` | Gece başına yerel modelle özet süresi (dakika); `0` özet yazmaz. Halk Özetleri artık Claude tarafından yazıldığı için varsayılan kapalı |

## Kurulum (Windows)

Gerekenler: Python 3.12, Git for Windows, [Ollama](https://ollama.com/download), `zstd`
(önbellek arşivi; `PATH`'te olmalı), Türkçe OCR için isteğe bağlı Tesseract. RAR açmak için
Windows'un kendi `tar` aracı (libarchive) yeterli.

```
ollama pull gemma3:4b
```

Runner'ı kaydetmek için depo yöneticisinin `gh` oturumu gerekir:

```
$tok = gh api -X POST repos/ramazansubasi/demokrasitakibi/actions/runners/registration-token --jq .token
cd C:\actions-runner
.\config.cmd --url https://github.com/ramazansubasi/demokrasitakibi --token $tok `
  --name turkiye-1 --labels turkiye --unattended --replace
```

Runner kullanıcı oturumuyla, oturum açılınca başlayan bir zamanlanmış görevle çalışır
(`run.cmd`); yönetici yetkisi gerekmez. Ollama da oturum açılınca başlar.

## Güvenlik

Depo herkese açık. Fork'lardan gelen PR'lar bu makinede kod çalıştıramasın diye:

- `turkiye.yml` yalnızca `workflow_run` ve elle başlatmayla çalışır, PR'larla çalışmaz.
- Depo ayarında dış katkıcıların tüm iş akışları onay gerektirir
  (Settings → Actions → General → "Require approval for all external contributors").
- Runner yalnızca `turkiye` etiketli işleri alır.

## Hız (3 Aralık 2026 ölçümü)

Makine: Xeon E-2224G (4 çekirdek), 16 GB RAM, Quadro P620 (2 GB). İkisi de tamamen işlemcide çalışıyor:

| Model | İstem işleme | Üretim | Karar başına |
|---|---|---|---|
| `gemma3:12b` | 2,7 token/sn | 1,9 token/sn | 10–20 dk; zaman aşımı. Model 8,4 GB, RAM doluyor ve diske taşıyor |
| `gemma3:4b` | 66 token/sn | 5,7 token/sn | ~1,5 dk (Zeytinburnu'nda 4 kararın 4'ü denetimden geçti) |

`gemma3:4b` ile gece başına 16 saatte ~600 karar. 12b ve üstü için en az 32 GB RAM ya da 12 GB+ belleği olan
bir ekran kartı gerekir.
