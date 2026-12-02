"""Oregon: HECC's Rapid Response tracking system lists WARN notices 20 to a page (Track #, notification date, layoff
type, count, employer, city, link to the notice file). The list is newest first, so this reads pages until it passes
2023. The listing has no county column, so the reader asks the same listing once per county (the site's own County
filter, a plain GET) and tags the notices it returns. The Excel download sits behind an anti-forgery form post
(session cookie + token), which this project does not replay, so layoff dates and addresses are not available.
Notices whose city names another state (an out-of-state employer address for Oregon workers) keep the row but leave
city blank."""
import re
import urllib.error

from .common import get, row, text, SINCE, date

SOURCE = "Oregon HECC Rapid Response WARN listings"
PAGE = "https://ccwd.hecc.oregon.gov/Layoff/WARN"
BASE = "https://ccwd.hecc.oregon.gov"
COUNTIES = ["Baker", "Benton", "Clackamas", "Clatsop", "Columbia", "Coos", "Crook", "Curry", "Deschutes", "Douglas",
            "Gilliam", "Grant", "Harney", "Hood River", "Jackson", "Jefferson", "Josephine", "Klamath", "Lake", "Lane",
            "Lincoln", "Linn", "Malheur", "Marion", "Morrow", "Multnomah", "Polk", "Sherman", "Tillamook", "Umatilla",
            "Union", "Wallowa", "Wasco", "Washington", "Wheeler", "Yamhill"]
MAX_PAGES = 60


def rows_of(html):
    out = []
    for tr in re.findall(r"(?is)<tr>(.*?)</tr>", html):
        tds = re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)
        if len(tds) < 6:
            continue
        cells = [text(c).replace("\n", " ") for c in tds]
        if not re.fullmatch(r"\d+", cells[0]):
            continue
        link = re.search(r'href="([^"]*UploadIndex/\d+)"', tr)
        out.append(cells[:6] + [BASE + link.group(1) if link else PAGE])
    return out


def walk(query=""):
    """All listing rows for one query, newest first, stopping once a whole page is older than 2023."""
    out = []
    for p in range(1, MAX_PAGES + 1):
        html = get(PAGE + "?page=%d%s" % (p, query)).decode("utf-8", "ignore")
        rs = rows_of(html)
        out += rs
        if not rs or all(date(r[1]) < SINCE.isoformat() for r in rs):
            break
        if not re.search(r'PagedList-skipToNext"><a href=', html):
            break
    return out


def kind_of(t):
    t = t.lower()
    if "closure" in t:
        return "closure"
    if "layoff" in t or "reduction" in t:
        return "layoff"
    return ""


def fetch():
    listing = walk()
    county = {}
    for c in COUNTIES:
        try:
            for r in walk("&County=" + c.replace(" ", "+")):
                county.setdefault(r[0], c)
        except urllib.error.URLError:   # county is a nice-to-have: on a dropped connection stop asking, leave it blank
            break
    out = []
    for track, nd, typ, n, employer, city, url in listing:
        if re.search(r",\s*(?!OR\b)[A-Z]{2}\s*$", city):
            city = ""   # employer address in another state
        city = re.sub(r",\s*OR\s*$", "", city)
        out.append(row(employer, nd, city=city, county=county.get(track, ""), jobs_=n, kind=kind_of(typ),
                       industry="", url=url))
    return out
