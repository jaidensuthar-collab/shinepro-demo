"""Virginia: Virginia Works (the state workforce agency, formerly VEC) lists every WARN notice on its WARN page and
links a CSV of the same list (warn_notices_<timestamp>.csv): Company, Notice Date, Impact Date, Employees Affected,
Location (city), Contact Person, Notice Type (Layoff/Closure), Collective Bargaining Unit. The page's HTML table also
carries the company's street address under the name, which the CSV leaves out, so the reader takes rows from the CSV
and the address from the page. No county."""
import csv
import html as htmlmod
import io
import re
import urllib.parse

from .common import date, get, row, text

SOURCE = "Virginia Works WARN notices"
PAGE = "https://www.virginiaworks.gov/warn-notices/"


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", htmlmod.unescape(s or "").lower())


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    # street address from the HTML table: first cell is "<company><br>street<br>city, VA zip"
    addr = {}
    for tr in re.findall(r"(?is)<tr.*?</tr>", page):
        tds = re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)
        if len(tds) < 2:
            continue
        lines = [l.strip() for l in text(tds[0]).split("\n") if l.strip()]
        if len(lines) >= 2:
            addr[(_norm(lines[0]), date(text(tds[1])))] = ", ".join(lines[1:])
    link = re.search(r"href=\"([^\"]*warn_notices[^\"]*\.csv)\"", page)
    if not link:
        raise RuntimeError("no CSV link on " + PAGE)
    url = urllib.parse.urljoin(PAGE, link.group(1))
    out = []
    for d in csv.DictReader(io.StringIO(get(url).decode("utf-8-sig", "ignore"))):
        d = {k.strip(): htmlmod.unescape((v or "").strip()) for k, v in d.items() if k}
        loc = re.sub(r",?\s*VA\.?\s*[\d-]*$", "", d.get("Location", "")).strip(" ,")
        if re.search(r"(?i)statewide|various|multiple|remote", loc):
            loc = ""
        nd = date(d.get("Notice Date"))
        t = d.get("Notice Type", "").lower()
        out.append(row(d.get("Company"), nd, city=loc, address=addr.get((_norm(d.get("Company")), nd), ""),
                       jobs_=d.get("Employees Affected"), layoff_date=d.get("Impact Date", ""),
                       kind="closure" if "clos" in t else "layoff" if "layoff" in t else "", url=PAGE))
    return out
