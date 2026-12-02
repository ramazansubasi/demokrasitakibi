# İstanbul kaynak envanteri

Her belediyenin meclis kararlarını nerede ve hangi biçimde yayımladığı. Bu tablo
`src/demokrasitakibi/data/belediyeler.json` ile birlikte güncellenir.

Durum değerleri: **çalışıyor**, **adaptör var (doğrulanmadı)**, **incelendi** (kaynak bulundu, adaptör yok), **incelenmedi**, **yayımlamıyor**.

| Belediye | Site | Kaynak / biçim | Durum |
|---|---|---|---|
| İBB | ibb.istanbul | Strapi JSON API `webapi.ibb.istanbul/api/meclis-kararlari`; 31.489 karar (2010–12.11.2026), tam metin HTML (`detay`), PDF yok | adaptör var (API incelendi, toplama denenmedi) |
| Tuzla | tuzla.bel.tr | JSON API `/api/public/kurumsal/meclis-encumen/meclis-kararlari`, PDF ekler | çalışıyor |

İBB kararları ilçe ve mahalle adlarını açıkça yazar ("Fatih İlçesi, Karagümrük Mahallesi"); mahalle eşleştirmede önce ilçe tespit edilmeli.

Kalan 38 ilçe henüz incelenmedi. Liste için `python -m demokrasitakibi belediyeler`.

## İnceleme notları için şablon

- **Karar sayfası:** adres
- **Biçim:** JSON API / HTML liste + PDF / yalnızca PDF / taranmış PDF / e-belediye portalı
- **Kapsam:** hangi yıldan beri, eksik dönemler
- **Ortak altyapı:** başka belediyelerle aynı yazılım mı (aynı adaptör kullanılabilir mi)
