"""Kararların tutulduğu ortak havuz (SQLite).

Tek dosyalık veritabanı: kurulum gerektirmez, GitHub Actions'ta önbelleğe
alınabilir ve açık veri olarak olduğu gibi paylaşılabilir.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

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
    belediye  TEXT NOT NULL,
    mahalle   TEXT NOT NULL,
    PRIMARY KEY (karar_id, mahalle)
);
CREATE INDEX IF NOT EXISTS mahalle_idx ON karar_mahalle (belediye, mahalle);

-- Birçok karar içeren toplu belgeler (aylık PDF vb.): bölünüp işlendiğinde kaydedilir
CREATE TABLE IF NOT EXISTS islenen (
    belediye  TEXT NOT NULL,
    kaynak_id TEXT NOT NULL,
    tarih     TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (belediye, kaynak_id)
);
"""


class Depo:
    def __init__(self, yol: str | Path = "veri/kararlar.sqlite"):
        Path(yol).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(yol)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SEMA)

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
            self.db.executemany("INSERT INTO karar_mahalle VALUES (?,?,?)",
                                [(k.id, k.belediye, m) for m in k.mahalleler])

    def getir(self, karar_id: str) -> Karar | None:
        r = self.db.execute("SELECT veri FROM karar WHERE id = ?", (karar_id,)).fetchone()
        return Karar.from_dict(json.loads(r[0])) if r else None

    def mahalle_kararlari(self, belediye: str, mahalle: str) -> list[Karar]:
        rows = self.db.execute(
            """SELECT k.veri FROM karar k JOIN karar_mahalle m ON m.karar_id = k.id
               WHERE m.belediye = ? AND m.mahalle = ? ORDER BY k.tarih DESC""", (belediye, mahalle))
        return [Karar.from_dict(json.loads(r[0])) for r in rows]

    def sayim(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT belediye, COUNT(*) FROM karar GROUP BY belediye"))
