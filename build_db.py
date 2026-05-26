#!/usr/bin/env python3
"""
Fast one-time builder: Project VIC JSON -> SQLite (stdlib only, no pip installs).

Strategy:
  Pass 1 — scan entire file for Series fields, build a {md5_blob -> series} map in RAM.
  Pass 2 — scan for records, insert each row with series already included.
  Pass 3 — create indexes.

No UPDATE statements. Expected build time on a modern SSD: 5-15 minutes for 11 GB.

Usage:
    python build_db.py VIC_US_2026_05_FS.json
    python build_db.py VIC_US_2026_05_FS.json --out hashes.db
"""

import mmap
import re
import sqlite3
import os
import sys
import time
import argparse

BATCH_SIZE = 50_000

# Find Category + MD5 + SHA1 — always consecutive in Project VIC JSON field order
RECORD_RE = re.compile(
    rb'"Category"\s*:\s*(\d+)\s*,\s*'
    rb'"MD5"\s*:\s*"([0-9A-Fa-f]{32})"\s*,\s*'
    rb'"SHA1"\s*:\s*"([0-9A-Fa-f]{40})"',
    re.IGNORECASE,
)

# State machine: alternates between MD5 markers and Series fields.
# When a Series field is found, it belongs to the last-seen MD5.
SERIES_RE = re.compile(
    rb'"MD5"\s*:\s*"([0-9A-Fa-f]{32})"'
    rb'|"Series"\s*:\s*"([^"]{1,400})"',
    re.IGNORECASE,
)


def fmt_eta(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s"


def build_series_map(mm: mmap.mmap) -> dict[bytes, str]:
    """Pass 1: return {md5_blob: series_str} for every record that has a Series field."""
    series_map: dict[bytes, str] = {}
    current_md5: bytes | None = None

    for m in SERIES_RE.finditer(mm):
        if m.group(1):                  # MD5 marker
            current_md5 = m.group(1)
        elif m.group(2) and current_md5 is not None:   # Series marker
            try:
                series_map[bytes.fromhex(current_md5.decode())] = \
                    m.group(2).decode('utf-8', errors='replace')
            except ValueError:
                pass
            current_md5 = None          # consumed — reset for next record

    return series_map


def build_db(json_path: str, db_path: str) -> None:
    file_size = os.path.getsize(json_path)
    print(f"Source : {json_path} ({file_size / 1e9:.2f} GB)")
    print(f"Output : {db_path}")

    t0 = time.time()

    with open(json_path, 'rb') as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)

        # ── Pass 1: collect Series names ──────────────────────────────────
        print("\nPass 1/3 — collecting Series names…")
        series_map = build_series_map(mm)
        t1 = time.time()
        print(f"  {len(series_map):,} records have a Series name  ({t1 - t0:.0f}s)")

        # ── Pass 2: scan records and insert ───────────────────────────────
        print("\nPass 2/3 — inserting records…")

        con = sqlite3.connect(db_path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=OFF")       # fastest for bulk load
        con.execute("PRAGMA cache_size=-262144")    # 256 MB page cache

        # Drop old indexes before bulk insert (index maintenance kills throughput)
        con.execute("DROP INDEX IF EXISTS idx_md5")
        con.execute("DROP INDEX IF EXISTS idx_sha1")
        con.execute("""
            CREATE TABLE IF NOT EXISTS media (
                md5      BLOB NOT NULL,
                sha1     BLOB NOT NULL,
                category INTEGER NOT NULL DEFAULT 0,
                series   TEXT
            )
        """)
        con.execute("DELETE FROM media")
        con.commit()

        batch: list[tuple] = []
        total = 0

        for m in RECORD_RE.finditer(mm):
            try:
                md5_bin  = bytes.fromhex(m.group(2).decode())
                sha1_bin = bytes.fromhex(m.group(3).decode())
            except ValueError:
                continue

            batch.append((
                md5_bin,
                sha1_bin,
                int(m.group(1)),
                series_map.get(md5_bin),    # None if no Series for this record
            ))
            total += 1

            if len(batch) >= BATCH_SIZE:
                con.executemany(
                    "INSERT INTO media(md5, sha1, category, series) VALUES(?,?,?,?)",
                    batch,
                )
                con.commit()
                batch.clear()

                elapsed = time.time() - t1
                pos     = m.end()
                pct     = pos / file_size * 100
                rate    = total / elapsed if elapsed > 0 else 0
                eta     = (file_size - pos) / (pos / elapsed) if pos > 0 else 0
                print(
                    f"\r  {pct:5.1f}%  {total:,} records  "
                    f"{rate:,.0f} rec/s  ETA {fmt_eta(eta)}   ",
                    end='', flush=True,
                )

        if batch:
            con.executemany(
                "INSERT INTO media(md5, sha1, category, series) VALUES(?,?,?,?)",
                batch,
            )
            con.commit()

        mm.close()

        t2 = time.time()
        print(f"\r  100.0%  {total:,} records  done in {t2 - t1:.0f}s            ")

        # ── Pass 3: build indexes ─────────────────────────────────────────
        print("\nPass 3/3 — building indexes…")
        con.execute("CREATE INDEX idx_md5  ON media(md5)")
        con.execute("CREATE INDEX idx_sha1 ON media(sha1)")
        con.execute("PRAGMA synchronous=NORMAL")
        con.commit()
        con.close()

    elapsed = time.time() - t0
    db_size = os.path.getsize(db_path)
    print(f"\nComplete in {elapsed / 60:.1f} min")
    print(f"Records : {total:,}")
    print(f"DB size : {db_size / 1e9:.2f} GB")
    print(f"\nRun the lookup server:  python server.py")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Build SQLite hash DB from Project VIC JSON'
    )
    parser.add_argument('json', help='Path to VIC JSON file')
    parser.add_argument('--out', default=None,
                        help='Output DB path (default: hashes.db next to JSON)')
    args = parser.parse_args()

    json_path = os.path.abspath(args.json)
    if not os.path.exists(json_path):
        print(f"Error: not found: {json_path}", file=sys.stderr)
        sys.exit(1)

    db_path = (
        os.path.abspath(args.out) if args.out
        else os.path.join(os.path.dirname(json_path), 'hashes.db')
    )

    build_db(json_path, db_path)
