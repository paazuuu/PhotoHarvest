"""台帳（SQLite）。行は追記と状態更新だけで、消すことはない。

status: pending（移動の直前に記録）→ done / error
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id            INTEGER PRIMARY KEY,
    sha256        TEXT NOT NULL,
    source_path   TEXT NOT NULL,
    status        TEXT NOT NULL,
    destination   TEXT,
    dest_path     TEXT,
    captured_at   TEXT,
    verdict       TEXT,
    note          TEXT,
    duplicate_of  INTEGER REFERENCES entries(id),
    display_jpeg  TEXT,
    error         TEXT,
    processed_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_sha ON entries(sha256);
CREATE INDEX IF NOT EXISTS entries_dest ON entries(dest_path);
"""


class Ledger:
    def __init__(self, path: Path, read_only: bool = False):
        if read_only:
            self.db = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True) if path.exists() \
                else sqlite3.connect(":memory:")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path)
        if not read_only or not path.exists():
            self.db.executescript(_SCHEMA)
        self.db.row_factory = sqlite3.Row

    def add(self, **values) -> int:
        values["processed_at"] = datetime.now().isoformat(timespec="seconds")
        names = ", ".join(values)
        marks = ", ".join(f":{k}" for k in values)
        with self.db:
            return self.db.execute(f"INSERT INTO entries ({names}) VALUES ({marks})", values).lastrowid

    def update(self, entry_id: int, **values) -> None:
        sets = ", ".join(f"{k} = :{k}" for k in values)
        with self.db:
            self.db.execute(f"UPDATE entries SET {sets} WHERE id = :_id", {**values, "_id": entry_id})

    def get(self, entry_id: int) -> sqlite3.Row:
        return self.db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()

    def original(self, digest: str) -> sqlite3.Row | None:
        """同じ内容で仕分け済みの画像。人が研究に移したものは最新の記録が今の場所を示す。"""
        return self.db.execute(
            "SELECT * FROM entries WHERE sha256 = ? AND status = 'done' AND duplicate_of IS NULL "
            "ORDER BY id DESC LIMIT 1", (digest,)).fetchone()

    def verdict(self, digest: str) -> str | None:
        row = self.db.execute(
            "SELECT verdict FROM entries WHERE sha256 = ? AND verdict IS NOT NULL ORDER BY id DESC LIMIT 1",
            (digest,)).fetchone()
        return row and row["verdict"]

    def pending(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM entries WHERE status = 'pending' ORDER BY id").fetchall()

    def by_dest(self, path: Path) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM entries WHERE dest_path = ? ORDER BY id DESC LIMIT 1", (str(path),)).fetchone()

    def close(self) -> None:
        self.db.close()
