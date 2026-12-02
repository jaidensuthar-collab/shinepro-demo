"""Iowa: Iowa Workforce Development publishes the "WARN Log" Excel file (one sheet per year, one row per affected
site: Company, Address, City, County, St, ZIP, Notice Type, Emp #, Notice Date, Layoff Date, Local Workforce Area,
Industry). Rows typed "Amendment ..." revise an earlier notice (extra workers, new date, smaller count) and are
skipped so each notice counts once; a row with a blank type continues the notice above it (another site of the same
notice). Sites outside Iowa (a few out-of-state rows) are dropped. Industry is a NAICS sector name."""
import io
import re

import openpyxl

from .common import get, row

SOURCE = "Iowa Workforce Development WARN Log"
PAGE = "https://workforce.iowa.gov/employers/resources/warn"
FILE = "https://workforce.iowa.gov/media/1190/download?inline"


def fetch():
    wb = openpyxl.load_workbook(io.BytesIO(get(FILE)), read_only=True, data_only=True)
    out = []
    for ws in wb:
        if not re.fullmatch(r"\s*20\d\d\s*", ws.title):
            continue          # year sheets only (the workbook also has a scratch "Sheet2")
        head, last = None, ""
        for r in ws.iter_rows(values_only=True):
            r = list(r[:12]) + [None] * max(0, 12 - len(r))
            if head is None:
                if str(r[0] or "").strip().lower() == "company":
                    head = r
                continue
            if not r[0]:
                continue
            typ = " ".join(str(r[6] or "").split()) or last
            last = typ
            if typ.lower().startswith("amendment"):
                continue
            if str(r[4] or "IA").strip().upper() not in ("IA", ""):
                continue
            kind = "closure" if typ.lower().startswith("clos") else "layoff" if "layoff" in typ.lower() else ""
            out.append(row(r[0], r[8], city=r[2], county=r[3], address=r[1], jobs_=r[7], layoff_date=r[9], kind=kind,
                           industry=r[11], url=FILE))
    return out
