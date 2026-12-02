"""Montana: DLI's WARN notice page links one Excel file (Year, Date of Notice, Name of Company, County, Industry, Date
of Impact, Number of Employees Affected) whose file name changes with each update; the reader takes whatever .xlsx
the page links. No address. The County cell sometimes mixes in a city ("Bozeman/Gallatin") or lists several counties
("Ravalli/Pondera/Hill"): Montana county names go to county (joined with "/"), anything else to city; "Unknown" and
"Multiple ..." are left blank. Impact dates with an impossible year (a typo like 0202) are dropped."""
import io
import re
import urllib.parse

import openpyxl

from .common import get, row, date

SOURCE = "Montana Department of Labor & Industry WARN notices"
PAGE = "https://wsd.dli.mt.gov/wioa/related-links/warn-notice-page"
COUNTIES = {c.lower(): c for c in [
    "Beaverhead", "Big Horn", "Blaine", "Broadwater", "Carbon", "Carter", "Cascade", "Chouteau", "Custer", "Daniels",
    "Dawson", "Deer Lodge", "Fallon", "Fergus", "Flathead", "Gallatin", "Garfield", "Glacier", "Golden Valley", "Granite",
    "Hill", "Jefferson", "Judith Basin", "Lake", "Lewis and Clark", "Liberty", "Lincoln", "Madison", "McCone", "Meagher",
    "Mineral", "Missoula", "Musselshell", "Park", "Petroleum", "Phillips", "Pondera", "Powder River", "Powell", "Prairie",
    "Ravalli", "Richland", "Roosevelt", "Rosebud", "Sanders", "Sheridan", "Silver Bow", "Stillwater", "Sweet Grass",
    "Teton", "Toole", "Treasure", "Valley", "Wheatland", "Wibaux", "Yellowstone"]}
COUNTIES.update({"lewis & clark": "Lewis and Clark", "sweetgrass": "Sweet Grass", "butte-silver bow": "Silver Bow"})


def place(v):
    counties, cities = [], []
    for t in re.split(r"[/,]", str(v or "")):
        t = re.sub(r"(?i)\s+(cty|county|co\.?)$", "", t.strip())
        if not t or re.match(r"(?i)unknown|multiple|various|statewide", t):
            continue
        (counties if t.lower() in COUNTIES else cities).append(COUNTIES.get(t.lower(), t))
    return "/".join(counties), "/".join(cities)


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    m = re.search(r'href="([^"]*_docs/wioa/[^"]*warn[^"]*\.xlsx)"', page, re.I)
    if not m:
        raise RuntimeError("no WARN .xlsx link on the DLI page")
    url = urllib.parse.urljoin(PAGE, m.group(1))
    ws = openpyxl.load_workbook(io.BytesIO(get(url)), read_only=True, data_only=True).worksheets[0]
    hdr, out = None, []
    for r in ws.iter_rows(values_only=True):
        cells = [re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in r]
        if "name of company" in cells:
            hdr = cells
            continue
        if not hdr:
            continue
        v = dict(zip(hdr, r))
        county, city = place(v.get("county"))
        impact = date(v.get("date of impact"))
        out.append(row(v.get("name of company"), v.get("date of notice"), city=city, county=county,
                       jobs_=v.get("number of employees affected"), layoff_date=impact if impact[:2] in ("19", "20") else "",
                       industry=v.get("industry") or "", url=url))
    return out
