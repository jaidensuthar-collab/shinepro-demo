"""Maryland: the Maryland Department of Labor lists the current year's WARN notices in an HTML table on its WARN
page and keeps one page per earlier year (warn2023.shtml, warn2024.shtml, ...). Columns: Notice Date, NAICS Code,
Company, Location (street and city in one cell), Local Area (a county, or a multi-county workforce area such as
"Susquehanna" or "Upper Shore"), Total Employees, Effective Date, Type."""
import datetime as dt
import re

from .common import get, row, tables

SOURCE = "Maryland Department of Labor WARN notices"
PAGE = "https://labor.maryland.gov/employment/warn.shtml"
BASE = "https://labor.maryland.gov/employment/"
COUNTIES = ["Allegany", "Anne Arundel", "Calvert", "Caroline", "Carroll", "Cecil", "Charles", "Dorchester",
            "Frederick", "Garrett", "Harford", "Howard", "Kent", "Montgomery", "Prince George's", "Queen Anne's",
            "St. Mary's", "Somerset", "Talbot", "Washington", "Wicomico", "Worcester"]
STREET = (r"(?:Road|Rd|Drive|Dr|Street|St|Avenue|Ave|Boulevard|Blvd|Circle|Cir|Way|Pike|Lane|Ln|Court|Ct|Parkway|"
          r"Pkwy|Highway|Hwy|Place|Pl|Terrace|Ter|Turnpike|Tpke|Plaza|Square|Sq|Center|Ctr|Loop|Trail|Row|Alley|"
          r"Mall|Run|Crossing|Route|Rt)\.?")


def _county(area):
    a = area.replace("’", "'").replace("' s", "'s").strip()
    a = re.sub(r"(?i)\bBalto\b", "Baltimore", a)
    if re.match(r"(?i)baltimore city", a):
        return "Baltimore City"
    if re.match(r"(?i)baltimore (county|co\.?)$", a):
        return "Baltimore County"
    base = re.sub(r"(?i)\s+(county|co\.?)$", "", a).strip()
    for c in COUNTIES:
        if base.lower() == c.lower():
            return c
    return ""   # workforce regions (Susquehanna, Upper Shore, ...), "Baltimore" alone, out of state, statewide


UNIT = r"(?:(?:(?:Suites?|Ste|Unit|Bldgs?|Building|Room|Floor|HGR|Store)\b\.?|#)\s*[\w-]+|\d+(?:st|nd|rd|th)\s+Floor)"


def _city(loc):
    """'10 Loveton Circle Sparks, MD 21152' -> 'Sparks'; '3304 Hayman Drive, Federalsburg, MD 21629' -> 'Federalsburg'.
    Only Maryland addresses; '' when the city can't be told apart from the street."""
    loc = re.sub(r"\([^)]*\)", " ", loc.replace("\u2019", "'"))
    m = re.search(r"^(.*?)\s*,?\s*\b(?:MD|Maryland)\b\.?,?\s*(?:\d{5})?", loc.strip(), re.I)
    if not m:
        return ""
    head = " ".join(m.group(1).split()).strip(" ,")
    cands = []
    if "," in head:
        cands.append(head.rsplit(",", 1)[1].strip())
    m2 = re.search(r"^.*\b" + STREET + r"\s+(.+)$", head)
    if m2:
        cands.append(m2.group(1))
    m3 = re.search(UNIT + r"\s+([A-Za-z][A-Za-z.' -]*)$", head, re.I)
    if m3:
        cands.append(m3.group(1))
    for c in cands:
        prev = None
        while prev != c:
            prev = c
            c = re.sub(r"^(?:" + UNIT + r"[\s,]*)", "", c, flags=re.I).strip(" ,")
            c = re.sub(r"^(?:N|S|E|W|NE|NW|SE|SW)\.?\s+(?=\w)", "", c)
        if c and re.fullmatch(r"[A-Za-z][A-Za-z.' -]*", c):
            return c
    return ""


def _kind(t):
    t = t.lower()
    return "closure" if "closure" in t or "closing" in t else "layoff" if "layoff" in t else ""


def fetch():
    this_year = dt.date.today().year
    pages = [PAGE] + [BASE + "warn%d.shtml" % y for y in range(this_year - 1, 2022, -1)]
    out = []
    for url in pages:
        tbl = next((t for t in tables(get(url)) if t and "Notice Date" in t[0]), [])
        hdr = tbl[0] if tbl else []
        for cells in tbl[1:]:
            d = dict(zip(hdr, cells))
            loc = d.get("Location", "")
            typ = d.get("Type", "")
            r = row(d.get("Company"), d.get("Notice Date"), city=_city(loc), county=_county(d.get("Local Area", "")),
                    address=loc, jobs_=d.get("Total Employees"), layoff_date=d.get("Effective Date", ""),
                    kind=_kind(typ), industry=("NAICS " + d["NAICS Code"]) if d.get("NAICS Code") else "", url=url)
            if r:
                r["_update"] = "update" in typ.lower()
                out.append(r)
    # the same table can carry a notice and later an "...Update:" row for it; keep the original
    seen = {(r["site"].lower(), r["address"].lower()) for r in out if not r["_update"]}
    uniq = {}
    for r in out:
        if r.pop("_update") and (r["site"].lower(), r["address"].lower()) in seen:
            continue
        uniq.setdefault((r["site"], r["notice_date"], r["address"]), r)
    return list(uniq.values())
