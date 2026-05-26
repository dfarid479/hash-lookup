# VIC Hash Lookup

A fast, offline hash lookup tool for law enforcement personnel to check MD5 and SHA1 image hashes against a **Project VIC International** hash set.

> **Authorized use only.** This tool is intended for sworn law enforcement and authorized examiners conducting child exploitation investigations. The Project VIC hash set is **not included** in this repository and must be obtained through official channels (NCMEC / Project VIC International / your agency's ICAC task force).

---

## What it does

- Accepts 1–15 MD5 or SHA1 hashes at a time (paste, one per line)
- Returns **MATCH / No match** with category label (A1, A2, B) and series name where available
- Runs entirely on-workstation — no data leaves the machine
- Sub-millisecond lookups from a local SQLite database

## Requirements

- Python 3.10 or later (stdlib only — no `pip install` needed)
- A Project VIC JSON hash set file (e.g. `VIC_US_2026_05_FS.json`)
- ~2–3 GB free disk space for the converted database

---

## Setup (one time)

### 1. Build the database

Convert your VIC JSON hash set to a SQLite database. This runs once and takes roughly 5–15 minutes depending on file size and disk speed.

```
python build_db.py VIC_US_2026_05_FS.json
```

This creates `hashes.db` in the same directory. The original JSON file is **not** modified and is not needed again after the build.

Custom output path:
```
python build_db.py VIC_US_2026_05_FS.json --out C:\path\to\hashes.db
```

### 2. Start the server

**Windows** — double-click `start.bat`. A browser window opens automatically.

**Any platform:**
```
python server.py
```

Then open `http://localhost:8888` in your browser.

Custom port or DB path:
```
python server.py --port 9000 --db C:\path\to\hashes.db
```

---

## Usage

1. Paste 1–15 MD5 or SHA1 hashes into the text box (one per line)
2. Click **Check Hashes** or press `Ctrl+Enter`
3. Results appear immediately with match status, category, and series name

**Result colours:**
| Result | Meaning |
|---|---|
| 🔴 Red — MATCH Category A1/A2/B | Hash found in VIC set — known CSAM |
| 🟡 Amber — MATCH Unspecified | Hash found, Category 0 (unclassified) |
| ✓ Grey — No match | Hash not present in the loaded set |

---

## File overview

| File | Purpose |
|---|---|
| `build_db.py` | One-time converter: VIC JSON → `hashes.db` |
| `server.py` | Local HTTP server — handles lookups, serves the UI |
| `index.html` | Browser UI |
| `start.bat` | Windows launcher (starts server + opens browser) |

---

## Distributing to peers

Copy the entire folder to the target workstation. The recipient needs to:

1. Obtain the VIC JSON hash set through official channels
2. Run `build_db.py` once to build `hashes.db`
3. Use `start.bat` daily — no further setup

`hashes.db` can also be shared directly (built once, copied to many machines) to avoid each examiner running the build step.

---

## Notes

- The server binds to `localhost` only — not accessible from other machines on the network
- All processing is local; no hashes or results are transmitted externally
- Session history is in-memory only and cleared when the browser tab is closed
- Tested against Project VIC International JSON format v2.0
