"""Kararların tutulduğu ortak havuz (SQLite).

Tek dosyalık veritabanı: kurulum gerektirmez, GitHub Actions'ta önbelleğe
alınabilir ve açık veri olarak olduğu gibi paylaşılabilir.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .metin import metin_parmak_izi
from .models import Karar

SEMA = """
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

CREATE TABLE IF NOT EXISTS karar_mahalle (
    karar_id  TEXT NOT NULL REFERENCES karar(id) ON DELETE CASCADE,
    belediye  TEXT NOT NULL,             -- mahallenin bağlı olduğu ilçe belediyesi
    mahalle   TEXT NOT NULL,
    PRIMARY KEY (karar_id, belediye, mahalle)
);
CREATE INDEX IF NOT EXISTS mahalle_idx ON karar_mahalle (belediye, mahalle);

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
"""


def _mahalle_satirlari(k: Karar) -> list[tuple[str, str, str]]:
    """Büyükşehir kararlarındaki "Fatih/Karagümrük" girdileri ilçe belediyesine bağlanır."""
    from .kayit import belediyeler, ilceler
    from .metin import kucuk

    il = belediyeler().get(k.belediye, {}).get("il")
    satir = set()
    for m in k.mahalleler:
        belediye, ad = k.belediye, m
        if "/" in m:
            ilce, ad = (x.strip() for x in m.split("/", 1))
            belediye = ilceler(il).get(kucuk(ilce), k.belediye)
        satir.add((k.id, belediye, ad))
    return sorted(satir)


class Depo:
    def __init__(self, yol: str | Path = "veri/kararlar.sqlite"):
        Path(yol).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(yol)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.create_function("iz", 1, metin_parmak_izi, deterministic=True)
        self._eski_semayi_guncelle()
        self.db.executescript(SEMA)

    def _eski_semayi_guncelle(self) -> None:
        """İlk sürümde karar_mahalle'nin anahtarı (karar_id, mahalle) idi; ilçe eklendi."""
        pk = [r[1] for r in self.db.execute("PRAGMA table_info(karar_mahalle)") if r[5]]
        if pk and "belediye" not in pk:
            with self.db:
                self.db.execute("ALTER TABLE karar_mahalle RENAME TO karar_mahalle_eski")
                self.db.execute("DROP INDEX IF EXISTS mahalle_idx")
                self.db.executescript(SEMA)
                self.db.execute("INSERT OR IGNORE INTO karar_mahalle SELECT karar_id, belediye, mahalle "
                                "FROM karar_mahalle_eski")
                self.db.execute("DROP TABLE karar_mahalle_eski")

    def var_mi(self, karar_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM karar WHERE id = ?", (karar_id,)).fetchone() is not None

    def islendi_mi(self, belediye: str, kaynak_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM islenen WHERE belediye = ? AND kaynak_id = ?",
                               (belediye, kaynak_id)).fetchone() is not None

    def islendi(self, belediye: str, kaynak_id: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO islenen (belediye, kaynak_id) VALUES (?, ?)", (belediye, kaynak_id))

    def kaydet(self, k: Karar) -> None:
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
            self.db.executemany("INSERT INTO karar_mahalle VALUES (?,?,?)", _mahalle_satirlari(k))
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
                         yeniden: bool = False, sinir: int | None = None) -> list[str]:
        """Halk Özeti olmayan (ya da eski istem sürümüyle yazılmış) kararların kimlikleri, yeniden eskiye.

        "metin_yok" durumundakiler metin değişmedikçe (ör. OCR ile okununcaya dek) atlanır; "hata" ve "reddedildi" yeniden denenir.
        """
        kosul = ["1=1"]
        arg: list = []
        if belediyeler:
            kosul.append("k.belediye IN (%s)" % ",".join("?" * len(belediyeler)))
            arg += belediyeler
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

    def sayim(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT belediye, COUNT(*) FROM karar GROUP BY belediye"))
