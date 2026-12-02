"""Colorado: CDLE's Layoff WARN list page links a Google Sheet for the current year and one per earlier year (in an
accordion). This reader takes the CDLE page, finds the sheet links for 2023 onward and reads each sheet's CSV export.
Status: cdle.colorado.gov answered 403 to the project's User-Agent when this was written (2026-12-02), so the sheet
parsing below is untested; the reader raises Blocked from the page fetch and the runner keeps the previous file."""
import csv
import io
import re

from .common import get, row

SOURCE = "Colorado Department of Labor and Employment WARN list"
PAGE = "https://cdle.colorado.gov/employers/layoff-separations/layoff-warn-list"


def sheet_csv(href):
    m = re.search(r"/spreadsheets/d/([\w-]+)", href) or re.search(r"[?&]id=([\w-]+)", href)
    if not m:
        return None
    gid = re.search(r"[#&?]gid=(\d+)", href)
    return "https://docs.google.com/spreadsheets/d/%s/export?format=csv%s" % (m.group(1), "&gid=" + gid.group(1) if gid else "")


def pick(r, *names):
    for k, v in r.items():
        kk = re.sub(r"[^a-z]", "", (k or "").lower())
        if any(kk.startswith(n) for n in names) and v not in (None, ""):
            return v
    return ""


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    links = []
    for href, label in re.findall(r'(?is)<a[^>]+href="([^"]*(?:docs\.google\.com/spreadsheets|drive\.google\.com/open)[^"]*)"[^>]*>(.*?)</a>', page):
        years = [int(y) for y in re.findall(r"20\d\d", re.sub(r"<[^>]+>", " ", label))]
        if years and max(years) < 2023:
            continue
        u = sheet_csv(href.replace("&amp;", "&"))
        if u and u not in links:
            links.append(u)
    out = []
    for u in links:
        lines = get(u).decode("utf-8", "ignore").splitlines()
        # skip any title rows above the header
        start = next((i for i, l in enumerate(lines[:10]) if re.search(r"(?i)company|employer", l)), 0)
        for r in csv.DictReader(io.StringIO("\n".join(lines[start:]))):
            reason = pick(r, "reason", "type")
            kind = "closure" if re.search(r"(?i)clos", reason) else "layoff" if re.search(r"(?i)layoff", reason) else ""
            out.append(row(pick(r, "companyname", "company", "employer"), pick(r, "warndate", "noticedate", "datereceived", "date"),
                           city=pick(r, "city"), county=pick(r, "county"), address=pick(r, "address", "location"),
                           jobs_=pick(r, "layofftotal", "total", "numberof", "affected"),
                           layoff_date=pick(r, "layoffdate", "effective"), kind=kind, industry=pick(r, "naics", "industry"),
                           url=PAGE))
    return out
