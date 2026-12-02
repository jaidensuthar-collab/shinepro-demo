"""Pennsylvania: the Department of Labor & Industry posts WARN notices on one pa.gov page as accordions: one per
month ("November 2026"), each holding one accordion per notice whose body lists the address, COUNTY, # AFFECTED,
EFFECTIVE DATE and CLOSURE OR LAYOFF. The page gives no exact notice date, so notice_date is the first day of the
month the notice is filed under.

Year headings sit above each year's months (2026 and 2025 as accordion headings, older years as plain <h2>); if a
heading is missing, a month later than the one before it means the previous year. pa.gov sometimes answers our
agent with a bot-check page; get() then raises Blocked and the runner keeps the last file."""
import re

from .common import date, get, row, text

SOURCE = "Pennsylvania Department of Labor & Industry WARN notices"
PAGE = ("https://www.pa.gov/agencies/dli/programs-services/workforce-development-home/warn-requirements/"
        "warn-notices")
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


TOKENS = re.compile(
    r"(?is)cmp-accordion__main-heading[^\"]*\">\s*(20\d\d)\s*<"          # year heading (current years)
    r"|<h2>\s*(20\d\d)\s*</h2>"                                           # year heading (older years)
    r"|<span class=\"cmp-accordion__title\">(.*?)</span>"                    # month or company title
    r"|<div class=\"text[^\"]*\">\s*<div data-cmp-data-layer=\"[^\"]*\">(.*?)</div>")   # notice body


def fetch():
    h = get(PAGE).decode("utf-8", "ignore").replace("\u200b", "").replace("\u00a0", " ")
    out = []
    year, month, last_mi, company = None, "", None, ""
    for m in TOKENS.finditer(h):
        y = m.group(1) or m.group(2)
        if y:
            year, last_mi = int(y), None
            continue
        if m.group(3) is not None:
            title = " ".join(text(m.group(3)).split())
            if title.lower() in MONTHS:
                mi = MONTHS.index(title.lower()) + 1
                if year and last_mi is not None and mi > last_mi:
                    year -= 1           # months run newest first; a later month means the year before
                last_mi = mi
                month = "%d-%02d-01" % (year, mi) if year else ""
                company = ""
            else:
                company = title
            continue
        if not company or not month:
            continue
        body = text(m.group(4)).replace("# AFFECTED", "AFFECTED")
        head, _, rest = body.partition("COUNT")
        fields = {}
        for line in ("COUNT" + rest).split("\n") if rest else []:
            k, sep, v = line.partition(":")
            if sep:
                fields[k.strip().upper()] = " ".join(v.split())
        addr = ", ".join(" ".join(l.split()) for l in head.split("\n") if l.strip())
        cm = re.search(r"(?:^|,)\s*([A-Za-z .'-]+?),?\s+PA\b", addr)
        typ = fields.get("CLOSURE OR LAYOFF", "").lower()
        eff = fields.get("EFFECTIVE DATE") or fields.get("EFFECTIVE DATES", "")
        multi = len(re.findall(r"\bPA\b", addr)) > 1      # several sites in one notice: no single city
        out.append(row(company, month, city=cm.group(1).strip() if cm and not multi else "",
                       county=fields.get("COUNTY") or fields.get("COUNTIES", ""), address=addr,
                       jobs_=fields.get("AFFECTED"), layoff_date=date(eff),
                       kind="closure" if "clos" in typ else "layoff" if "layoff" in typ else "", url=PAGE))
        company = ""
    return out
