"""Alaska: DOLWD Rapid Response lists WARN notices in one HTML table (Company, Location, Notice Date, Layoff Date,
Employees Affected, Notes), each linking the notice letter. kind comes from Notes when it says Closure or Layoff.
Few notices per year; no county or address."""
import re
import urllib.parse

from .common import get, row, text

SOURCE = "Alaska Department of Labor and Workforce Development WARN notices"
PAGE = "https://jobs.alaska.gov/RR/WARN_notices.htm"


def fetch():
    html = get(PAGE).decode("utf-8", "ignore")
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", html):
        cells = [text(c).replace("\n", " ") for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]
        if len(cells) < 5 or cells[0].lower() in ("company", "name"):
            continue
        name, loc, nd, ld, n = cells[:5]
        notes = cells[5] if len(cells) > 5 else ""
        kind = "closure" if re.search(r"(?i)closure", notes) else "layoff" if re.search(r"(?i)layoff", notes) else ""
        link = re.search(r'href="([^"]+\.pdf)"', tr, re.I)
        out.append(row(name, nd, city=loc, jobs_=n, layoff_date=ld, kind=kind,
                       url=urllib.parse.urljoin(PAGE, link.group(1)) if link else PAGE))
    return out
