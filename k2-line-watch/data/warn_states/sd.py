"""South Dakota: the Department of Labor and Regulation lists all WARN notices it has (2007 on) in one HTML table on
its WARN notices page (Company, Location, Date Received, Employees Affected), each company linked to the notice PDF.
Location is a city or a comma list of cities; "n/a", "Nationwide" and "Remote" give an empty city."""
import re
import urllib.parse

from .common import get, row, tables

SOURCE = "South Dakota Department of Labor and Regulation WARN notices"
PAGE = "https://dlr.sd.gov/workforce_services/businesses/warn_notices.aspx"


def fetch():
    html = get(PAGE).decode("utf-8", "ignore")
    out, head = [], None
    for tr in re.findall(r"(?is)<tr.*?</tr>", html):
        t = tables("<table>%s</table>" % tr)
        r = t[0][0] if t and t[0] else []
        if not r:
            continue
        if head is None or r[0].strip().lower() == "company":
            if any("company" in c.lower() for c in r):
                head = [c.lower() for c in r]
            continue
        g = lambda name: r[next(i for i, h in enumerate(head) if name in h)] if len(r) == len(head) else ""
        loc = g("location")
        if re.fullmatch(r"(?i)\s*(n/?a|nationwide|remote|statewide|various)\s*", loc):
            loc = ""
        a = re.search(r'(?is)href="([^"]+)"', tr)
        out.append(row(g("company"), g("date"), city=loc, jobs_=g("employees"),
                       url=urllib.parse.urljoin(PAGE, a.group(1)) if a else PAGE))
    return out
