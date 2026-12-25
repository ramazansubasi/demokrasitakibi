"""Buluttan açılmayan İzmir kaynaklarını (Konak, Karabağlar, Tire, Gaziemir) Türkiye'deki runner'da indirir.

    python belge-indir/izmir.py cikti/

Çıktı herkese açık depoda paket olarak durduğu için şifrelenir: anahtar yalnız toplamayı başlatanda.
"""
import concurrent.futures as cf
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from demokrasitakibi import http  # noqa: E402

BURASI = os.path.dirname(os.path.abspath(__file__))
CIKTI = sys.argv[1]
os.makedirs(CIKTI, exist_ok=True)
N = int("EACEC0017E1BDB1C21CF01924A5A1E2A63BD714F762D12F43251813A680E9890ABE35B7830F2B8E3096E05B8C0E48B86BC571DBEDCB0F28202B3B5D51FBD2D8EF91E088FE412EEC8D6F4D69E393F22E465D0918478C1B07B7A067ACDC730502292ABB611C15A4726F47182F81034FA4347BA2193F4797833DBC3B2249C613F210D44C98C49F1AF68764D728782D5ECD4331175393A88CA6DC389593C3B5D5104F94F088729DFFF749C4FC163547382968A23F9437AC26BC587E2A9FA6A2814594235A9A9456C5129C1C9DE7F1D24BD274567F13F5586DEB04341233D9C179CF46754977037930DCA0F297FA50A71EE4DAD743FB66BCA3F348B074A44FA42FA84F01A8D6D6DFB8D5C9278DB1A21EF7497DF7BA736F58E48E468B4C24C2875AAB65AE655695E1A8D1C86F07025988602F8056C890E227F92047BB72880CB9F508C529AAE81FD3BB6D54C10F4F31CA7EAECC212412D3144FB0A145AF909DCEF1B25A5D9C7EF25EAAF2365211CF11DA96F8F231E5E45A659E3FB8BD243BE6FA0A345", 16)
SINIR = time.time() + 150 * 60


def don(f, n=5):
    for i in range(n):
        try:
            return f()
        except Exception as e:  # noqa: BLE001
            hata = str(e)[-200:]
            time.sleep(2 + 4 * i)
    raise RuntimeError(hata)


def innosa(taban, z):
    s = taban + "/api/SorgulamaIslemleri/"
    gunler = don(lambda: http.get_json(s + "KararTarihBilgileri?TurId=2"))["Data"][1:]
    amerikan = any(int(g["Tarih"].split("/")[1]) > 12 for g in gunler if "/" in g["Tarih"])
    liste, eksik = [], []
    for g in gunler:
        a = [int(x) for x in re.split(r"[./]", g["Tarih"])]
        ay, gun = (a[0], a[1]) if amerikan else (a[1], a[0])
        t = f"{a[2]:04d}-{ay:02d}-{gun:02d}"
        var = {}
        for atla in range(0, 5000, 100):
            m = json.dumps({"KararTarihi": t, "KararNo": -1, "TurId": 2})

            def al():
                d = http.post_json(s + "KararBilgileri", {"Skip": atla, "Take": 100, "RequireTotalCount": True, "CustomModel": m})
                if d["Data"] is None:
                    raise ValueError(d["Mesaj"])
                return d["Data"]
            try:
                d = don(al, 3)
            except RuntimeError as e:
                eksik.append([t, atla, str(e)])
                break
            var |= {x["Id"]: x for x in d}
            if len(d) < 100:
                break
        if len(var) != g["ToplamKararSayisi"]:
            eksik.append([t, len(var), g["ToplamKararSayisi"]])
        liste += var.values()
    print(taban, len(liste), "eksik", eksik, flush=True)

    def detay(x):
        if time.time() > SINIR:
            return None
        try:
            return {**x, "D": don(lambda: http.get_json(s + f"KararBilgileriDetay?Id={int(x['Id'])}"))["Data"]}
        except Exception as e:  # noqa: BLE001
            return {**x, "hata": str(e)}
    with cf.ThreadPoolExecutor(3) as p:
        sonuc = list(p.map(detay, liste))
    ad = urllib.parse.urlparse(taban).hostname
    z(ad + ".json", json.dumps({"eksik": eksik, "kararlar": sonuc}, ensure_ascii=False).encode())
    print(ad, "detay", sum(bool(x and x.get("D")) for x in sonuc), "/", len(liste), flush=True)


