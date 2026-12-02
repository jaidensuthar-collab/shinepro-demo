"""Missouri: the Office of Workforce Development posts WARN notices at jobs.mo.gov/warn/ (current year) and
jobs.mo.gov/warn/<year> (earlier years), as HTML tables. The site sits behind an Imperva/Incapsula bot check that
answers K2-Line-Watch's requests with a JavaScript challenge page instead of the table, so this reader reports the
state as blocked when it sees that page. If the agency ever lets plain requests through, the tables are parsed below
(columns as published: Date of Notice, Company, City, County?, Number Affected, ...; matched by header text)."""
import datetime as dt
import re
import urllib.error

from .common import Blocked, get, row, tables

SOURCE = "Missouri Office of Workforce Development WARN notices"
PAGE = "https://jobs.mo.gov/warn/"
YEAR = "https://jobs.mo.gov/warn/%d"


def _get(url):
    body = get(url)
    if b"_Incapsula_Resource" in body[:4000] or b"Incapsula incident" in body[:4000]:
        raise Blocked("%s returned an Incapsula bot-check page" % url)
    return body


def _parse(html, url):
    out = []
    for t in tables(html):
        if len(t) < 2:
            continue
        head = [h.lower() for h in t[0]]
        col = lambda *names: next((i for i, h in enumerate(head) if any(n in h for n in names)), None)
        c, d = col("company", "employer"), col("date")
        if c is None or d is None:
            continue
        ci, co, n, ld = col("city", "location"), col("county"), col("affected", "number", "employees"), col("layoff", "effective")
        g = lambda r, i: r[i] if i is not None and i < len(r) else ""
        for r in t[1:]:
            out.append(row(g(r, c), g(r, d), city=g(r, ci), county=g(r, co), jobs_=g(r, n),
                           layoff_date=g(r, ld) if ld != d else "", url=url))
    return out


def fetch():
    out = _parse(_get(PAGE), PAGE)
    for y in range(2023, dt.date.today().year):
        try:
            out += _parse(_get(YEAR % y), YEAR % y)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    return [r for r in out if r and not re.match(r"(?i)company|employer", r["site"])]
