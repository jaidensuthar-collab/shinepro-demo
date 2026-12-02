"""North Carolina: NC Commerce publishes the current year's WARN summary as a table with an "Export Table Data" CSV
(County, WARN number, date of notice, date received by NC, effective date, company, Closure/Layoff, permanent or
temporary, number affected at this location, address, city), one row per affected location. Earlier years are on the
archives page as one PDF per year in the same layout, one line per row; those are read with `pdftotext -layout`.
notice_date is the date NC received the notice. Rows with county "N/A" are notices for remote or out-of-state workers;
their out-of-state address is left out."""
import csv
import io
import os
import re
import subprocess
import tempfile

from .common import SINCE, get, row

SOURCE = "North Carolina Department of Commerce WARN reports"
PAGE = "https://www.commerce.nc.gov/data-tools-reports/labor-market-data-tools/workforce-warn-reports"
BASE = "https://www.commerce.nc.gov"
CURRENT = BASE + "/data-tools-reports/labor-market-data-tools/workforce-warn-reports/report-workforce-warn-summary-list-%d"
ARCHIVES = BASE + "/data-tools-reports/labor-market-data-tools/workforce-warn-reports/warn-summary-report-archives"
D = r"\d{1,2}/\d{1,2}/\d{4}"
LINE = re.compile(rf"^(?P<county>\S.*?)\s{{2,}}(?P<num>\d{{9}})\s+(?P<dn>{D})?\s*(?P<dr>{D})\s+(?P<eff>{D})?\s*"
                  rf"(?P<name>.+?)\s+(?P<type>Closure|Layoff)\s+(?P<perm>Permanent|Temporary)\s+(?P<n>\d[\d,]*)\s+"
                  rf"(?P<addr>.+?)\s{{2,}}(?P<city>\S.*)$")


def _row(county, dn, dr, eff, name, typ, n, addr, city, url):
    county = county.strip()
    if county.upper() in ("N/A", "NA", ""):
        county = ""
        if re.search(r"\s[A-Z]{2}$", city.strip()):     # "Madison WI": out-of-state employer address
            addr, city = "", ""
    kind = typ.strip().lower() if typ.strip().lower() in ("closure", "layoff") else ""
    return row(name, dr or dn, city=city, county=county, address=addr, jobs_=n, layoff_date=eff, kind=kind, url=url)


def _pdf_text(pdf):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf)
    try:
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    finally:
        os.unlink(f.name)


def fetch():
    out = []
    # current year: the CSV behind "Export Table Data" (its file name changes with each update)
    import datetime as dt
    year = dt.date.today().year
    page = get(CURRENT % year).decode("utf-8", "ignore")
    m = re.search(r'href="([^"]+\.csv[^"]*)"[^>]*>\s*Export Table Data', page)
    if m:
        url = m.group(1).replace("&amp;", "&")
        for r in csv.DictReader(io.StringIO(get(url).decode("utf-8-sig", "ignore"))):
            out.append(_row(r.get("County", ""), r.get("Date of Notice", ""), r.get("Date Received by NC", ""),
                            r.get("Effective Date", ""), r.get("WARN Notice: WARN Notice Name", ""),
                            r.get("WARN notice type", ""), r.get("Number affected at this location", ""),
                            r.get("Address 1", ""), r.get("City", ""), CURRENT % year))
    # earlier years: one PDF per year on the archives page
    arch = get(ARCHIVES).decode("utf-8", "ignore")
    for path, y in sorted(set(re.findall(r'href="([^"]*listings-(\d{4})/open)"', arch))):
        if int(y) < SINCE.year or int(y) >= year:
            continue
        url = path if path.startswith("http") else BASE + path
        for line in _pdf_text(get(url)).splitlines():
            m = LINE.match(line)
            if m:
                g = m.groupdict()
                out.append(_row(g["county"], g["dn"], g["dr"], g["eff"], g["name"], g["type"], g["n"], g["addr"],
                                g["city"], url))
    return out
