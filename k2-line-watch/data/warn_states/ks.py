"""Kansas: the Department of Commerce keeps WARN notices in KANSASWORKS' WARN lookup (search results: Employer, City,
ZIP, LWIB Area, Notice Date, WARN Type, 25 per page), with the job count and address only on each notice's detail
page. The reader searches notice dates from 2023-01-01, follows the result pages, and opens one detail page per
notice (about 1 request per notice, ~1 s apart). City/ZIP/address are the notice's contact address, which for some
employers is an out-of-state headquarters: when the ZIP is not a Kansas ZIP (66xxx/67xxx) city and address are left
empty. No county, layoff date or industry is published."""
import datetime as dt
import html as htmlmod
import re
import urllib.parse

from .common import SINCE, get, row, tables, text

SOURCE = "Kansas Department of Commerce WARN notices (KANSASWORKS)"
PAGE = "https://www.kansasworks.com/search/warn_lookups/new"
SEARCH = "https://www.kansasworks.com/search/warn_lookups"


def _detail(url):
    h = get(url).decode("utf-8", "ignore")
    pairs = re.findall(r"(?is)definition-list__title[^>]*>(.*?)</h3>\s*<p[^>]*definition-list__definition[^>]*>(.*?)</p>", h)
    return {text(k).strip().lower(): text(v) for k, v in pairs}


def fetch():
    q = {"utf8": "✓", "q[employer_name_cont]": "", "q[main_contact_contact_info_addresses_full_location_city_matches]": "",
         "q[zipcode_code_start]": "", "q[service_delivery_area_id_eq]": "", "q[notice_on_gteq]": SINCE.isoformat(),
         "q[notice_on_lteq]": dt.date.today().isoformat(), "q[notice_eq]": "", "commit": "Search"}
    url, seen_pages, results = SEARCH + "?" + urllib.parse.urlencode(q), set(), []
    while url and url not in seen_pages and len(seen_pages) < 100:
        seen_pages.add(url)
        h = get(url).decode("utf-8", "ignore")
        trs = re.findall(r"(?is)<tr.*?</tr>", h)
        for tr in trs:
            a = re.search(r'href="(/search/warn_lookups/\d+)"', tr)
            cells = (tables("<table>%s</table>" % tr) or [[]])[0]
            if a and cells and len(cells[0]) >= 6:
                results.append((urllib.parse.urljoin(SEARCH, a.group(1)), cells[0]))
        nxt = re.search(r'(?is)<a[^>]*href="([^"]+)"[^>]*>\s*Next', h)
        url = urllib.parse.urljoin(SEARCH, htmlmod.unescape(nxt.group(1))) if nxt else None
    out, done = [], set()
    for link, (employer, city, zipc, _area, notice, wtype) in results:
        if link in done:
            continue
        done.add(link)
        d = _detail(link)
        in_ks = bool(re.match(r"6[67]\d{3}", zipc.strip()))
        addr = d.get("address", "")
        if in_ks and city and city in addr:
            addr = addr.split(city)[0].strip(" ,")       # keep the street part
        out.append(row(d.get("company name") or employer, d.get("notice date") or notice,
                       city=city if in_ks else "", address=addr if in_ks else "",
                       jobs_=d.get("number of employees affected"), url=link))
    return out
