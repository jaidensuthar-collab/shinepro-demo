"""Alabama: the Alabama Department of Workforce publishes its whole WARN list (1998 to date) as one CSV with no header
row: WARN id, Closure/Layoff, initial report date, planned starting date, company, city, affected employees,
internal id. The same list is shown as a table on the WARN page. No county, address or industry is given.
Commas inside company names are dropped in the CSV ("North America  Inc.")."""
import csv
import io

from .common import get, row

SOURCE = "Alabama Department of Workforce WARN list"
PAGE = "https://workforce.alabama.gov/warn-list/"
FILE = "https://workforce.alabama.gov/documents/warn-list/"
KINDS = {"closure": "closure", "closing": "closure", "layoff": "layoff"}


def fetch():
    out = []
    for r in csv.reader(io.StringIO(get(FILE).decode("utf-8-sig", "ignore"))):
        if len(r) < 7 or not r[0].upper().startswith("AL"):
            continue
        _id, typ, notice, start, company, city, n = r[:7]
        kind = KINDS.get(typ.replace("*", "").strip().lower(), "")
        out.append(row(company, notice, city=city, jobs_=n, layoff_date=start, kind=kind, url=PAGE))
    return out
