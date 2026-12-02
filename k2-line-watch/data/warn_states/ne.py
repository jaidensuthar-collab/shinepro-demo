"""Nebraska: the Department of Labor lists WARN notices in one HTML table on its Layoffs and Downsizing (WARN) page
(Date, Company, Jobs Affected, Location), each company linked to the notice file; the table currently runs back to
2023 (the older year-archive reports on dol.nebraska.gov are empty for 2023 on). Location is a city or a list of
cities as DOL gives it; "Remote" locations get an empty city, "<name> County" goes to county."""
import re
import urllib.parse

from .common import get, row, tables

SOURCE = "Nebraska Department of Labor WARN notices"
PAGE = "https://dol.nebraska.gov/ReemploymentServices/LayoffServices/LayoffsAndDownsizingWARN"


def fetch():
    html = get(PAGE).decode("utf-8", "ignore")
    out, head = [], None
    for tr in re.findall(r"(?is)<tr.*?</tr>", html):
        t = tables("<table>%s</table>" % tr)
        r = t[0][0] if t and t[0] else []
        if not r:
            continue
        if head is None:
            if any("company" in c.lower() for c in r):
                head = [c.lower() for c in r]
            continue
        g = lambda name: r[next(i for i, h in enumerate(head) if name in h)]
        loc, county = g("location"), ""
        if re.fullmatch(r"(?i)remote( locations?)?", loc.strip()):
            loc = ""
        m = re.fullmatch(r"(?i)\s*(\w[\w ]*?)\s+county\s*", loc)
        if m:
            loc, county = "", m.group(1)
        a = re.search(r'(?is)href="([^"]+)"', tr)
        out.append(row(g("company"), g("date"), city=loc, county=county, jobs_=g("jobs"),
                       url=urllib.parse.urljoin(PAGE, a.group(1)) if a else PAGE))
    return out
