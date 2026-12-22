# Halk Özeti yazım kılavuzu

Halk Özeti, bir meclis kararını mahallede oturan birinin tek okumada anlayacağı şekilde anlatır. Bu kılavuz özet motorunun (yerel açık model) istem metnine temel olacak.

## Kural: muğlak değil, somut yaz

Kararın resmî metninde geçen **adları, yerleri ve sayıları** özete taşı:

- Sokak, cadde, park, bina adı ve kapı numarası
- Ada / parsel numarası
- Metrekare, kat sayısı, araç sayısı, kapasite (ör. "60 çocukluk")
- Tutar (TL) ve süre (ör. "5 yıllığına", "Mart 2027'de başlayacak")
- Kim adına isim verildiği
- Kararda adı geçen kişiler: seçilen ya da görevlendirilen üyeler, yetki verilen başkan, başvuran ya da teklif veren kişi, taşınmaz sahibi (ad ve soyadıyla; kişi adları 250 karakter sınırına sayılmaz). Toplantıya katılan üyelerin listesi ve kararın altındaki imzalar bu kapsamda değildir.

| Yazma | Yaz |
|---|---|
| Mahalleye yeni bir park ya da oyun alanı yapılması kararlaştırıldı. | Mahallendeki Gül Sokağı'na 2.400 m²'lik Şifa Parkı yapılacak. |
| Parselin plandaki kullanımı değişti. | Zambak Sokağı'ndaki 1195 ada 15 parselde bina yüksekliği 5 kattan 8 kata çıktı. |
| Sokakta düzenleme yapıldı. | Çınar Sokağı, Cumhuriyet Caddesi yönüne tek yön yapıldı. |
| Taslakta ücret 500 TL; Meclis'te kesinleşince ödenecek. | Belediye meclisi ücretin ödenmesini kabul etti; tutarı TBMM'nin bütçesi belirleyecek, tasarıda 500 TL yazıyor. |
| Komisyona 3 meclis üyesi seçildi. | Çevre Komisyonu'na Ayşe Kara, Mehmet Ak ve Can Er seçildi. |

## Yapı

1. Tek cümle esas, en fazla 2 cümle ve 250 karakter: nerede ne değişiyor?
2. Mahalleliye etkisi (ne zaman, kimi etkiliyor, yapılması gereken bir şey var mı) yalnızca metinde yazıyorsa eklenir; amaç ya da fayda yorumu yazılmaz.
3. Günlük Türkçe; hukuk dili, kanun/madde atfı, belediye adı, karar no ve tarih yok; aynı bilgi iki kez yazılmaz.
4. İmar planı askıdaysa itiraz süresinin son gününü yaz.
5. "Meclis" tek başına belediye meclisi diye anlaşılır. Türkiye Büyük Millet Meclisi kastediliyorsa "TBMM" yaz. Sonuç TBMM'nin ya da başka bir kurumun işlemine bağlıysa önce belediye meclisinin kararını (kabul / ret), sonra neyin beklendiğini söyle; tasarıdaki tutarı kesinleşmiş gibi verme.
6. Özet karar anıyla özdeştir: kararın alındığı gün bilinenlerle yazılır, sonraki gelişmeler (yasanın çıkması, planın onaylanması, işin bitmesi) eklenmez. O gün belli olmayan şey "henüz görüşülmedi", "kabul edilince kesinleşecek" diye anlatılır.

## Sınırlar

- Metinde olmayan bilgiyi uydurma. Metinde sokak adı yoksa genel ifade kullan ve bunu kayıtta işaretle (`ozet_belirsiz: true`).
- Yorum ya da siyasi değerlendirme ekleme. Karar oy çokluğuyla alındıysa "(oy çokluğuyla)" ekle; oybirliğini yazma.
- Sayıları metindekiyle birebir aynı ver; yuvarlama yapma.
