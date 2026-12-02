"""New Jersey: NJ Department of Labor posts the current year's notices in one Excel file (Company, City, Month
Posted, Effective Date, Workforce Affected). Older years are only in PDFs on the same page, so this covers the
current year; earlier notices kept in data/sources/warn/nj.json stay as long as the runner keeps the file."""
import datetime as dt
import io

import openpyxl

from .common import get, row

SOURCE = "New Jersey Department of Labor WARN notices"
PAGE = "https://www.nj.gov/labor/employer-services/warn/"
FILE = "https://www.nj.gov/labor/assets/PDFs/WARN/WARN_Notice_Archive.xlsx"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def fetch():
    ws = openpyxl.load_workbook(io.BytesIO(get(FILE)), read_only=True, data_only=True).active
    today = dt.date.today()
    out = []
    for r in list(ws.iter_rows(values_only=True))[1:]:
        if not r or not r[0]:
            continue
        company, city, month, eff, n = (list(r) + [None] * 5)[:5]
        m = str(month or "").strip().lower()
        if m not in MONTHS:
            continue
        mi = MONTHS.index(m) + 1
        year = today.year if mi <= today.month else today.year - 1
        first_eff = str(eff).split(" - ")[0] if isinstance(eff, str) else eff
        out.append(row(company, dt.date(year, mi, 1), city=city, jobs_=n, layoff_date=first_eff, url=FILE))
    return out
