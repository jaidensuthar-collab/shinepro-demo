"""Rhode Island: the Department of Labor and Training links a "WARN Report" Excel workbook from its WARN page, with
one sheet per recent year plus "Previous Years": WARN Date, Date Received, Company Name, Location of Layoffs (town),
Number Affected (sometimes text such as "Up to 587 - Relocation offered"), Effective Date, Closing Yes/No, Union.
No street address or county."""
import io
import re
import urllib.parse

import openpyxl

from .common import get, row

SOURCE = "Rhode Island Department of Labor and Training WARN report"
PAGE = "https://dlt.ri.gov/employers/worker-adjustment-and-retraining-notification-warn"


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    links = re.findall(r"(?is)<a[^>]*href=\"([^\"]+\.xlsx?)\"[^>]*>(.*?)</a>", page)
    pick = [h for h, t in links if re.search(r"(?i)warn\s*report", t + " " + urllib.parse.unquote(h))]
    if not pick:
        raise RuntimeError("no WARN Report workbook linked on " + PAGE)
    url = urllib.parse.urljoin(PAGE, pick[0])
    wb = openpyxl.load_workbook(io.BytesIO(get(url)), data_only=True)
    out = []
    for ws in wb.worksheets:
        hdr = None
        for r in ws.iter_rows(values_only=True):
            cells = ["" if c is None else c for c in r]
            if hdr is None:
                if any(str(c).strip() == "WARN Date" for c in cells):
                    hdr = [str(c).strip() for c in cells]
                continue
            d = dict(zip(hdr, cells))
            company = next((v for k, v in d.items() if k.startswith("Company Name")), "")
            if not str(company).strip():
                continue
            loc = " ".join(str(d.get("Location of Layoffs", "")).split())
            loc = re.sub(r",?\s*(RI|Rhode Island)\.?$", "", loc).strip(" ,")
            if not loc or re.search(r"(?i)/|\band\b|&|rhode island|statewide|remote|united states|various|multiple", loc) \
                    or re.fullmatch(r"(?i)texas|massachusetts|connecticut|new york|california", loc):
                loc = ""
            n = d.get("Number Affected")
            closing = str(d.get("Closing Yes/No", "")).strip().lower()
            out.append(row(company, d.get("Date Received") or d.get("WARN Date"), city=loc,
                           jobs_=n if n not in ("", None) else None, layoff_date=d.get("Effective Date", ""),
                           kind="closure" if closing.startswith("yes") else "layoff" if closing.startswith("no") else "",
                           url=url))
    return out
