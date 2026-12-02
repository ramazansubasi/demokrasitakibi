"""Kararların tutulduğu ortak havuz (SQLite).

Tek dosyalık veritabanı: kurulum gerektirmez, GitHub Actions'ta önbelleğe
alınabilir ve açık veri olarak olduğu gibi paylaşılabilir.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import Karar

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
            self.db.executemany("INSERT OR IGNORE INTO karar_mahalle VALUES (?,?,?)",
                                k.mahalle_satirlari())

    def getir(self, karar_id: str) -> Karar | None:
        r = self.db.execute("SELECT veri FROM karar WHERE id = ?", (karar_id,)).fetchone()
        return Karar.from_dict(json.loads(r[0])) if r else None

    def mahalle_kararlari(self, belediye: str, mahalle: str) -> list[Karar]:
        rows = self.db.execute(
            """SELECT k.veri FROM karar k JOIN karar_mahalle m ON m.karar_id = k.id
               WHERE m.belediye = ? AND m.mahalle = ? ORDER BY k.tarih DESC""", (belediye, mahalle))
        return [Karar.from_dict(json.loads(r[0])) for r in rows]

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
                self.db.execute("UPDATE karar SET veri = ? WHERE id = ?",
                                (json.dumps(k.to_dict(), ensure_ascii=False), k.id))
                self.db.executemany("INSERT OR IGNORE INTO karar_mahalle VALUES (?,?,?)", k.mahalle_satirlari())

    def sayim(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT belediye, COUNT(*) FROM karar GROUP BY belediye"))
