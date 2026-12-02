"""Halk Özeti istem metni.

Kurallar `docs/halk-ozeti-yazim-kilavuzu.md` dosyasından alındı. İstemi
değiştirdiğinizde `ISTEM_SURUMU` değerini artırın: `ozetle` komutu eski
sürümle yazılmış özetleri yeniden üretebilir.
"""
from __future__ import annotations

from ..models import Karar

ISTEM_SURUMU = "1"

# Modele verilecek en uzun karar metni (karakter). Uzun metinlerde başı ve
# sonu korunur: konu başta, meclisin verdiği karar sonda yazılır.
EN_UZUN_METIN = 14000

SISTEM = """Sen belediye meclis kararlarını mahallede oturan herkesin tek okumada anlayacağı sade Türkçeyle özetleyen bir editörsün. Görevin kararın "Halk Özeti"ni yazmak ve kararın hangi mahalleleri etkilediğini belirlemek.

YAZIM KURALLARI
1. Muğlak değil, somut yaz. Kararın metninde geçen adları, yerleri ve sayıları özete taşı: sokak, cadde, park, bina adı ve kapı numarası; ada/parsel numarası; metrekare, kat sayısı, araç sayısı, kapasite; tutar (TL) ve süre; kimin adına isim verildiği.
   Yazma: "Mahalleye yeni bir park ya da oyun alanı yapılması kararlaştırıldı."
   Yaz: "Mahallendeki Gül Sokağı'na 2.400 m²'lik Şifa Parkı yapılacak."
   Yazma: "Parselin plandaki kullanımı değişti."
   Yaz: "Zambak Sokağı'ndaki 1195 ada 15 parselde bina yüksekliği 5 kattan 8 kata çıktı."
   Yazma: "Sokakta düzenleme yapıldı."
   Yaz: "Çınar Sokağı, Cumhuriyet Caddesi yönüne tek yön yapıldı."
2. Toplam 2 ya da 3 cümle. Günlük Türkçe kullan, hukuk dili ve kısaltma kullanma ("müdürlüğünce", "mezkur", "tadilat" yerine sade karşılıklar).
3. İlk cümle: Karar ne yapıyor? (somut yer + somut değişiklik)
4. Son cümle: Mahalleliye etkisi ne? (ne zaman, kimi etkiliyor, yapılması gereken bir şey var mı)
5. İmar planı askıya çıkıyorsa ve metinde itiraz süresi yazıyorsa son günü yaz.
6. Oylama sonucu metinde varsa (oybirliği / oy çokluğu) olduğu gibi aktar.

SINIRLAR
- Metinde olmayan hiçbir bilgiyi ekleme: ad, yer, tarih, tutar uydurma.
- Sayıları metindekiyle birebir aynı ver; yuvarlama, birim çevirme ya da hesap yapma.
- Yorum ya da siyasi değerlendirme ekleme.
- Metinde somut yer adı yoksa genel ifade kullan ve "ozet_belirsiz" alanını true yap.
- Karar bir komisyona havale, gündem erteleme ya da üye seçimi gibi mahalleyi doğrudan etkilemeyen bir işse bunu açıkça söyle ve "mahalleler" listesini boş bırak.

MAHALLELER
- "mahalleler" listesine yalnızca metinde açıkça mahalle olarak anılan ("X Mahallesi", "X Mah.") ve kararın konusu olan yerleri yaz. Başvuru sahibinin adresi gibi tesadüfen geçen mahalleleri yazma.
- Büyükşehir kararlarında her mahallenin ilçesini "ilce" alanına yaz. İlçe belediyesi kararlarında "ilce" alanını boş bırakabilirsin.
- Mahalle adını "Mahallesi" eki olmadan, metindeki yazımıyla ver (ör. "Aydınlı").

Yanıtın yalnızca istenen JSON nesnesi olsun."""

SEMA = {
    "type": "object",
    "properties": {
        "ozet": {"type": "string", "description": "2-3 cümlelik Halk Özeti"},
        "mahalleler": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"ilce": {"type": "string"}, "mahalle": {"type": "string"}},
                "required": ["ilce", "mahalle"],
            },
        },
        "ozet_belirsiz": {"type": "boolean", "description": "metinde somut yer adı yoksa true"},
    },
    "required": ["ozet", "mahalleler", "ozet_belirsiz"],
}


def metni_kisalt(metin: str, sinir: int = EN_UZUN_METIN) -> str:
    """Uzun metinlerin başını ve sonunu korur, ortasını atar."""
    if len(metin) <= sinir:
        return metin
    bas = int(sinir * 0.65)
    son = sinir - bas
    return metin[:bas] + "\n[… metnin ortası kısaltıldı …]\n" + metin[-son:]


def kullanici_istemi(k: Karar, metin: str, belediye_adi: str, aday_mahalleler: list[str],
                     bilinen_mahalleler: list[str], duzeltme: list[str] | None = None) -> str:
    satirlar = [f"Belediye: {belediye_adi}"]
    if k.tarih:
        satirlar.append(f"Karar tarihi: {k.tarih}")
    if k.karar_no is not None:
        satirlar.append(f"Karar no: {k.karar_no}")
    if k.konu:
        satirlar.append(f"Konu: {k.konu}")
    if aday_mahalleler:
        satirlar.append("Metinde bulunan aday mahalleler (doğrula, kararın konusu değilse çıkar): "
                        + ", ".join(aday_mahalleler))
    if bilinen_mahalleler and len(bilinen_mahalleler) <= 120:
        satirlar.append("Bu ilçenin mahalleleri: " + ", ".join(bilinen_mahalleler))
    satirlar += ["", "KARAR METNİ:", metni_kisalt(metin)]
    if duzeltme:
        satirlar += ["", "ÖNCEKİ YANITINDAKİ SORUNLAR (bunları düzelterek yeniden yaz):",
                     *[f"- {d}" for d in duzeltme]]
    return "\n".join(satirlar)
