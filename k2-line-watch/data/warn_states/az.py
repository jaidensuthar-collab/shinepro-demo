"""Arizona: ARIZONA@WORK's WARN lookup on azjobconnection.gov. The search (notice date 2023-01-01 onward, sorted
newest first, 25 per page) gives employer, city, ZIP, workforce area and notice date; the worker count and street
address are only on each notice's detail page, so this reads one detail page per notice (about 230 requests for
2023 onward). County comes from the workforce area when that area is a single county ("City of Phoenix" is in
Maricopa); multi-county areas leave it blank. About a quarter of notices give only an out-of-state employer address
(headquarters of a company with Arizona workers); those keep the Arizona workforce-area county but leave city and
address blank so they are not mapped to the other state."""
import datetime as dt
import re
import urllib.parse

from .common import get, row, text

SOURCE = "Arizona Department of Economic Security / ARIZONA@WORK WARN notices"
PAGE = "https://www.azjobconnection.gov/search/warn_lookups/new"
BASE = "https://www.azjobconnection.gov"
SEARCH = BASE + "/search/warn_lookups"
MAX_PAGES = 40
AREA_COUNTY = {"city of phoenix": "Maricopa"}
AZ_COUNTIES = ["Apache", "Cochise", "Coconino", "Gila", "Graham", "Greenlee", "La Paz", "Maricopa", "Mohave", "Navajo",
               "Pima", "Pinal", "Santa Cruz", "Yavapai", "Yuma"]


def county_of(area):
    a = re.sub(r"^\d+\s*-\s*ARIZONA@WORK\s*-\s*", "", area or "", flags=re.I).strip()
    if a.lower() in AREA_COUNTY:
        return AREA_COUNTY[a.lower()]
    hits = [c for c in AZ_COUNTIES if re.search(r"\b%s\b" % c, a, re.I)]
    return hits[0] if len(hits) == 1 else ""


def detail(url):
    h = get(url).decode("utf-8", "ignore")
    d = {}
    for k, v in re.findall(r"(?s)definition-list__title'>(.*?)</h3>\s*<p class='definition-list__definition'>(.*?)</p>", h):
        d[text(k).lower()] = text(v)
    return d


def fetch():
    q = {"utf8": "✓", "q[employer_name_cont]": "", "q[notice_on_gteq]": "2023-01-01",
         "q[notice_on_lteq]": dt.date.today().isoformat(), "q[s]": "notice_on desc", "commit": "Search"}
    listing, seen = [], set()
    for p in range(1, MAX_PAGES + 1):
        h = get(SEARCH + "?" + urllib.parse.urlencode(dict(q, page=p))).decode("utf-8", "ignore")
        trs = re.findall(r"(?is)<tr>\s*<td>(.*?)</tr>", h)
        for tr in trs:
            link = re.search(r'href="(/search/warn_lookups/\d+)"', tr)
            cells = [text(c).replace("\n", " ") for c in re.findall(r"(?is)<td>(.*?)</td>", "<td>" + tr)]
            if link and link.group(1) not in seen and len(cells) >= 5:
                seen.add(link.group(1))
                listing.append((BASE + link.group(1), cells))
        if not trs or 'rel="next"' not in h and "page=%d&" % (p + 1) not in h.replace("&amp;", "&"):
            break
    out = []
    for url, (employer, city, zipc, area, nd) in ((u, c[:5]) for u, c in listing):
        d = detail(url)
        addr = " ".join(d.get("address", "").split())
        if (zipc and zipc != "00000" and not zipc.startswith(("85", "86"))) or (
                re.search(r",\s*([A-Z][a-z]+(?: [A-Z][a-z]+)?)\s+\d{5}", addr) and "Arizona" not in addr):
            city = addr = ""   # employer address outside Arizona
        out.append(row(d.get("company name") or employer, d.get("notice date") or nd,
                       city="" if city.lower() == "multiple" else city, county=county_of(area), address=addr,
                       jobs_=d.get("number of employees affected"), url=url))
    return out
