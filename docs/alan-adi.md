# Siteyi kendi alan adına taşıma

Site şu an `https://ramazansubasi.github.io/demokrasitakibi/` adresinde, GitHub Pages'te, `site.yml` iş akışıyla yayınlanıyor. Taşıma sırasında barındırma değişmez: aynı Pages sitesine özel bir alan adı bağlanır.

## Kod tarafı (hazır)

- Sayfa yalnız göreli yollar kullanır (`veri/...`, `favicon.svg`, `#karar/<id>`), bu yüzden hangi adreste açılırsa açılsın çalışır. Paylaşım linkleri `location.href` üzerinden kurulur, yeni adresle kendiliğinden üretilir.
- Mutlak adres gereken yerler (sosyal medya önizlemesi `og:image`/`og:url`, kanonik link, `robots.txt`, `sitemap.xml`) yayın sırasında `python -m demokrasitakibi site --adres <adres>` ile yazılır.
- `site.yml` adresi `actions/configure-pages` çıktısından (`base_url`) alır: Pages ayarlarına alan adı girildiği anda bir sonraki yayın yeni adresle çıkar. Elle vermek için depo değişkeni `SITE_ADRESI` tanımlanabilir.
- Yayın GitHub Actions ile yapıldığı için depoya `CNAME` dosyası koymak gerekmez; GitHub bu yöntemde o dosyayı yok sayar. Alan adı Pages ayarından (ya da API'den) girilir.

## Adımlar

1. **Alan adını seç ve satın al** (ör. `nekarar.com`). Kayıt firması fark etmez; DNS kayıtlarını düzenleyebilmek yeterli.
2. **Alan adını GitHub hesabında doğrula** (önerilir, başkasının aynı alan adını başka bir Pages sitesine bağlamasını engeller): GitHub → Settings → Pages → *Add a domain*. GitHub'ın verdiği `TXT` kaydını (`_github-pages-challenge-ramazansubasi.<alan adı>`) DNS'e ekle, *Verify*'a bas.
3. **DNS kayıtlarını ekle** (kayıt firmasının paneli):

   | Tür | Ad | Değer |
   |---|---|---|
   | A | @ | 185.199.108.153 |
   | A | @ | 185.199.109.153 |
   | A | @ | 185.199.110.153 |
   | A | @ | 185.199.111.153 |
   | AAAA | @ | 2606:50c0:8000::153 |
   | AAAA | @ | 2606:50c0:8001::153 |
   | AAAA | @ | 2606:50c0:8002::153 |
   | AAAA | @ | 2606:50c0:8003::153 |
   | CNAME | www | ramazansubasi.github.io |

   `@` üzerinde başka A/AAAA/ALIAS kaydı (ör. firmanın park sayfası) kalmamalı; kalırsa HTTPS sertifikası çıkmaz. Adresler: [GitHub belgesi](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site).
4. **Pages'e alan adını gir**: depo → Settings → Pages → *Custom domain* → `nekarar.com` → Save. (API: `gh api -X PUT repos/ramazansubasi/demokrasitakibi/pages -f cname=nekarar.com`.)
5. **HTTPS**: DNS yayıldıktan sonra (birkaç dakika ile 24 saat) GitHub sertifikayı kendisi alır; ardından *Enforce HTTPS* işaretlenir.
6. **Yeniden yayınla**: `Siteyi yayınla` iş akışını bir kez çalıştır; önizleme, kanonik adres ve sitemap yeni adresle yazılır.
7. **Kontrol**: `https://nekarar.com/`, `https://www.nekarar.com/` (apex'e yönlenir) ve eski `https://ramazansubasi.github.io/demokrasitakibi/#karar/<id>` linki (yeni adrese yönlenir, `#karar/...` kısmı tarayıcıda korunur).

## Eski adres

Özel alan adı girilince GitHub, `ramazansubasi.github.io/demokrasitakibi/...` isteklerini kendiliğinden yeni adrese yönlendirir. Bu, hesapta `ramazansubasi.github.io` adlı ayrı bir kullanıcı sitesi olmadığı sürece geçerlidir (şu an yok). Daha önce paylaşılmış `#karar/<id>` linkleri bu yüzden kırılmaz. Alan adı ileride bırakılırsa Pages ayarından silinmeli, yoksa eski adres boşa yönlenir.

## Sonraya kalanlar

- Arama motorları `#` sonrasını ayrı sayfa saymaz; şu an yalnız ana sayfa dizine girer. Mahalle ve karar sayfalarının Google'da çıkması için her mahalleye ayrı, statik bir sayfa (`/tuzla/aydintepe/` gibi) üretmek gerekir. Bu ayrı bir iştir; sitemap o zaman bu sayfaları da listeler.
- Sayfadaki marka adı 2 Ocak 2027'de "Meclis Kararı" oldu; depo adı ve adres ayrıca değişecek.
