"""SQLite-Datenbank der Wein-App.

Eine einzige Datei im Datenordner. Lesende Seitenaufrufe schreiben nichts,
damit die Festplatten des NAS im Leerlauf schlafen können.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).resolve()
DB_PATH = DATA_DIR / "wein.db"
PHOTO_DIR = DATA_DIR / "fotos"

SCHEMA = """
CREATE TABLE IF NOT EXISTS wines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    producer TEXT,
    vintage INTEGER,
    country TEXT,
    region TEXT,
    appellation TEXT,
    color TEXT,
    sweetness TEXT,
    alcohol REAL,
    closure TEXT,
    drink_from INTEGER,
    drink_until INTEGER,
    turn_interval_days INTEGER,
    notes TEXT,
    photo TEXT,
    created_at TEXT NOT NULL DEFAULT (date('now')),
    updated_at TEXT NOT NULL DEFAULT (date('now'))
);

CREATE TABLE IF NOT EXISTS grapes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS wine_grapes (
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    grape_id INTEGER NOT NULL REFERENCES grapes(id),
    percent REAL,
    PRIMARY KEY (wine_id, grape_id)
);

CREATE TABLE IF NOT EXISTS bottles (
    id INTEGER PRIMARY KEY,
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    size_ml INTEGER NOT NULL DEFAULT 750,
    purchase_date TEXT,
    price REAL,
    merchant TEXT,
    stored_since TEXT,
    last_turned TEXT,
    position TEXT NOT NULL DEFAULT 'liegend',
    location TEXT,
    status TEXT NOT NULL DEFAULT 'im_bestand',
    removed_at TEXT
);

CREATE TABLE IF NOT EXISTS tastings (
    id INTEGER PRIMARY KEY,
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    bottle_id INTEGER REFERENCES bottles(id) ON DELETE SET NULL,
    date TEXT NOT NULL,
    rating INTEGER,
    occasion TEXT,
    food TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS wine_aromas (
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    aroma TEXT NOT NULL,
    PRIMARY KEY (wine_id, aroma)
);

CREATE TABLE IF NOT EXISTS wine_foods (
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (wine_id, name)
);

CREATE TABLE IF NOT EXISTS wine_occasions (
    wine_id INTEGER NOT NULL REFERENCES wines(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    PRIMARY KEY (wine_id, name)
);

CREATE INDEX IF NOT EXISTS idx_bottles_wine ON bottles(wine_id);
CREATE INDEX IF NOT EXISTS idx_bottles_status ON bottles(status);
CREATE INDEX IF NOT EXISTS idx_tastings_wine ON tastings(wine_id);
"""

# Spalten, die nach Version 1 dazukamen. init_db ergänzt sie in bestehenden Datenbanken.
NEW_WINE_COLUMNS = {
    "color_hue": "TEXT",
    "color_depth": "TEXT",
    "profile_body": "INTEGER",
    "profile_sweet": "INTEGER",
    "profile_tannin": "INTEGER",
    "profile_acid": "INTEGER",
    "profile_alcohol": "INTEGER",
}

COMMON_GRAPES = [
    "Riesling", "Spätburgunder", "Grauburgunder", "Weißburgunder", "Müller-Thurgau",
    "Silvaner", "Scheurebe", "Kerner", "Bacchus", "Gewürztraminer", "Muskateller",
    "Dornfelder", "Lemberger", "Trollinger", "Regent", "Schwarzriesling",
    "Chardonnay", "Sauvignon Blanc", "Chenin Blanc", "Viognier", "Grüner Veltliner",
    "Glera", "Pinot Meunier", "Merlot", "Cabernet Sauvignon", "Cabernet Franc",
    "Petit Verdot", "Malbec", "Syrah", "Grenache", "Mourvèdre", "Carignan",
    "Tempranillo", "Garnacha", "Sangiovese", "Nebbiolo", "Barbera", "Montepulciano",
    "Primitivo", "Corvina", "Zweigelt", "Blaufränkisch", "Touriga Nacional",
    "Pinotage", "Zinfandel",
]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    with get_db() as conn:
        conn.executescript(SCHEMA)
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(wines)")}
        for column, kind in NEW_WINE_COLUMNS.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE wines ADD COLUMN {column} {kind}")
        if conn.execute("SELECT COUNT(*) FROM grapes").fetchone()[0] == 0:
            conn.executemany(
                "INSERT OR IGNORE INTO grapes(name) VALUES (?)",
                [(g,) for g in COMMON_GRAPES],
            )
