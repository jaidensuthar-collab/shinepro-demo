"""Utah: DWS lists WARN notices on one HTML page, one table per year (Date of Notice, Company Name, Location, Affected
Workers). Location is a city (or "Utah"/"Statewide", left blank here); no county, address, layoff date or type."""
import re

from .common import get, row, tables

SOURCE = "Utah Department of Workforce Services WARN notices"
PAGE = "https://jobs.utah.gov/employer/business/warnnotices.html"


def fetch():
    out = []
    for t in tables(get(PAGE)):
        if not t or [c.lower() for c in t[0][:2]] != ["date of notice", "company name"]:
            continue
        for r in t[1:]:
            if len(r) < 4:
                continue
            nd, company, loc, n = r[:4]
            nd = re.sub(r"/+", "/", nd).strip("/ ")
            loc = loc.strip()
            if re.fullmatch(r"(?i)(state of )?utah|statewide|various|multiple( locations)?", loc):
                loc = ""
            loc = re.sub(r"^SLC$", "Salt Lake City", loc)
            out.append(row(company, nd, city=loc, jobs_=n, url=PAGE))
    return out
