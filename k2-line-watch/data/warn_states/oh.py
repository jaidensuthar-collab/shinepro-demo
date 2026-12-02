"""Ohio: ODJFS posts one page per year (current year, plus archives back five years). Each page's table is fed by
a CSV on the state's asset host (dam.assets.ohio.gov) with Company, Date Received, URL (the notice PDF),
City/County, Layoff/Closure (2025 on), Potential Number Affected, Layoff Date(s), Phone, Union, Notice ID (2024).
The reader opens each year page, finds the CSV it links, and falls back to the table data embedded in the page.

As of 2026-12 jfs.ohio.gov answers our agent with its 404 error page on every URL (the WARN pages and the home page
alike), so the reader reports Ohio as blocked rather than guessing at file names."""
import csv
import html as htmlmod
import io
import json
import re
import urllib.error

from .common import Blocked, get, row

SOURCE = "Ohio Department of Job and Family Services WARN notices"
PAGE = ("https://jfs.ohio.gov/job-workforce-services/job-programs-and-services/submit-a-warn-notice/"
        "current-public-notices-of-layoffs-and-closures")
BASE = "https://jfs.ohio.gov/job-workforce-services/job-programs-and-services/submit-a-warn-notice/"
YEAR_PAGES = [  # (long path, short /page/ id the site also links)
    ("current-public-notices-of-layoffs-and-closures", "5WdZaPUb5CYbFx54YJDO6P"),
    ("2025-public-notices-of-layoffs-and-closures", "2dQudQxdOkV4jP1tMprcfG"),
    ("2024-public-notices-of-layoffs-and-closures", "563bsn4EbC71AtmhvGDq7v"),
    ("2023-public-notices-of-layoffs-and-closures", "4dSjYXHqFZeLYI5oxEh5wK"),
]
CSV_RE = re.compile(r"(?:https?:)?//dam\.assets\.ohio\.gov/raw/upload/[^\"'\\\s<>]+?\.csv")


def _page(path, pid):
    for url in (BASE + path, "https://jfs.ohio.gov/page/" + pid):
        try:
            return url, get(url).decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    return None, None


def _records(grid):
    """grid: list of rows (lists). Find the header row and yield dicts."""
    hdr_i = next((i for i, r in enumerate(grid) if r and "Company" in [c.strip() for c in r]
                  and any("Date Received" in c for c in r)), None)
    if hdr_i is None:
        return
    hdr = [c.strip() for c in grid[hdr_i]]
    for r in grid[hdr_i + 1:]:
        d = {}
        for k, v in zip(hdr, r):
            d.setdefault(k, v)          # first "Company" column wins (the second is a display copy)
        if d.get("Company", "").strip():
            yield d


def _rows(recs, src):
    out = []
    for d in recs:
        company = d.get("Company", "").strip()
        cc = [p.strip() for p in d.get("City/County", "").split("/")]
        city = county = ""
        if len(cc) >= 2 and not any(re.search(r"(?i)unknown|multiple|various|statewide", p) for p in cc):
            city, county = "/".join(cc[:-1]), cc[-1]
        lc = d.get("Layoff/Closure", "").strip().lower()
        kind = "closure" if lc.startswith("clos") else "layoff" if lc.startswith("layoff") else ""
        link = d.get("URL", "").strip()
        if link and not link.startswith("http"):
            link = "https://" + link.lstrip("/")
        out.append(row(company, d.get("Date Received", ""), city=city, county=county,
                       jobs_=d.get("Potential Number Affected", ""), layoff_date=d.get("Layoff Date(s)", ""),
                       kind=kind, url=link or src))
    return out


def parse_csv(text, src):
    lines = [l for l in text.splitlines() if l.strip(", ")]
    return _rows(_records(list(csv.reader(io.StringIO("\n".join(lines))))), src)


def parse_embedded(page, src):
    """Older page builds embed the parsed CSV as {"data":[[types],[header],...]}."""
    out = []
    for m in re.finditer(r'\{"data":\[\[.*?\],"errors"', htmlmod.unescape(page), re.S):
        try:
            grid = json.loads(m.group(0)[:-len(',"errors"')] + "}")["data"]
        except ValueError:
            continue
        out += _rows(_records(grid), src)
    return out


def fetch():
    try:
        get("https://jfs.ohio.gov/")
    except urllib.error.HTTPError as e:
        if e.code == 404:   # the home page itself "not found": the site is turning our agent away
            raise Blocked("jfs.ohio.gov answered 404 to its own home page and WARN pages (turns away automated readers)")
        raise
    out, seen_csv = [], set()
    for path, pid in YEAR_PAGES:
        url, page = _page(path, pid)
        if not page:
            continue
        csvs = [("https:" + c if c.startswith("//") else c) for c in CSV_RE.findall(page.replace("\\/", "/"))]
        got = []
        for c in dict.fromkeys(csvs):
            if c in seen_csv:
                continue
            seen_csv.add(c)
            got += parse_csv(get(c).decode("utf-8-sig", "ignore"), url)
        if not got:
            got = parse_embedded(page, url)
        out += got
    out = [r for r in out if r]
    # one row per notice: drop exact repeats across year files, and "UPDATE(D) X" rows whose original X is listed
    uniq = {}
    for r in out:
        uniq.setdefault((r["site"].lower(), r["notice_date"]), r)
    out = list(uniq.values())
    names = {r["site"].lower() for r in out}
    return [r for r in out if not (re.match(r"(?i)updated?\b", r["site"])
                                   and re.sub(r"(?i)^updated?\s*[-:]?\s*", "", r["site"]).lower() in names)]
