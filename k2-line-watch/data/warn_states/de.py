"""Delaware: the Department of Labor's Delaware JobLink site has a public WARN search (search/warn_lookups) whose
results list Employer, City, ZIP, LWIB Area, Notice Date and WARN Type; each result links to a detail page with the
company address and Number of Employees Affected. The reader searches one year at a time from 2023 and opens each
detail page (one request per notice; Delaware has only a handful a year).

The address and city are the ones on the notice, which for some notices is an out-of-state head office rather than
the Delaware site. Vermont and Maine run the same JobLink software and reuse joblink() below."""
import datetime as dt
import html as htmlmod
import re
import urllib.parse

from .common import get, row, tables, text

SOURCE = "Delaware Department of Labor WARN notices (Delaware JobLink)"
PAGE = "https://joblink.delaware.gov/search/warn_lookups/new"


def _detail(url):
    h = get(url).decode("utf-8", "ignore")
    pairs = re.findall(r"(?is)class=['\"]definition-list__title['\"][^>]*>(.*?)</h\d>\s*"
                       r"<[^>]*class=['\"]definition-list__definition['\"][^>]*>(.*?)</(?:p|dd|div)>", h)
    return {text(k).strip(): ", ".join(text(v).split("\n")) for k, v in pairs}


def joblink(base, county_from_area=None):
    """base: 'https://<host>/search/warn_lookups'. Returns rows for notices since 2023."""
    host = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(base))
    out = []
    for y in range(2023, dt.date.today().year + 1):
        q = {"utf8": "✓", "q[employer_name_cont]": "", "q[notice_on_gteq]": "%d-01-01" % y,
             "q[notice_on_lteq]": "%d-12-31" % y, "commit": "Search"}
        url = base + "?" + urllib.parse.urlencode(q)
        pages = 0
        while url and pages < 50:
            pages += 1
            h = get(url).decode("utf-8", "ignore")
            for tr in re.findall(r"(?is)<tr.*?</tr>", h):
                link = re.search(r"href=['\"]([^'\"]*warn_lookups/\d+)['\"]", tr)
                cells = (tables("<table>" + tr + "</table>") or [[]])[0]
                if not link or not cells or len(cells[0]) < 6:
                    continue
                employer, city, zipc, area, notice, wtype = cells[0][:6]
                durl = urllib.parse.urljoin(host, htmlmod.unescape(link.group(1)))
                d = _detail(durl)
                county = county_from_area(area) if county_from_area else ""
                wt = wtype.lower()
                out.append(row(d.get("Company Name") or employer, d.get("Notice Date") or notice, city=city,
                               county=county, address=d.get("Address", ""),
                               jobs_=d.get("Number of Employees Affected"),
                               kind="closure" if "clos" in wt else "layoff" if "layoff" in wt else "", url=durl))
            nxt = re.search(r"(?is)<a[^>]*class=['\"][^'\"]*next_page[^'\"]*['\"][^>]*href=['\"]([^'\"]+)['\"]", h) or \
                re.search(r"(?is)<a[^>]*href=['\"]([^'\"]+)['\"][^>]*class=['\"][^'\"]*next_page", h)
            url = urllib.parse.urljoin(host, htmlmod.unescape(nxt.group(1))) if nxt else None
    return out


def fetch():
    return joblink("https://joblink.delaware.gov/search/warn_lookups")
