import os
import re
import csv
import json
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

# =========================
# CONFIG
# =========================

API_URL = "https://api.trove.nla.gov.au/v3/result"
TROVE_API_KEY = "Trove_API_KEY"

OUT_DIR = "data"
OUT_JSONL = os.path.join(OUT_DIR, "trove_armenian_music.jsonl")
OUT_CSV = os.path.join(OUT_DIR, "trove_armenian_music.csv")

CATEGORY = "music"
QUERY = "ARMENIAN"

MAX_RECORDS = None

PAGE_SIZE = 100
SLEEP_SECONDS = 0.2

INCLUDE = ["workversions", "holdings", "links"]

# =========================
# UTILITIES
# =========================

def norm(value: Any) -> Optional[str]:
    if value is None:
        return None

    if isinstance(value, list):
        vals = [norm(v) for v in value]
        vals = [v for v in vals if v]
        return ", ".join(vals) if vals else None

    if isinstance(value, dict):
        for key in ["value", "text", "#text", "name", "title"]:
            if key in value:
                return norm(value[key])
        return None

    s = str(value)
    s = re.sub(r"[\[\]\{\}']", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def ensure_dir(path: str):
    os.makedirs(path, exist_ok=True)


def to_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def append_jsonl(row, path):
    ensure_dir(os.path.dirname(path))
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def get_page(cursor):
    params = [
        ("key", TROVE_API_KEY),
        ("encoding", "json"),
        ("category", CATEGORY),
        ("q", QUERY),
        ("reclevel", "full"),
        ("n", str(PAGE_SIZE)),
        ("s", cursor),
    ]

    for inc in INCLUDE:
        params.append(("include", inc))

    r = requests.get(API_URL, params=params, timeout=120)
    r.raise_for_status()
    return r.json()

# =========================
# PARSING
# =========================

def find_records(payload):
    cats = payload.get("category", [])
    if not cats:
        return []
    recs = cats[0].get("records", {})
    works = recs.get("work", [])
    return works if isinstance(works, list) else []


def find_next_cursor(payload):
    cats = payload.get("category", [])
    if not cats:
        return None
    recs = cats[0].get("records", {})
    return recs.get("nextStart")

# =========================
# EXTRACTION
# =========================

def extract_work(work):
    title = norm(work.get("title"))
    date = norm(work.get("issued")) or norm(work.get("date"))

    contributors = to_list(work.get("contributor"))
    creator = ", ".join([norm(c) for c in contributors if norm(c)]) or None

    description = norm(work.get("abstract"))
    trove_url = norm(work.get("troveUrl"))

    best_url = trove_url
    for ident in to_list(work.get("identifier")):
        if isinstance(ident, str) and ident.startswith("http"):
            best_url = ident
            break
        if isinstance(ident, dict):
            val = ident.get("value") or ident.get("text")
            if isinstance(val, str) and val.startswith("http"):
                best_url = val
                break

    return {
        "title": title,
        "date_or_period": date,
        "author_or_creator": creator,
        "description_or_abstract": description,
        "url_to_original_object": best_url,
        "trove_id": norm(work.get("id") or work.get("@id")),
        "trove_url": trove_url,
    }

# =========================
# FILTER
# =========================

def looks_like_armenian_music(row):
    text = " ".join([
        row.get("title") or "",
        row.get("description_or_abstract") or ""
    ]).lower()

    return (
        ("armenian" in text or "armenia" in text)
        and any(word in text for word in [
            "music", "song", "choir", "opera", "orchestra",
            "piano", "violin", "composer", "melody"
        ])
    )

# =========================
# HARVEST
# =========================

def harvest():
    ensure_dir(OUT_DIR)

    seen_ids = set()
    cursor = "*"
    harvested = 0

    while True:
        if MAX_RECORDS and harvested >= MAX_RECORDS:
            break

        payload = get_page(cursor)
        records = find_records(payload)

        if not records:
            break

        for rec in records:
            if MAX_RECORDS and harvested >= MAX_RECORDS:
                break

            row = extract_work(rec)

            if not looks_like_armenian_music(row):
                continue

            tid = row.get("trove_id")
            if tid in seen_ids:
                continue

            seen_ids.add(tid)
            append_jsonl(row, OUT_JSONL)
            harvested += 1

        print("Saved:", harvested)

        next_cursor = find_next_cursor(payload)
        if not next_cursor:
            break

        cursor = next_cursor
        time.sleep(SLEEP_SECONDS)

    return harvested

# =========================
# CSV
# =========================

def jsonl_to_csv():
    columns = [
        "title",
        "date_or_period",
        "author_or_creator",
        "description_or_abstract",
        "url_to_original_object",
        "trove_id",
        "trove_url",
    ]

    with open(OUT_JSONL, "r", encoding="utf-8") as fin, open(OUT_CSV, "w", encoding="utf-8", newline="") as fout:
        writer = csv.DictWriter(fout, fieldnames=columns)
        writer.writeheader()
        for line in fin:
            obj = json.loads(line)
            writer.writerow({c: obj.get(c) for c in columns})

# =========================
# MAIN
# =========================

def main():
    if not TROVE_API_KEY:
        raise SystemExit("Add TROVE_API_KEY in PyCharm")

    total = harvest()

    if os.path.exists(OUT_JSONL):
        jsonl_to_csv()

    print("\nDONE")
    print("Rows:", total)


if __name__ == "__main__":
    main()