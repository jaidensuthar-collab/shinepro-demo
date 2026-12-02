"""New York: NYS DOL publishes WARN notices since 2025 on its Tableau Public dashboard (author "New York State
Department of Labor", linked from dol.ny.gov/warn-dashboard). Its "WARN List" sheet exports as CSV with one row per
impacted site: business, layoff start, notice date, posted date, site address, county, industry, layoff/closure,
affected workers.

2023 and 2024 notices are only on the archive pages dol.ny.gov/2023-warn-notices and /2024-warn-notices: a table
(company, region, date posted, notice dated) whose rows link to the notice PDF. Jobs, county, address and industry
come from those PDFs (pdftotext, or pypdf when pdftotext is missing). Amended notices appear once per amendment, so
only the latest-posted version of each notice is read, rescinded notices are dropped, and PDFs already parsed into
data/sources/warn/ny.json are reused (the archive years no longer change), so a re-run fetches only what is new.
A first run reads about 400 PDFs."""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile

from .common import date, get, jobs, row, tables

SOURCE = "New York State Department of Labor WARN dashboard and WARN notice archive"
PAGE = "https://dol.ny.gov/warn-dashboard"
TABLEAU = ("https://public.tableau.com/views/WorkerAdjustmentRetrainingNotificationWARN/WARNList.csv"
           "?:showVizHome=no")
ARCHIVES = ["https://dol.ny.gov/2023-warn-notices", "https://dol.ny.gov/2024-warn-notices"]
CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sources", "warn", "ny.json")


def _key(site, nd):
    s = re.sub(r"(?i)\b(inc|llc|l\.l\.c|corp|corporation|co|company|ltd|the|dba|d/b/a)\b\.?", "", site)
    return re.sub(r"[^a-z0-9]", "", s.lower())[:14], nd


def _city(addr):
    """'420 Park Ave S  New York, NY, 10016' -> 'New York'; '15 Richmond Ter, Staten Island, NY 10301' -> 'Staten Island'."""
    m = (re.search(r"^(.*?),?\s+NY\s*,?\s*\d{5}", addr.strip())
         or re.search(r"^(.*?),?\s+New York\s*,?\s*\d{5}", addr.strip()))
    if not m:
        return ""
    head = m.group(1)
    if "  " in head:
        return head.split("  ")[-1].strip(" ,")
    parts = [p.strip() for p in head.split(",")]
    if len(parts) > 2 and parts[-1].lower() == "new york" and not re.search(r"\d", parts[-2]):
        parts.pop()     # "..., Ronkonkoma, New York NY 11779"
    return parts[-1] if len(parts) > 1 and not re.search(r"\d", parts[-1]) else ""


def _dashboard():
    text = get(TABLEAU).decode("utf-8-sig", "ignore")
    best = {}
    for d in csv.DictReader(io.StringIO(text)):
        d = {k.strip(): (v or "").strip() for k, v in d.items() if k}
        n = next((v for k, v in d.items() if k.lower().startswith(("min. number", "number of affected"))), "")
        lc = d.get("Layoff or Closure?", "").lower()
        addr = re.sub(r"\s{2,}", ", ", d.get("Impacted Site Address", ""))
        r = row(d.get("Business Legal Name"), d.get("Date of WARN Notice") or d.get("Date Posted"),
                city=_city(d.get("Impacted Site Address", "")), county=d.get("Impacted Site County", ""),
                address=addr, jobs_=n, layoff_date=d.get("Date Layoff/Closure Starts", ""),
                kind="closure" if lc.startswith("clos") else "layoff" if lc.startswith("layoff") else "",
                industry=d.get("Industry", ""), url=PAGE)
        if r:   # the sheet repeats a few site rows; keep one per site
            k = (r["site"], r["notice_date"], r["address"])
            if k not in best or (r["jobs"] or 0) > (best[k]["jobs"] or 0):
                best[k] = r
    return list(best.values())


def _pdf_text(b):
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(b)
            f.flush()
            return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=60).stdout.decode(
                "utf-8", "ignore")
    import pypdf
    return "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(b)).pages)


def _field(t, *labels):
    for lab in labels:
        m = re.search(r"(?im)^\s*" + lab + r"\s*:\s*(.*)$", t)
        if m and m.group(1).strip(" -"):
            return m.group(1).strip()
    return ""


