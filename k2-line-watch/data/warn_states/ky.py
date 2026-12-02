"""Kentucky: the Kentucky Career Center (Office of Employer and Apprenticeship Services) links two workbooks from its
Rapid Response / WARN page on kyworks.ky.gov: the current "WARN Notice Report" (re-issued under a dated file name) and
"Prior Year Warn Notices" (one sheet per year). Columns: Date Received, region, County, Company, NAICS, employees
affected, Closure or Layoff, projected date, notice link. No city or address is given. Notices filed for an
out-of-state office ("Out of State") or statewide keep an empty county. (The older kcc.ky.gov WARN page answered
401 to our agent; this reads the agency's current page.)"""
import io
import re

import openpyxl

from .common import get, row

SOURCE = "Kentucky Career Center WARN notices"
PAGE = "https://kyworks.ky.gov/Services/Pages/Rapid-Response-Layoffs-and-Closures.aspx"
BASE = "https://kyworks.ky.gov"


def col(header, *names, default=None):
    for i, h in enumerate(header):
        h = str(h or "").lower()
        if any(n in h for n in names):
            return i
    return default


def read(book, url):
    out = []
    wb = openpyxl.load_workbook(io.BytesIO(book), read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        h = rows[0]
        c_date, c_county, c_co = col(h, "date received", default=0), col(h, "county", default=2), col(h, "company", default=3)
        c_naics, c_n, c_kind = col(h, "naics"), col(h, "employees"), col(h, "closure or layoff")
        c_proj, c_url = col(h, "projected"), col(h, "notice url")
        for r in rows[1:]:
            r = list(r) + [None] * 16
            county = str(r[c_county] or "").strip()
            county = re.sub(r"\s*-\s*.*$", "", county)          # "Jefferson County - Louisville"
            if re.search(r"out of|statewide|multiple|various", county, re.I):
                county = ""
            kind = str(r[c_kind] or "").strip().lower() if c_kind is not None else ""
            naics = str(r[c_naics] or "").strip() if c_naics is not None else ""
            link = str(r[c_url] or "").strip() if c_url is not None else ""
            out.append(row(r[c_co], r[c_date], county=county, jobs_=r[c_n] if c_n is not None else None,
                           layoff_date=r[c_proj] if c_proj is not None else "",
                           kind=kind if kind in ("closure", "layoff") else "",
                           industry=("NAICS " + naics) if re.match(r"^\d{2,6}$", naics) else "",
                           url=link if link.startswith("http") else url))
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    links = []
    for href, label in re.findall(r'<a [^>]*href="([^"]+\.xlsx?)"[^>]*>([^<]*)', page):
        if re.search(r"warn notice report|prior year warn", label, re.I):
            links.append(href if href.startswith("http") else BASE + href)
    out, seen = [], set()
    for url in links:
        for r in read(get(url), url):
            if not r:
                continue
            key = (r["notice_date"], r["site"].lower(), r["jobs"])
            if key not in seen:
                seen.add(key)
                out.append(r)
    return out
