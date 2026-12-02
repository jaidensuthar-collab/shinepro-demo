"""Illinois: DCEO publishes WARN data through Illinois workNet's layoff database (IEBS). Its public export is one xlsx:
sheet "Layoffs" has one row per affected location (address, city, county, NAICS, reason, expected/revised layoff,
initial date reported) and sheet "Scheduled Layoffs" has the dated layoff events per IEBS id, used for layoff_date.
Rows for locations outside Illinois (a handful of multi-state notices) are dropped."""
import io

import openpyxl

from .common import get, row

SOURCE = "Illinois DCEO WARN notices (Illinois workNet layoff database export)"
PAGE = "https://www.illinoisworknet.com/LayoffRecovery/Pages/IllinoisWARNData.aspx"
FILE = ("https://apps.illinoisworknet.com/iebs/api/public/export?search=&layoffTypes=&trade=0"
        "&dateReportedStart=Invalid%20Date&dateReportedEnd=Invalid%20Date&statuses=4&reasons=&eventCauses="
        "&naicsCodes=1&naicIndustries=&naics=&unionsInvolved=0&geolocation=1&cities=&counties=&lwias="
        "&includeAdditionalLwias=false&edrs=&lat=0&lng=0&distance=.5&memberType=1&users=&accessList=&bookmarked=false")
KIND = {"plant closure": "closure", "mass layoff": "layoff", "layoff": "layoff"}


def _sheet(wb, name):
    rows = list(wb[name].iter_rows(values_only=True))
    head = [str(h or "").strip() for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if r and any(r)]


def fetch():
    wb = openpyxl.load_workbook(io.BytesIO(get(FILE)), read_only=True, data_only=True)
    first = {}
    for s in _sheet(wb, "Scheduled Layoffs"):
        k, d = str(s.get("IEBS ID") or ""), s.get("Event Date")
        if k and d and (k not in first or d < first[k]):
            first[k] = d
    out = []
    for r in _sheet(wb, "Layoffs"):
        if r.get("WARN Notice") is False:
            continue
        if str(r.get("Location State") or "IL").strip().upper() not in ("IL", ""):
            continue
        n = r.get("Revised Layoff") or r.get("Expected Layoff")
        out.append(row(r.get("Location Name"), r.get("Initial Date Reported"), city=r.get("Location City"),
                       county=r.get("County"), address=r.get("Location Address"), jobs_=n,
                       layoff_date=first.get(str(r.get("IEBS Id") or ""), ""),
                       kind=KIND.get(str(r.get("Reason") or "").strip().lower(), ""),
                       industry=r.get("NAICS Codes") or r.get("Industry"), url=PAGE))
    return out
