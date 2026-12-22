"""Kararların tutulduğu ortak havuz (SQLite).

Tek dosyalık veritabanı: kurulum gerektirmez, GitHub Actions'ta önbelleğe
alınabilir ve açık veri olarak olduğu gibi paylaşılabilir.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from .metin import kucuk, metin_parmak_izi
from .models import Karar
from .tckn import karari_temizle, kisisel_sil

KARAR_MAHALLE = """
CREATE TABLE IF NOT EXISTS karar_mahalle (
    karar_id  TEXT NOT NULL REFERENCES karar(id) ON DELETE CASCADE,
    belediye  TEXT NOT NULL,
    mahalle   TEXT NOT NULL,
    PRIMARY KEY (karar_id, belediye, mahalle)
);
CREATE INDEX IF NOT EXISTS mahalle_idx ON karar_mahalle (belediye, mahalle);
"""

SEMA = KARAR_MAHALLE + """
CREATE TABLE IF NOT EXISTS karar (
    id          TEXT PRIMARY KEY,
    belediye    TEXT NOT NULL,
    kaynak_id   TEXT NOT NULL,
    tarih       TEXT,
    karar_no    INTEGER,
    baslik      TEXT,
    konu        TEXT,
    kaynak_url  TEXT,
    metin       TEXT,
    halk_ozeti  TEXT,
    veri        TEXT NOT NULL,           -- Karar'ın tamamı (JSON)
    eklendi     TEXT DEFAULT (datetime('now')),
    guncellendi TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS karar_belediye_tarih ON karar (belediye, tarih);

-- Halk Özeti'nin nasıl üretildiği: hangi model, hangi istem sürümü, hangi metinden
CREATE TABLE IF NOT EXISTS halk_ozeti (
    karar_id     TEXT PRIMARY KEY REFERENCES karar(id) ON DELETE CASCADE,
    durum        TEXT NOT NULL,          -- tamam | uyarili | metin_yok | reddedildi | hata
    ozet         TEXT,
    belirsiz     INTEGER DEFAULT 0,
    saglayici    TEXT,
    model        TEXT,
    istem_surumu TEXT,
    metin_izi    TEXT,
    uyarilar     TEXT,                   -- JSON liste
    kaynak_url   TEXT,
    uretildi     TEXT
);

-- Birçok karar içeren toplu belgeler (aylık PDF vb.): bölünüp işlendiğinde kaydedilir
CREATE TABLE IF NOT EXISTS islenen (
    belediye  TEXT NOT NULL,
    kaynak_id TEXT NOT NULL,
    tarih     TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (belediye, kaynak_id)
);

CREATE TABLE IF NOT EXISTS ayar (anahtar TEXT PRIMARY KEY, deger TEXT);
"""


class Depo:
    def __init__(self, yol: str | Path = "veri/kararlar.sqlite"):
        Path(yol).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(yol)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA secure_delete = ON")  # silinen kişisel veri dosyada da kalmasın
        self.db.create_function("iz", 1, metin_parmak_izi, deterministic=True)
        self.db.executescript(SEMA)

    def var_mi(self, karar_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM karar WHERE id = ?", (karar_id,)).fetchone() is not None

    def islendi_mi(self, belediye: str, kaynak_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM islenen WHERE belediye = ? AND kaynak_id = ?",
                               (belediye, kaynak_id)).fetchone() is not None

    def islendi(self, belediye: str, kaynak_id: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO islenen (belediye, kaynak_id) VALUES (?, ?)", (belediye, kaynak_id))

    def sil(self, karar_id: str) -> bool:
        """Bir kararı havuzdan kaldırır (ör. bölünen toplu belgenin metinsiz kaydı)."""
        with self.db:
            for tablo, alan in (("karar_mahalle", "karar_id"), ("halk_ozeti", "karar_id"), ("karar", "id")):
                n = self.db.execute(f"DELETE FROM {tablo} WHERE {alan} = ?", (karar_id,)).rowcount
        return bool(n)

    @staticmethod
    def _ad(konu, baslik) -> str:
        """Mükerrer karşılaştırması için konu/başlık: küçük harf, yalnız harf ve rakam."""
        return re.sub(r"[\W_]+", "", kucuk(konu or baslik or ""))[:120]

    def ikizi(self, k: Karar) -> str | None:
        """Aynı belediyenin aynı tarih ve karar no'lu, aynı konulu başka kaydı (ör. kaynakta iki kez
        yayımlanmış karar). Aynı tarih ve sayıda farklı konulu kayıtlar ikiz sayılmaz: bazı
        kaynaklar karar numarasını yanlış yazıyor ya da özet ve tam metni ayrı yayımlıyor."""
        if not k.tarih or k.karar_no in (None, ""):
            return None
        ad = self._ad(k.konu, k.baslik)
        for kid, konu, baslik, kaynak in self.db.execute(
                "SELECT id, konu, baslik, kaynak_id FROM karar WHERE belediye = ? AND tarih = ? AND karar_no = ? AND id != ?",
                (k.belediye, k.tarih, k.karar_no, k.id)):
            if (ad and self._ad(konu, baslik) == ad) or ("#" in k.kaynak_id and "#" not in kaynak):
                return kid  # aynı konu ya da kararın kendi sayfası varken gelen özet satırı
        return None

    def mukerrerleri_temizle(self) -> list[str]:
        """Aynı belediye, tarih, karar no ve konudaki kayıtlardan birini bırakır (Halk Özeti olan,
        sonra metni en uzun, sonra ilk eklenen); silinenlerin kimliklerini döndürür."""
        gruplar: dict[tuple, list] = {}
        for kid, bel, tarih, no, konu, baslik, ozet, uz, eklendi in self.db.execute(
                """SELECT id, belediye, tarih, karar_no, konu, baslik, halk_ozeti, length(metin), eklendi FROM karar
                   WHERE (belediye, tarih, karar_no) IN (SELECT belediye, tarih, karar_no FROM karar
                     WHERE tarih IS NOT NULL AND karar_no IS NOT NULL GROUP BY 1, 2, 3 HAVING count(*) > 1)"""):
            if konu or baslik:
                gruplar.setdefault((bel, tarih, no, self._ad(konu, baslik)), []).append(
                    (not ozet, -(uz or 0), eklendi or "", kid))
        silinen = []
        for liste in gruplar.values():
            for *_, kid in sorted(liste)[1:]:
                self.sil(kid)
                silinen.append(kid)
        return silinen + self.ozet_parcalarini_temizle()

    def ozet_parcalarini_temizle(self) -> list[str]:
        """Aynı kararın hem toplu belgeden bölünmüş özet satırı (kaynak kimliğinde "#", ör. Esenler'in
        oturum özetleri) hem kendi sayfası (tam metin) varsa özet satırını siler. Tam metinli kaydın
        Halk Özeti yoksa özet satırınınki ona taşınır."""
        gruplar: dict[tuple, list] = {}
        for kid, bel, tarih, no, kaynak in self.db.execute(
                """SELECT id, belediye, tarih, karar_no, kaynak_id FROM karar
                   WHERE (belediye, tarih, karar_no) IN (SELECT belediye, tarih, karar_no FROM karar
                     WHERE tarih IS NOT NULL AND karar_no IS NOT NULL GROUP BY 1, 2, 3 HAVING count(*) > 1)"""):
            gruplar.setdefault((bel, tarih, no), []).append((kid, "#" in kaynak))
        silinen = []
        for liste in gruplar.values():
            tam = [k for k, parca in liste if not parca]
            parcalar = [k for k, parca in liste if parca]
            if len(tam) != 1 or not parcalar:
                continue
            for p in parcalar:
                self._ozeti_tasi(p, tam[0])
                self.sil(p)
                silinen.append(p)
        return silinen

    def _ozeti_tasi(self, kaynak: str, hedef: str) -> None:
        h = self.db.execute("SELECT halk_ozeti, veri FROM karar WHERE id = ?", (hedef,)).fetchone()
        k = self.db.execute("SELECT halk_ozeti FROM karar WHERE id = ?", (kaynak,)).fetchone()
        if not h or h[0] or not k or not k[0]:
            return
        veri = json.loads(h[1])
        veri["halk_ozeti"] = k[0]
        with self.db:
            self.db.execute("UPDATE karar SET halk_ozeti = ?, veri = ? WHERE id = ?",
                            (k[0], json.dumps(veri, ensure_ascii=False), hedef))
            if not self.db.execute("SELECT 1 FROM halk_ozeti WHERE karar_id = ?", (hedef,)).fetchone():
                self.db.execute("UPDATE halk_ozeti SET karar_id = ? WHERE karar_id = ?", (hedef, kaynak))

    def kaydet(self, k: Karar) -> None:
        if not self.var_mi(k.id) and self.ikizi(k):
            return  # aynı karar başka kimlikle zaten havuzda
        self._kaydet(k)
        if "#" not in k.kaynak_id and k.tarih and k.karar_no not in (None, ""):
            # kararın kendi sayfası geldi: daha önce girmiş özet satırı varsa kaldırılır
            for (p,) in self.db.execute("SELECT id FROM karar WHERE belediye = ? AND tarih = ? AND karar_no = ? "
                                        "AND id != ? AND kaynak_id LIKE '%#%'",
                                        (k.belediye, k.tarih, k.karar_no, k.id)).fetchall():
                self._ozeti_tasi(p, k.id)
                self.sil(p)

    def _kaydet(self, k: Karar) -> None:
        karari_temizle(k)  # T.C. kimlik ve cep telefonu numarası havuza hiç girmez
        with self.db:
            self.db.execute(
                """INSERT INTO karar (id, belediye, kaynak_id, tarih, karar_no, baslik, konu, kaynak_url, metin, halk_ozeti, veri)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET tarih=excluded.tarih, karar_no=excluded.karar_no, baslik=excluded.baslik,
                     konu=excluded.konu, kaynak_url=excluded.kaynak_url, metin=excluded.metin, halk_ozeti=excluded.halk_ozeti,
                     veri=excluded.veri, guncellendi=datetime('now')""",
                (k.id, k.belediye, k.kaynak_id, k.tarih, k.karar_no, k.baslik, k.konu, k.kaynak_url, k.metin,
                 k.halk_ozeti, json.dumps(k.to_dict(), ensure_ascii=False)),
            )
            self.db.execute("DELETE FROM karar_mahalle WHERE karar_id = ?", (k.id,))
            self.db.executemany("INSERT OR IGNORE INTO karar_mahalle VALUES (?,?,?)",
                                k.mahalle_satirlari())
            b = k.ozet_bilgi
            if b:
                self.db.execute(
                    """INSERT OR REPLACE INTO halk_ozeti
                       (karar_id, durum, ozet, belirsiz, saglayici, model, istem_surumu, metin_izi, uyarilar,
                        kaynak_url, uretildi) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (k.id, b.get("durum", ""), k.halk_ozeti, int(k.ozet_belirsiz), b.get("saglayici"),
                     b.get("model"), b.get("istem_surumu"), b.get("metin_izi"),
                     json.dumps(b.get("uyarilar", []), ensure_ascii=False), k.kaynak_url, b.get("uretildi")))

    def getir(self, karar_id: str) -> Karar | None:
        r = self.db.execute("SELECT veri FROM karar WHERE id = ?", (karar_id,)).fetchone()
        return Karar.from_dict(json.loads(r[0])) if r else None

    def mahalle_kararlari(self, belediye: str, mahalle: str) -> list[Karar]:
        rows = self.db.execute(
            """SELECT k.veri FROM karar k JOIN karar_mahalle m ON m.karar_id = k.id
               WHERE m.belediye = ? AND m.mahalle = ? ORDER BY k.tarih DESC""", (belediye, mahalle))
        return [Karar.from_dict(json.loads(r[0])) for r in rows]

    def ozet_bekleyenler(self, belediyeler: list[str] | None = None, istem_surumu: str | None = None,
                         yeniden: bool = False, sinir: int | None = None,
                         yillar: list[int] | None = None) -> list[str]:
        """Halk Özeti olmayan (ya da eski istem sürümüyle yazılmış) kararların kimlikleri, yeniden eskiye.

        "metin_yok" durumundakiler metin değişmedikçe (ör. OCR ile okununcaya dek) atlanır; "hata" ve "reddedildi" yeniden denenir.
        """
        kosul = ["1=1"]
        arg: list = []
        if belediyeler:
            kosul.append("k.belediye IN (%s)" % ",".join("?" * len(belediyeler)))
            arg += belediyeler
        if yillar:
            kosul.append("substr(k.tarih, 1, 4) IN (%s)" % ",".join("?" * len(yillar)))
            arg += [str(y) for y in yillar]
        if not yeniden:
            kosul.append("""(o.karar_id IS NULL OR o.durum IN ('hata', 'reddedildi')
                             OR (o.durum = 'metin_yok' AND o.metin_izi != iz(COALESCE(k.metin, '')))
                             OR (? IS NOT NULL AND o.durum IN ('tamam', 'uyarili') AND o.istem_surumu != ?))""")
            arg += [istem_surumu, istem_surumu]
        sql = (f"SELECT k.id FROM karar k LEFT JOIN halk_ozeti o ON o.karar_id = k.id WHERE {' AND '.join(kosul)} "
               "ORDER BY k.tarih DESC, k.id")
        if sinir:
            sql += f" LIMIT {int(sinir)}"
        return [r[0] for r in self.db.execute(sql, arg)]

    def ozet_sayim(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT durum, COUNT(*) FROM halk_ozeti GROUP BY durum"))

    def kararlar(self, belediye: str | None = None):
        q = "SELECT veri FROM karar" + (" WHERE belediye = ?" if belediye else "")
        for (v,) in self.db.execute(q, (belediye,) if belediye else ()).fetchall():
            yield Karar.from_dict(json.loads(v))

    def ayar(self, anahtar: str) -> str | None:
        r = self.db.execute("SELECT deger FROM ayar WHERE anahtar = ?", (anahtar,)).fetchone()
        return r[0] if r else None

    def ayarla(self, anahtar: str, deger: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO ayar VALUES (?, ?)", (anahtar, deger))

    def mahalleleri_yaz(self, kararlar) -> None:
        """Yalnızca mahalle ilişkilerini yeniden yazar (liste güncellenince).

        karar_mahalle tablosu da yeniden kurulur; eski veritabanlarında birincil
        anahtar (karar_id, mahalle) idi, büyükşehir kararlarında aynı adlı iki ilçe
        mahallesi için belediye de anahtara katıldı.
        """
        with self.db:
            self.db.execute("DROP TABLE IF EXISTS karar_mahalle")
            for ifade in KARAR_MAHALLE.split(";"):
                if ifade.strip():
                    self.db.execute(ifade)
            for k in kararlar:
                karari_temizle(k)  # konu metinden yeniden doldurulmuş olabilir
                self.db.execute("UPDATE karar SET veri = ?, konu = ?, karar_no = ?, tarih = ? WHERE id = ?",
                                (json.dumps(k.to_dict(), ensure_ascii=False), k.konu, k.karar_no, k.tarih, k.id))
                self.db.executemany("INSERT OR IGNORE INTO karar_mahalle VALUES (?,?,?)", k.mahalle_satirlari())

    def tc_temizle(self) -> list[Karar]:
        """Havuzdaki eski kayıtlardan T.C. kimlik ve cep telefonu numaralarını siler; değişen kararları döndürür.

        VACUUM, SQLite dosyasının boş sayfalarında kalan eski metinleri de yok eder.
        """
        degisen = []
        with self.db:
            for (v,) in self.db.execute("SELECT veri FROM karar").fetchall():
                k = Karar.from_dict(json.loads(v))
                if karari_temizle(k):
                    self.db.execute("UPDATE karar SET baslik = ?, konu = ?, metin = ?, halk_ozeti = ?, veri = ? WHERE id = ?",
                                    (k.baslik, k.konu, k.metin, k.halk_ozeti,
                                     json.dumps(k.to_dict(), ensure_ascii=False), k.id))
                    degisen.append(k)
            for kid, ozet, uyarilar in self.db.execute("SELECT karar_id, ozet, uyarilar FROM halk_ozeti").fetchall():
                yeni = kisisel_sil(ozet or ""), kisisel_sil(uyarilar or "")
                if yeni != (ozet or "", uyarilar or ""):
                    self.db.execute("UPDATE halk_ozeti SET ozet = ?, uyarilar = ? WHERE karar_id = ?", (*yeni, kid))
        self.db.execute("VACUUM")
        return degisen

    def sayim(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT belediye, COUNT(*) FROM karar GROUP BY belediye"))
