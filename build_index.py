#!/usr/bin/env python3
"""Builds index.html: the home page with the whole stock list built in.

Edit the site in index.template.html, not index.html. This script reads
index.template.html and stock.json (the Google Sheet copy saved by the stock job)
and writes index.html only when every check passes. If anything fails, the last
good index.html is left as it is.

Why: a first visit used to wait for the stock list to download before a car could
open. With the list inside the page, the car opens straight away. The live Google
Sheet is still checked after the page loads, so changes still arrive within minutes.
"""
import json
import os
import re
import subprocess
import sys

PIXEL_ID = "8468742039913652"
GA_ID = "G-X1G5XML4JL"
WORKER = "riman-capi.amarijon88.workers.dev"
TEMPLATE = "index.template.html"
OUTPUT = "index.html"
SETTINGS_MARK = "/* ---------- Settings: change these ---------- */"
CACHE_LINE = 'const cached = JSON.parse(localStorage.getItem("riman-stock") || "null");'
START_MARK = "  // Show the last known stock straight away, then refresh it from the sheet\n"
LIVE_MARK = "    CARS = rows.map(toCar).filter(c => c.title);\n    renderGrid();\n    if (!currentCar) openFromHash();\n"


def parse_gviz(text):
    """Same reading as the site's parseGviz(): labels from the header, first row as header if needed."""
    table = json.loads(text[text.index("{"): text.rindex("}") + 1])["table"]
    labels = [(c.get("label") or "").strip() for c in table["cols"]]
    rows = []
    for r in table["rows"]:
        cells = []
        for cell in r["c"]:
            if not cell:
                cells.append("")
                continue
            val = cell.get("f")
            if val is None:
                val = cell.get("v")
            cells.append("" if val is None else str(val))
        rows.append(cells)
    if all((not l) or re.fullmatch(r"[A-Z]{1,2}", l) for l in labels):
        labels = [v.strip() for v in (rows.pop(0) if rows else [])]
    out = []
    for r in rows:
        if not any(v != "" for v in r):
            continue
        d = {}
        for i, label in enumerate(labels):
            if label:
                d[label] = r[i] if i < len(r) else ""
        out.append(d)
    return out


def replace_once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"Template changed: expected 1 match, found {count}: {old[:60]!r}")
    return text.replace(old, new)


def build_page(template, rows):
    data = json.dumps(rows, indent=2, ensure_ascii=False).replace("</", "<\\/")
    block = (
        "/* ---------- Stock snapshot: every car in the sheet, built into this page ---------- */\n"
        "// The live sheet is still checked after the page loads. Link to one car with ?car=VEHICLE_ID.\n"
        "const STATIC_ROWS = " + data + ";\n\n"
    )
    s = replace_once(template, SETTINGS_MARK, block + SETTINGS_MARK)
    s = replace_once(s, START_MARK,
        "  // Snapshot: the stock is already in the page, so the saved copy and stock.json are skipped\n"
        "  if (typeof STATIC_ROWS !== \"undefined\") {\n"
        "    CARS = STATIC_ROWS.map(toCar).filter(c => c.title);\n"
        "    renderGrid();\n"
        "    openFromHash();\n"
        "    showingCache = true;\n"
        "  }\n"
        + START_MARK)
    s = replace_once(s, CACHE_LINE,
        'const cached = typeof STATIC_ROWS !== "undefined" ? null : JSON.parse(localStorage.getItem("riman-stock") || "null");')
    s = replace_once(s, LIVE_MARK,
        "    CARS = rows.map(toCar).filter(c => c.title);\n"
        "    renderGrid();\n"
        "    if (typeof STATIC_ROWS !== \"undefined\" && currentCar) {\n"
        "      const live = CARS.find(x => x.id === currentCar.id);\n"
        "      if (!live || live.price !== currentCar.price || live.sold !== currentCar.sold || live.reserved !== currentCar.reserved || live.available !== currentCar.available) closeSheet();\n"
        "    }\n"
        "    if (!currentCar) openFromHash();\n")
    return s


def check_page(page, rows):
    problems = []
    if sum(1 for r in rows if (r.get("title") or "").strip()) < 1:
        problems.append("no cars with a title in stock.json")
    if page.count("const STATIC_ROWS = ") != 1:
        problems.append("stock snapshot not built in exactly once")
    if page.count(f"fbq('init', '{PIXEL_ID}')") != 1:
        problems.append("Pixel init count is not 1")
    if PIXEL_ID not in page or GA_ID not in page or WORKER not in page:
        problems.append("tracking ID or server copy missing")
    if 'name="robots" content="noindex"' in page:
        problems.append("home page must not be noindex")
    scripts = "\n".join(re.findall(r"<script>(.*?)</script>", page, re.S))
    with open("/tmp/index_check.js", "w", encoding="utf-8") as f:
        f.write(scripts)
    res = subprocess.run(["node", "--check", "/tmp/index_check.js"], capture_output=True, text=True)
    if res.returncode != 0:
        problems.append("script syntax check failed: " + res.stderr[:300])
    if problems:
        raise SystemExit("index.html NOT updated: " + "; ".join(problems))


def main():
    with open("stock.json", encoding="utf-8") as f:
        rows = parse_gviz(f.read())
    with open(TEMPLATE, encoding="utf-8") as f:
        template = f.read()
    page = build_page(template, rows)
    tmp = OUTPUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    check_page(page, rows)
    os.replace(tmp, OUTPUT)
    print(f"index.html updated with {len(rows)} sheet rows")


if __name__ == "__main__":
    sys.exit(main())