def _parse_pdf(t, site, nd, url):
    """One row per impacted site when the notice gives per-site counts, else one row for the notice."""
    t = re.sub(r"’", "'", t)
    m = re.search(r"(?im)^\s*Company:\s*\n\s*(.+)$", t)
    company = m.group(1).strip() if m and len(m.group(1).strip()) > 2 else site
    total = jobs(_field(t, r"Total Number of Affected Workers", r"Number Affected"))
    industry = re.sub(r"^[\d\-\s]+:\s*", "", _field(t, r"Industry Type"))
    lay = next((d for d in (date(re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", _field(t, lab))) for lab in
                (r"Layoff Start Date", r"Closure Start Date", r"Layoff Date", r"Closing Date")) if d), "")
    if re.search(r"(?i)Reason For Closure|Plant Closing|Closure Start Date|Classification:\s*Plant Closing", t):
        kind = "closure"
    elif re.search(r"(?i)Reason For Layoff|Plant Layoff|Layoff Start Date", t):
        kind = "layoff"
    else:
        kind = ""
    county0 = re.split(r"\|", _field(t, r"County", r"Counties"))[0].strip(" ,")
    sites = []
    for blk in re.split(r"(?im)^\s*Event Numbers?:", t)[1:]:
        am = re.search(r"(?ims)^\s*Address:\s*(.+?)(?=^\s*(?:Number of|Total Number|Date of Notice|Region|County|DOL|"
                       r"Local|Union|Event)\b|\Z)", blk)
        nm = re.search(r"(?im)Number of Affected Employees at Site:\s*([\d,]+)", blk)
        cm = re.search(r"(?im)^\s*County:\s*([^|\n]+)", blk)
        if am:
            sites.append((" ".join(am.group(1).split()), jobs(nm.group(1)) if nm else None,
                          cm.group(1).strip() if cm else ""))
        for a, n in re.findall(r"(?m)^\s*(?:Addresses:)?\s*([^\n:]+?)\s*\((\d[\d,]*) employees? affected\)", blk):
            sites.append((" ".join(a.split()), jobs(n), ""))
    out = []
    counted = [s for s in sites if s[1] is not None]
    if len(counted) >= 2:
        for a, n, c in counted:
            out.append(row(company, nd, city=_city(a), county=c, address=a, jobs_=n, layoff_date=lay,
                           kind=kind, industry=industry, url=url))
    else:
        a = sites[0][0] if sites else ""
        c = (sites[0][2] if sites else "") or county0
        n = total if total is not None else (sites[0][1] if sites else None)
        out.append(row(company, nd, city=_city(a), county=c, address=a, jobs_=n, layoff_date=lay, kind=kind,
                       industry=industry, url=url))
    return [r for r in out if r]


def _archive(cached):
    groups = {}
    for page in ARCHIVES:
        h = get(page).decode("utf-8", "ignore")
        trs = re.findall(r"(?is)<tr.*?</tr>", h)
        for tr in trs:
            link = re.search(r'href="([^"]+)"', tr)
            cells = tables("<table>" + tr + "</table>")[0]
            if not link or not cells or len(cells[0]) < 4:
                continue
            company, region, posted, dated = cells[0][:4]
            nd = date(dated)
            if not nd:
                continue
            url = link.group(1).strip()
            url = url if url.startswith("http") else "https://dol.ny.gov" + url
            g = groups.setdefault(_key(company, nd), {"rescinded": False, "best": None})
            g["rescinded"] |= "rescind" in dated.lower()
            cand = (date(posted) or nd, company, nd, url)
            if g["best"] is None or cand[0] > g["best"][0]:
                g["best"] = cand
    out = []
    for g in groups.values():
        if g["rescinded"] or g["best"][2] < "2023-01-01":
            continue
        _, company, nd, url = g["best"]
        if url in cached:
            out += cached[url]
            continue
        b = get(url)
        if not b.startswith(b"%PDF"):
            out.append(row(company, nd, url=url))
            continue
        out += _parse_pdf(_pdf_text(b), company, nd, url)
    return out


def fetch():
    cached = {}
    try:
        for r in json.load(open(CACHE)).get("notices", []):
            if r.get("url", "").startswith("https://dol.ny.gov/warn-") and r["url"] != PAGE:
                cached.setdefault(r["url"], []).append(r)
    except (OSError, ValueError):
        pass
    dash = _dashboard()
    have = {_key(r["site"], r["notice_date"]) for r in dash}
    return dash + [r for r in _archive(cached) if _key(r["site"], r["notice_date"]) not in have]
