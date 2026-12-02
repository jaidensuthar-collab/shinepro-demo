"""Wisconsin: DWD posts the current year's layoff notices on its WARN page and each earlier year on
/dislocatedworker/layoff-notices/<year>, as one HTML table per month (Company, City, Affected Workers (Change),
Notice Received, Original Notice Type / Update Type, Layoff Begin Date, NAICS Description, County, WDA).
Rows titled "UPDATE n - <company>" revise the notice above them: per DWD's legend the latest revision carries the
total workers affected, so updates are folded into their original notice (jobs and layoff date) rather than kept as
separate notices, and notices with a rescission (RN) update are dropped. CL = facility closure, WR = workforce
reduction. Some rows cover several cities/counties of one region in a single line, as DWD lists them."""
import datetime as dt
import re
import urllib.error
import urllib.parse

from .common import get, jobs, row, tables

SOURCE = "Wisconsin Department of Workforce Development layoff (WARN) notices"
PAGE = "https://dwd.wisconsin.gov/dislocatedworker/warn/"
YEAR = "https://dwd.wisconsin.gov/dislocatedworker/layoff-notices/%d"


def _cells(tr):
    t = tables("<table>%s</table>" % tr)
    return t[0][0] if t and t[0] else []


def _parse(html, page):
    out, last = [], {}
    for tbl in re.findall(r"(?is)<table.*?</table>", html):
        trs = re.findall(r"(?is)<tr.*?</tr>", tbl)
        head = [h.lower() for h in _cells(trs[0])] if trs else []
        if len(head) < 8 or not head[0].startswith("company"):
            continue     # "Updates to Previously Filed Notices" index tables (two columns)
        for tr in trs[1:]:
            r = _cells(tr)
            if len(r) < 8 or not any(r):
                continue
            name = r[0].split(" * ")[0].strip()
            a = re.search(r'(?is)href="([^"]+\.pdf[^"]*)"', tr)
            url = urllib.parse.urljoin(page, a.group(1)) if a else page
            typ = r[4].upper()
            m = re.match(r"(?i)update\s*\d*\s*-\s*(.*)", name)
            if m:
                orig = last.get(m.group(1).strip().lower()) or last.get(re.sub(r"\W", "", m.group(1).lower()))
                if orig is None:
                    continue
                if "RN" in re.findall(r"[A-Z]+", typ):
                    orig["rescinded"] = True
                n = jobs(r[2].split("(")[0]) if re.match(r"\s*-?\d", r[2]) else None
                if n is not None and n >= 0:
                    orig["jobs"] = n
                if r[5] and r[5].lower() not in ("unknown", "tbd"):
                    orig["layoff"] = r[5]
                continue
            codes = set(re.findall(r"[A-Z]+", typ))
            kind = "closure" if codes == {"CL"} else "layoff" if codes == {"WR"} else ""
            rec = {"site": name, "date": r[3], "city": r[1], "county": r[7], "industry": r[6], "url": url,
                   "jobs": jobs(r[2]) if re.match(r"\s*\d", r[2]) else None, "kind": kind,
                   "layoff": r[5] if r[5].lower() not in ("unknown", "tbd") else ""}
            out.append(rec)
            last[name.lower()] = rec
            last[re.sub(r"\W", "", name.lower())] = rec
    return out


def fetch():
    recs = _parse(get(PAGE).decode("utf-8", "ignore"), PAGE)
    for y in range(2023, dt.date.today().year):
        try:
            recs += _parse(get(YEAR % y).decode("utf-8", "ignore"), YEAR % y)
        except urllib.error.HTTPError as e:
            if e.code != 404:     # a year not yet moved to the archive
                raise
    out, seen = [], set()
    for x in recs:
        key = (x["site"].lower(), x["date"], x["city"].lower(), x["jobs"])
        if x.get("rescinded") or key in seen:
            continue
        seen.add(key)
        out.append(row(x["site"], x["date"], city=x["city"], county=x["county"], jobs_=x["jobs"],
                       layoff_date=x["layoff"], kind=x["kind"], industry=x["industry"], url=x["url"]))
    return out
