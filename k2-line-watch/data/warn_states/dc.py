"""District of Columbia: DOES posts one page per year, "Industry Closings and Layoffs WARN Notifications <year>", each
with a table of Notice Date, Organization Name, Number of Employees Affected, Effective Layoff Date and Code Type
(legend on the page: 1 = Layoff, 2 = Permanent Closure). No site addresses; every notice is in Washington, DC.
Jobs are "TBD" on some notices (left empty)."""
import datetime as dt
import urllib.error

from .common import get, row, tables

SOURCE = "DC Department of Employment Services WARN notifications"
PAGE = "https://does.dc.gov/page/industry-closings-and-layoffs-warn-notifications-%d" % dt.date.today().year
YEAR_URL = "https://does.dc.gov/page/industry-closings-and-layoffs-warn-notifications-%d"
KIND = {"1": "layoff", "2": "closure"}


def fetch():
    out = []
    for y in range(2023, dt.date.today().year + 1):
        url = YEAR_URL % y
        try:
            page = get(url)
        except urllib.error.HTTPError as e:
            if e.code == 404 and y == dt.date.today().year:   # new year's page not posted yet
                continue
            raise
        for t in tables(page):
            if not t or "Notice Date" not in t[0]:
                continue
            hdr = t[0]
            for cells in t[1:]:
                d = dict(zip(hdr, cells))
                n = next((v for k, v in d.items() if "Affected" in k), "")
                code = next((v for k, v in d.items() if "Code" in k), "").strip()[:1]
                out.append(row(d.get("Organization Name"), d.get("Notice Date"), city="Washington",
                               county="District of Columbia", jobs_=n if any(c.isdigit() for c in n) else None,
                               layoff_date=d.get("Effective Layoff Date", ""), kind=KIND.get(code, ""), url=url))
    return out
