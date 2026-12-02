"""Massachusetts: the Executive Office of Labor and Workforce Development's WARN page links fiscal-year Excel
workbooks and a weekly CSV of the current fiscal year (columns RECEIVED, EMPLOYER, CITY/TOWN, REGION, DATE(S) OF
LAYOFFS, # EMPLOYEES IMPACTED; older workbooks have one sheet per region without the REGION column).

As of 2026-12 mass.gov answers our agent with 403, so get() raises Blocked and the runner records MA as blocked.
The parsing below follows the published layout but has not been run against the live files."""
import csv
import html as htmlmod
import io
import re
import urllib.parse

import openpyxl

from .common import get, row

SOURCE = "Massachusetts EOLWD WARN layoff and closure updates"
PAGE = ("https://www.mass.gov/info-details/"
        "worker-adjustment-and-retraining-notification-act-warn-layoff-and-closure-updates")


def _rows(grid, url):
    out, hdr = [], None
    for cells in grid:
        cells = ["" if c is None else c for c in cells]
        up = [str(c).strip().upper() for c in cells]
        if "EMPLOYER" in up and "RECEIVED" in up:
            hdr = up
            continue
        if not hdr:
            continue
        d = dict(zip(hdr, cells))
        n = next((v for k, v in d.items() if "EMPLOYEES" in k), None)
        lay = str(d.get("DATE(S) OF LAYOFFS", "") or "")
        out.append(row(d.get("EMPLOYER"), d.get("RECEIVED"), city=d.get("CITY/TOWN", ""),
                       jobs_=n if n not in ("", None) else None,
                       layoff_date=d.get("DATE(S) OF LAYOFFS") if not isinstance(d.get("DATE(S) OF LAYOFFS"), str)
                       else re.split(r"\s*(?:-|to|&|,)\s*", lay)[0], url=url))
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    hrefs = [urllib.parse.urljoin(PAGE, htmlmod.unescape(h)) for h in re.findall(r"href=\"([^\"]+)\"", page)]
    books = sorted({h for h in hrefs if "/doc/" in h and re.search(r"(?i)warn", h)})
    csvs = sorted({h for h in hrefs if re.search(r"(?i)\.csv(\?|$)", h)})
    out = []
    for url in books:
        b = get(url)
        if not b.startswith(b"PK"):
            continue    # not an xlsx (PDFs are also linked under /doc/)
        wb = openpyxl.load_workbook(io.BytesIO(b), data_only=True)
        for ws in wb.worksheets:
            out += _rows(ws.iter_rows(values_only=True), url)
    for url in csvs:
        out += _rows(csv.reader(io.StringIO(get(url).decode("utf-8-sig", "ignore"))), url)
    uniq = {}
    for r in out:
        if r:
            uniq.setdefault((r["site"], r["notice_date"], r["city"], r["jobs"]), r)
    return list(uniq.values())
