"""New Mexico: Workforce Solutions' Rapid Response page links WARN notice lists as PDFs (one per year). This reader takes
the PDFs for 2023 onward and reads them with pdftotext -layout, mapping columns from the header line.
Status: www.dws.state.nm.us rejected the project's requests when this was written (2026-12-02): a WAF "Request
Rejected" page (common.get raises Blocked) or a reset connection. The column mapping below is therefore untested
against the live PDFs; rows are kept only when they carry a parseable date and the header line was recognized."""
import os
import re
import subprocess
import tempfile

from .common import get, row, date

SOURCE = "New Mexico Department of Workforce Solutions WARN notices"
PAGE = "https://www.dws.state.nm.us/Rapid-Response"
BASE = "https://www.dws.state.nm.us/"
FIELDS = [("site", r"company|employer|business"), ("notice_date", r"notice|received|warn date"),
          ("layoff_date", r"layoff date|effective|separation"), ("jobs", r"employees|affected|workers|number"),
          ("city", r"city|location"), ("county", r"county"), ("address", r"address")]


def layout(pdf):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "n.pdf")
        open(p, "wb").write(pdf)
        return subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")


def parse(txt, url):
    out, cols = [], None
    for line in txt.splitlines():
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip()) if c.strip()]
        if not cells:
            continue
        low = [c.lower() for c in cells]
        if any(re.search(FIELDS[0][1], c) for c in low) and len(cells) >= 3 and not any(date(c) for c in cells):
            cols = {}
            for i, c in enumerate(low):
                for k, pat in FIELDS:
                    if k not in cols and re.search(pat, c):
                        cols[k] = i
                        break
            continue
        if not cols or len(cells) != len(low) or "site" not in cols or "notice_date" not in cols:
            continue
        if len(cells) < max(cols.values()) + 1:
            continue
        v = {k: cells[i] for k, i in cols.items()}
        if not date(v["notice_date"]):
            continue
        out.append(row(v["site"], v["notice_date"], city=v.get("city", ""), county=v.get("county", ""),
                       address=v.get("address", ""), jobs_=v.get("jobs"), layoff_date=v.get("layoff_date", ""), url=url))
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    out = []
    for href in dict.fromkeys(re.findall(r'href="([^"]*WARN[^"]*\.pdf)"', page, re.I)):
        years = [int(y) for y in re.findall(r"20\d\d", href)]
        if years and max(years) < 2023:
            continue
        url = href if href.startswith("http") else BASE + href.lstrip("/")
        out += parse(layout(get(url)), url)
    return out
