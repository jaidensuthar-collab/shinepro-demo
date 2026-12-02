"""North Dakota: Job Service North Dakota publishes one PDF, "WARN Notices 2015 to Present" (Company Name, Location,
WARN Dated, Date of Layoff/Closure, Number Laid Off/Affected, Notes), linked from its Documents page. It is read with
pdftotext -layout: a row is anchored on its WARN-dated date; text-only lines just above a row carry the wrapped start
of its company name (left column) or location (middle column). Where a nationwide notice says how many were
reported in ND, that number is used. Remote/statewide/nationwide notices get an empty city; rows whose site is in
another state are dropped. North Dakota receives only a handful of notices a year."""
import datetime as dt
import os
import re
import subprocess
import tempfile

from .common import date, get, jobs, row

SOURCE = "Job Service North Dakota WARN notices"
PAGE = "https://www.jobsnd.com/documents"
FILE = "https://www.jobsnd.com/sites/www/files/documents/jsnd-documents/WARN%20Notices%202015%20to%20present.pdf"
DATA = re.compile(r"^(?P<pre>.*?\S)\s{2,}(?P<nd>\d{1,2}/\d{1,2}/\d{4})(?P<rest>.*)$")


def _text(pdf):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "warn.pdf")
        open(p, "wb").write(pdf)
        return subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, check=True,
                              text=True).stdout


def _segs(line):
    return [(m.start(), m.group()) for m in re.finditer(r"\S+(?: \S+)*", line)]


def fetch():
    out, pending = [], []
    for line in _text(get(FILE)).splitlines():
        if not line.strip() or re.match(r"\s*(Company Name|WARN Notices Received|\d+ of \d+\s*$)", line):
            if not line.strip():
                pending = []
            continue
        m = DATA.match(line)
        if not m:
            pending.append(line)
            continue
        datecol = m.start("nd")
        segs = _segs(m.group("pre"))
        name, loc = (segs[0][1], " ".join(s for _, s in segs[1:])) if len(segs) > 1 else ("", segs[0][1])
        if segs[0][0] > 30:          # the row line starts in the location column: name is all on earlier lines
            name, loc = "", " ".join(s for _, s in segs)
        jobs_pre = ""
        for p in pending:
            for col, s in _segs(p):
                if col < 30:
                    name = (s + " " + name).strip()
                elif col < datecol:
                    loc = (s + " " + loc).strip()
                elif col < datecol + 60:
                    jobs_pre += " " + s
        pending = []
        rest = m.group("rest")
        dates = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", rest)
        layoff = dates[0] if dates else ""
        nd = date(m.group("nd"))
        if layoff and nd and date(layoff) > str(dt.date.fromisoformat(nd).replace(year=int(nd[:4]) + 3)):
            layoff = dates[1] if len(dates) > 1 else ""        # e.g. "3/1/2032 - 4/30/2023" typo in source
        tail = re.sub(r"\d{1,2}/\d{1,2}/\d{4}", " ", rest)
        inn = re.search(r"\((\d[\d,]*) reported in ND\)", rest)
        first = re.search(r"\d[\d,]*", tail)
        n = jobs(inn.group(1)) if inn else jobs(first.group()) if first else None
        if loc.startswith("Nationwide") and "ND locations:" in loc:
            city = re.sub(r"[()]|&", "", loc.split("ND locations:")[1]).strip()
            city = ", ".join(c.strip() for c in city.split(",") if c.strip())
        elif re.fullmatch(r"(?i)(nationwide|statewide|remote|multiple sites)\b.*", loc):
            city = ""
        elif re.search(r",\s*ND\s*$", loc):
            city = re.sub(r",\s*ND\s*$", "", loc).replace(" & ", ", ")
        else:
            continue          # a site in another state (e.g. "Minnesota", "Watsonville, CA")
        out.append(row(name, nd, city=city, jobs_=n, layoff_date=layoff, url=FILE))
    return out
