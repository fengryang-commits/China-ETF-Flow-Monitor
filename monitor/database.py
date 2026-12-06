"""SQLite observations, idempotent upserts and revisions of corrected values."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes(
    day TEXT, code TEXT, close REAL NOT NULL,
    source TEXT NOT NULL, retrieved_at TEXT NOT NULL, published_at TEXT,
    PRIMARY KEY(day, code));
CREATE TABLE IF NOT EXISTS index_caps(
    day TEXT, code TEXT, total_cny INTEGER NOT NULL, report_close REAL NOT NULL,
    source TEXT NOT NULL, retrieved_at TEXT NOT NULL, published_at TEXT,
    PRIMARY KEY(day, code));
CREATE TABLE IF NOT EXISTS shares(
    day TEXT, code TEXT, units INTEGER NOT NULL,
    source TEXT NOT NULL, retrieved_at TEXT NOT NULL, published_at TEXT,
    PRIMARY KEY(day, code));
CREATE TABLE IF NOT EXISTS nav(
    day TEXT, code TEXT, nav REAL NOT NULL, event TEXT NOT NULL,
    source TEXT NOT NULL, retrieved_at TEXT NOT NULL, published_at TEXT,
    PRIMARY KEY(day, code));
CREATE TABLE IF NOT EXISTS revisions(
    feed TEXT, day TEXT, code TEXT, old_value TEXT, new_value TEXT, replaced_at TEXT);
CREATE TABLE IF NOT EXISTS audits(
    run_at TEXT, feed TEXT, target TEXT, row_count INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS weight_sets(
    fund_code TEXT, kind TEXT, as_of TEXT, disclosure_date TEXT,
    source TEXT, disclosure_source TEXT, retrieved_at TEXT, weights TEXT NOT NULL,
    PRIMARY KEY(fund_code, kind, as_of));
"""

FEEDS = {"quotes": ["close"], "shares": ["units"], "nav": ["nav", "event"],
         "index_caps": ["total_cny", "report_close"]}


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    for feed, fields in FEEDS.items():
        row = lambda prefix: "json_array(" + ",".join(f"{prefix}.{field}" for field in fields) + ")"
        db.execute(f"""
            CREATE TRIGGER IF NOT EXISTS record_{feed}_revision AFTER UPDATE ON {feed}
            BEGIN
                INSERT INTO revisions VALUES (
                    '{feed}', new.day, new.code, {row('old')}, {row('new')}, new.retrieved_at
                );
            END
        """)
    return db


def store(db, feed, rows):
    values = FEEDS[feed]
    columns = ["day", "code", *values, "source", "retrieved_at"]
    update = ", ".join(f"{col}=excluded.{col}" for col in columns[2:])
    changed = " OR ".join(f"{feed}.{col} IS NOT excluded.{col}" for col in values)
    if feed == "quotes":
        changed += (" OR (excluded.source LIKE '%hq.cnindex.com.cn%' "
                    "AND quotes.source NOT LIKE '%hq.cnindex.com.cn%')")
        changed = (f"({changed}) AND NOT (quotes.source LIKE '%hq.cnindex.com.cn%' "
                   "AND excluded.source NOT LIKE '%hq.cnindex.com.cn%')")
    db.executemany(
        f"INSERT INTO {feed} ({', '.join(columns)}) VALUES ({','.join('?' for _ in columns)}) "
        f"ON CONFLICT(day,code) DO UPDATE SET {update} WHERE {changed}", rows,
    )


def trading_sessions(db, end, start="0001-01-01"):
    return [row["day"] for row in db.execute(
        "SELECT day FROM quotes WHERE code='000300' AND day BETWEEN ? AND ? "
        "AND strftime('%w', day) BETWEEN '1' AND '5' ORDER BY day", (start, end),
    )]
