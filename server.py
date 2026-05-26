#!/usr/bin/env python3
"""
Hash lookup server — stdlib only, no pip installs required.

Usage:
    python server.py                     # default: port 8888, hashes.db in same folder
    python server.py --port 9000
    python server.py --db /path/to/hashes.db

Opens a browser window automatically on start.
Press Ctrl+C to stop.
"""

import sqlite3
import json
import os
import sys
import argparse
import webbrowser
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
DB_PATH   = None        # set in main()
HTML_PATH = os.path.join(BASE_DIR, 'index.html')

CATEGORY_LABELS = {
    0: "Unspecified",
    1: "Category A1",
    2: "Category A2",
    3: "Category B",
    4: "Category C",
    5: "Category D",
}


def get_db():
    """Return a read-only SQLite connection, or None if DB not ready."""
    if not DB_PATH or not os.path.exists(DB_PATH):
        return None
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)


def lookup_hashes(raw_hashes: list[str]) -> list[dict]:
    con = get_db()
    if con is None:
        return [{"hash": h, "error": "Database not found. Run build_db.py first."}
                for h in raw_hashes]

    results = []
    for h in raw_hashes[:15]:      # hard cap at 15
        h = h.strip().upper()
        if not h:
            continue

        try:
            hbytes = bytes.fromhex(h)
        except ValueError:
            results.append({"hash": h, "found": False, "error": "Invalid hex string"})
            continue

        nbytes = len(hbytes)
        if nbytes == 16:
            col, htype = 'md5', 'MD5'
        elif nbytes == 20:
            col, htype = 'sha1', 'SHA1'
        else:
            results.append({
                "hash": h, "found": False,
                "error": f"Unrecognised length ({len(h)} chars — expected 32 for MD5 or 40 for SHA1)",
            })
            continue

        row = con.execute(
            f"SELECT category, series FROM media WHERE {col} = ? LIMIT 1",
            (hbytes,),
        ).fetchone()

        if row:
            cat, series = row
            results.append({
                "hash":           h,
                "found":          True,
                "type":           htype,
                "category":       cat,
                "category_label": CATEGORY_LABELS.get(cat, f"Category {cat}"),
                "series":         series or "",
            })
        else:
            results.append({"hash": h, "found": False, "type": htype})

    con.close()
    return results


def db_status() -> dict:
    con = get_db()
    if con is None:
        return {"ready": False, "message": "hashes.db not found — run build_db.py first"}
    try:
        count = con.execute("SELECT COUNT(*) FROM media").fetchone()[0]
        size  = os.path.getsize(DB_PATH)
        con.close()
        return {
            "ready":       True,
            "records":     count,
            "db_size_gb":  round(size / 1e9, 2),
            "db_path":     DB_PATH,
        }
    except Exception as e:
        con.close()
        return {"ready": False, "message": str(e)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass    # silence per-request logs

    def send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',  'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path   = parsed.path

        # --- /lookup?hashes=HASH1,HASH2 ---
        if path == '/lookup':
            qs  = parse_qs(parsed.query)
            raw = qs.get('hashes', [''])[0]
            hashes = [h.strip() for h in raw.replace(',', '\n').splitlines() if h.strip()]
            if not hashes:
                self.send_json({"error": "No hashes provided"}, 400)
                return
            self.send_json({"results": lookup_hashes(hashes)})

        # --- /status ---
        elif path == '/status':
            self.send_json(db_status())

        # --- / or /index.html ---
        elif path in ('/', '/index.html'):
            if not os.path.exists(HTML_PATH):
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'index.html not found in same directory as server.py')
                return
            with open(HTML_PATH, 'rb') as f:
                body = f.read()
            self.send_response(200)
            self.send_header('Content-Type',  'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        else:
            self.send_response(404)
            self.end_headers()


def main():
    global DB_PATH

    parser = argparse.ArgumentParser(description='VIC Hash Lookup server')
    parser.add_argument('--port', type=int, default=8888,
                        help='Port to listen on (default 8888)')
    parser.add_argument('--db', default=os.path.join(BASE_DIR, 'hashes.db'),
                        help='Path to hashes.db')
    args = parser.parse_args()

    DB_PATH = os.path.abspath(args.db)
    url     = f"http://localhost:{args.port}"

    status = db_status()
    if status['ready']:
        print(f"DB     : {DB_PATH}  ({status['records']:,} records, {status['db_size_gb']} GB)")
    else:
        print(f"WARNING: {status.get('message', 'DB not ready')}")

    print(f"Server : {url}")
    print("Press Ctrl+C to stop.\n")

    threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    server = HTTPServer(('localhost', args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == '__main__':
    main()
