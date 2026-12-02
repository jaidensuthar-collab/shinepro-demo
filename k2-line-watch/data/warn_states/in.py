"""Indiana: DWD lists every WARN notice it has (back to the late 2000s) in one HTML table on the current-notices
page (Company, City, Affected Workers, Notice Date, LO/CL Date, NAICS, Description, Notice Type). The agency publishes
no downloadable file. url is the row's notice PDF when it links one (most recent notices), else the page.
Notice type CL = closure, LO = layoff. No county or address is given."""
import re
import urllib.parse

from .common import get, row, tables

SOURCE = "Indiana Department of Workforce Development WARN notices"
PAGE = "https://www.in.gov/dwd/warn-notices/current-warn-notices/"


def _kind(t):
    t = t.upper()
    has_cl, has_lo = bool(re.search(r"\bCL\b", t)), bool(re.search(r"\bL/?O\b", t))
    if "POTENTIAL" in t or "PENDING" in t or (has_cl and has_lo):
        return ""
    return "closure" if has_cl else "layoff" if has_lo else ""


def fetch():
    html = get(PAGE).decode("utf-8", "ignore")
    head, out = None, []
    for tr in re.findall(r"(?is)<tr.*?</tr>", html):
        cells = (tables("<table>%s</table>" % tr) or [[]])[0]
        if not cells:
            continue
        r = cells[0]
        if r and r[0].strip().lower() == "company":
            head = [h.strip().lower() for h in r]
            col = lambda name: next(i for i, h in enumerate(head) if h.startswith(name))
            c, ci, n, nd, ld, naics, desc, typ = (col("company"), col("city"), col("affected"), col("notice date"),
                                                  col("lo/cl"), col("naics"), col("description"), col("notice type"))
            continue
        if head is None:
            continue
        r = r + [""] * (len(head) - len(r))
        ind = r[desc] if r[desc] not in ("", "N/A") else ""
        if r[naics] not in ("", "N/A") and ind:
            ind = "%s - %s" % (r[naics], ind)
        a = re.search(r'(?is)href="([^"]+\.pdf[^"]*)"', tr)
        out.append(row(r[c], r[nd], city=r[ci], jobs_=r[n], layoff_date=r[ld], kind=_kind(r[typ]), industry=ind,
                       url=urllib.parse.urljoin(PAGE, a.group(1)).replace(" ", "%20") if a else PAGE))
    return out
