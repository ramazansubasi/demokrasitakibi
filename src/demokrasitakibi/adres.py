"""Sitenin yayın adresine bağlı dosyalar: paylaşım görseli/kanonik adres, robots.txt, sitemap.xml.

Sayfanın kendisi yalnız göreli yollar kullanır (veri/..., #karar/...), bu yüzden hangi alan adında
yayınlanırsa yayınlansın çalışır. Mutlak adres gereken tek yerler sosyal medya önizlemesi
(og:image, og:url), arama motorları için kanonik adres ve sitemap'tir; bunlar yayın sırasında
`site --adres https://ornek.com/` ile yazılır. Adres verilmezse index.html'e dokunulmaz.
"""
from __future__ import annotations

import re
from datetime import date
from html import escape
from pathlib import Path


def adresi_duzelt(adres: str) -> str:
    """'ornek.com', 'https://ornek.com' → 'https://ornek.com/' (her zaman / ile biter)."""
    adres = adres.strip()
    if not re.match(r"^https?://", adres):
        adres = "https://" + adres
    return adres.rstrip("/") + "/"


def _meta(html: str, ozellik: str, deger: str) -> str:
    etiket = f'<meta property="{ozellik}" content="{escape(deger)}">'
    desen = re.compile(rf'<meta property="{re.escape(ozellik)}" content="[^"]*">')
    if desen.search(html):
        return desen.sub(lambda _: etiket, html, count=1)
    return html.replace('<meta property="og:type"', etiket + '\n<meta property="og:type"', 1)


def adres_yaz(site: str | Path, adres: str, bugun: date | None = None) -> str:
    """site/ klasöründeki index.html'e mutlak adresleri yazar, robots.txt ve sitemap.xml üretir."""
    site = Path(site)
    adres = adresi_duzelt(adres)
    sayfa = site / "index.html"
    html = sayfa.read_text(encoding="utf-8")
    html = _meta(html, "og:image", adres + "apple-touch-icon.png")
    html = _meta(html, "og:url", adres)
    kanonik = f'<link rel="canonical" href="{escape(adres)}">'
    if 'rel="canonical"' in html:
        html = re.sub(r'<link rel="canonical" href="[^"]*">', lambda _: kanonik, html, count=1)
    else:
        html = html.replace('<link rel="icon"', kanonik + '\n<link rel="icon"', 1)
    sayfa.write_text(html, encoding="utf-8")
    (site / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {adres}sitemap.xml\n", encoding="utf-8")
    gun = (bugun or date.today()).isoformat()
    (site / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{escape(adres)}</loc><lastmod>{gun}</lastmod></url>\n"
        "</urlset>\n", encoding="utf-8")
    return adres
