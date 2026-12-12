"""liste.txt'deki belgeleri indirir (Türkiye'deki runner'da; bazı belediye siteleri yurtdışını engelliyor).

    python belge-indir/indir.py belge-indir/liste.txt cikti/

Her dosya sha1(url)[:16] + uzantı adıyla kaydedilir; cikti/dizin.json url → dosya adı/hata tutar.
"""
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request

liste, cikti = sys.argv[1], sys.argv[2]
os.makedirs(cikti, exist_ok=True)
dizin = {}
urls = [u.strip() for u in open(liste, encoding="utf-8") if u.strip()]
for i, url in enumerate(urls, 1):
    uzanti = os.path.splitext(urllib.parse.urlparse(url).path)[1][:6] or ".bin"
    ad = hashlib.sha1(url.encode()).hexdigest()[:16] + uzanti
    guvenli = urllib.parse.quote(url, safe=":/?&=%#+@,;~")
    for deneme in range(3):
        try:
            istek = urllib.request.Request(guvenli, headers={"User-Agent": "Mozilla/5.0 (demokrasitakibi)"})
            with urllib.request.urlopen(istek, timeout=90) as r:
                veri = r.read()
            open(os.path.join(cikti, ad), "wb").write(veri)
            dizin[url] = {"dosya": ad, "boyut": len(veri)}
            break
        except Exception as e:  # noqa: BLE001
            dizin[url] = {"hata": str(e)[:200]}
            time.sleep(3)
    if i % 50 == 0:
        print(i, "/", len(urls), flush=True)
json.dump(dizin, open(os.path.join(cikti, "dizin.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("indirilen", sum("dosya" in v for v in dizin.values()), "hata", sum("hata" in v for v in dizin.values()))