def innosa_eksik(taban, z):
    """Tarihi bozuk karar, listenin bütün sayfasını hataya düşürüyor. "HEPSİ" listesi numaraya göre sıralı okunur, hata
    veren satırlar ikiye bölünerek bulunur; o satırların kararı, iki komşusunun arasındaki numaralardan ayrıntısıyla alınır."""
    s = taban + "/api/SorgulamaIslemleri/"
    m = json.dumps({"KararTarihi": "HEPSİ", "KararNo": -1, "TurId": 2})
    sira = json.dumps([{"selector": "Id", "desc": False}])
    toplam = [0]

    def al(atla, adet):
        d = http.post_json(s + "KararBilgileri", {"Skip": atla, "Take": adet, "RequireTotalCount": True, "CustomModel": m, "Sort": sira})
        if d["Data"] is None:
            raise ValueError(d["Mesaj"])
        toplam[0] = max(toplam[0], d.get("TotalCount") or 0)
        return [int(x["Id"]) for x in d["Data"]]

    satir, istek = {}, [0]

    def parca(atla, adet):
        istek[0] += 1
        if time.time() > SINIR or istek[0] > 4000:
            return
        try:
            v = al(atla, adet)
            satir.update(dict(enumerate(v, atla)))
        except Exception as e:  # noqa: BLE001
            if adet == 1:
                satir[atla] = str(e)[:80]
                return
            time.sleep(0.2)
            parca(atla, adet // 2)
            parca(atla + adet // 2, adet - adet // 2)
    son = sum(g["ToplamKararSayisi"] for g in don(lambda: http.get_json(s + "KararTarihBilgileri?TurId=2"))["Data"])
    for atla in range(0, son, 128):
        parca(atla, 128 if atla + 128 <= son else son - atla)
    iyi = sorted((k, v) for k, v in satir.items() if isinstance(v, int))
    kotu = [k for k, v in satir.items() if not isinstance(v, int)]
    ad = urllib.parse.urlparse(taban).hostname
    print(ad, "toplam", son, toplam, "iyi", len(iyi), "hatalı", len(kotu), "istek", istek, flush=True)
    ara = {}
    for k in kotu:
        a = max((v for i, v in iyi if i < k), default=0)
        b = min((v for i, v in iyi if i > k), default=0)
        ara.setdefault((a, b), []).append(k)
    print("aralık", len(ara), [(a, b, len(v)) for (a, b), v in ara.items()][:60], flush=True)
    kararlar = []
    for (a, b), v in ara.items():
        if not a or not b or b - a > 12000:
            continue
        for n in range(a + 1, b):
            if time.time() > SINIR:
                break
            try:
                d = don(lambda: http.get_json(s + f"KararBilgileriDetay?Id={n}"), 2)["Data"]
            except Exception:  # noqa: BLE001
                continue
            if d and (d.get("KararNoTumu") or d.get("Karar") or d.get("KararinOzu")):
                kararlar.append({"Id": n, "ara": [a, b, len(v)], "D": d})
    z(ad + "-eksik.json", json.dumps({"hatali": kotu, "satir": iyi, "kararlar": kararlar}, ensure_ascii=False).encode())
    print(ad, "ayrıntı", len(kararlar), flush=True)


def tire(z):
    satirlar = []
    for tur in ("MeclisKararlari", "MeclisKararOzetleri"):
        gorulen = set()
        for n in range(1, 200):
            s = don(lambda: http.get_text(f"https://www.tire.bel.tr/tr/Kurumsal/{tur}?page={n}"))
            yeni = 0
            for tr in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", s):
                u = re.search(r'href="(/YuklenenDosyalar/[^"]+)"', tr)
                if u and u.group(1) not in gorulen:
                    gorulen.add(u.group(1))
                    yeni += 1
                    h = [html.unescape(re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", tr)]
                    satirlar.append([tur, *h[:3], "https://www.tire.bel.tr" + html.unescape(u.group(1))])
            if not yeni:
                break
    z("tire.json", json.dumps(satirlar, ensure_ascii=False).encode())
    print("tire", len(satirlar), flush=True)
    belgeler([x[-1] for x in satirlar], z, "tire")


def belgeler(urls, z, ad):
    hata = []

    def al(u):
        if time.time() > SINIR:
            hata.append([u, "süre"])
            return
        try:
            z(hashlib.sha1(u.encode()).hexdigest(), don(lambda: http.get(u, tries=1, timeout=90), 4))
        except Exception as e:  # noqa: BLE001
            hata.append([u, str(e)[-150:]])
    with cf.ThreadPoolExecutor(2) as p:
        list(p.map(al, urls))
    z(ad + "-hata.json", json.dumps(hata, ensure_ascii=False).encode())
    print(ad, len(urls), "hata", len(hata), hata[:2], flush=True)


def sifrele(kaynak, hedef):
    r = os.urandom(380)
    anahtar = hashlib.sha256(r).digest()
    with open(kaynak, "rb") as g, open(hedef, "wb") as c:
        c.write(pow(int.from_bytes(r, "big"), 65537, N).to_bytes(384, "big"))
        for i in range(1 << 30):
            b = g.read(1 << 22)
            if not b:
                break
            k = hashlib.shake_256(anahtar + i.to_bytes(8, "big")).digest(len(b))
            c.write((int.from_bytes(b, "big") ^ int.from_bytes(k, "big")).to_bytes(len(b), "big"))


import threading  # noqa: E402

kilit = threading.Lock()
gecici = CIKTI + ".zip"
with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED) as arsiv:
    def yaz(ad, veri):
        with kilit:
            arsiv.writestr(ad, veri)
    urls = open(os.path.join(BURASI, "liste.txt.izmir"), encoding="utf-8").read().split("\n")
    gruplar = {}
    for u in filter(None, urls):
        gruplar.setdefault(urllib.parse.urlparse(u).hostname, []).append(u)
    isler = [lambda: innosa("https://ebelediye.konak.bel.tr/ebelediye", yaz),
             lambda: innosa("https://kbweb2.karabaglar.bel.tr/ebelediye", yaz), lambda: tire(yaz),
             *[lambda h=h, v=v: belgeler(v, yaz, h) for h, v in gruplar.items()]]
    if sys.argv[2:] == ["eksik"]:
        isler = [lambda: innosa_eksik("https://ebelediye.konak.bel.tr/ebelediye", yaz),
                 lambda: innosa_eksik("https://kbweb2.karabaglar.bel.tr/ebelediye", yaz)]
    with cf.ThreadPoolExecutor(8) as p:
        for f in [p.submit(i) for i in isler]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                print("HATA", repr(e)[:300], flush=True)
sifrele(gecici, os.path.join(CIKTI, "izmir.bin"))
os.remove(gecici)
