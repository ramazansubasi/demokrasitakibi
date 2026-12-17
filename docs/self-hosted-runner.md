# Türkiye'deki self-hosted runner

Bazı belediye siteleri yalnızca Türkiye IP'lerinden açılıyor (Pendik, Zeytinburnu, Esenler; ayrıntı:
[istanbul-envanter.md](istanbul-envanter.md)). GitHub'ın kendi sunucuları ABD'de olduğu için bu kaynaklar
Türkiye'deki bir bilgisayarda, GitHub Actions **self-hosted runner** olarak toplanır. Halk Özetleri
bu iş akışında yazılmaz; her sabah 04:00'teki görevle yazılır.

## Gece akışı

1. `topla.yml` (GitHub, Ubuntu, 06:00): Türkiye kaynakları hariç tüm belediyeler (`topla --hepsi`).
2. `turkiye.yml` (bu makine): 1. iş bitince başlar. Havuzu Actions önbelleğinden alır,
   `topla --turkiye` ile Türkiye kaynaklarını ekler ve havuzu önbelleğe geri kaydeder.
3. `site.yml`: her iki işten sonra siteyi havuzdan yeniden üretir; yeni özetler sitede görünür.

4. `denetle.yml` (her pazar): kaynak listeleri havuzla yıl yıl karşılaştırılır. Bulut kaynakları
   GitHub'ın sunucusunda, Türkiye kaynakları bu makinede (`denetle --turkiye`); havuzu yalnız okur.
   Eksik çıkan eski kararlar için `turkiye.yml` elle `tam` seçeneğiyle başlatılır (`topla --tam`).

İki iş aynı `havuz` eşzamanlılık grubunda olduğu için havuzu aynı anda yazmaz. Makine kapalıysa
2. iş kuyrukta bekler (GitHub en fazla 24 saat bekletir), site yine Ubuntu toplamasıyla güncellenir.
**Makine gece ve gündüz açık kalmalı**; uyku modu kapalı olmalı.

## Kurulum (Windows)

Gerekenler: Python 3.12, Git for Windows, `zstd`
(önbellek arşivi; `PATH`'te olmalı), Türkçe OCR için isteğe bağlı Tesseract. RAR açmak için
Windows'un kendi `tar` aracı (libarchive); açamadığı arşivler için kuruluysa 7-Zip kullanılır.

Runner'ı kaydetmek için depo yöneticisinin `gh` oturumu gerekir:

```
$tok = gh api -X POST repos/ramazansubasi/demokrasitakibi/actions/runners/registration-token --jq .token
cd C:\actions-runner
.\config.cmd --url https://github.com/ramazansubasi/demokrasitakibi --token $tok `
  --name turkiye-1 --labels turkiye --unattended --replace
```

Runner kullanıcı oturumuyla, oturum açılınca başlayan bir zamanlanmış görevle çalışır
(`run.cmd`); yönetici yetkisi gerekmez.

## Güvenlik

Depo herkese açık. Fork'lardan gelen PR'lar bu makinede kod çalıştıramasın diye:

- `turkiye.yml` yalnızca `workflow_run` ve elle başlatmayla çalışır, PR'larla çalışmaz.
- Depo ayarında dış katkıcıların tüm iş akışları onay gerektirir
  (Settings → Actions → General → "Require approval for all external contributors").
- Runner yalnızca `turkiye` etiketli işleri alır.
