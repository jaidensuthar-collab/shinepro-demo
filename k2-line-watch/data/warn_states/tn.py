"""Tennessee: the Department of Labor and Workforce Development lists WARN notices on one reports page, the current
and previous years as HTML tables (Date of Posting, Company, County, Affected Workers, Closure/Layoff Date, Notice #)
and earlier years in year panels of one paragraph per notice ("Date Notice Posted: ... | Company: ... | County: ...").
No city, address or industry is given; each company name links to the notice letter (PDF). tn.gov has answered
403 to our agent at times; get() then raises Blocked and the runner keeps the previous file."""
import html as htmlmod
import re

from .common import get, row, text

SOURCE = "Tennessee Department of Labor and Workforce Development WARN notices"
PAGE = "https://www.tn.gov/workforce/general-resources/major-publications0/major-publications-redirect/reports.html"
BASE = "https://www.tn.gov"


def _t(s):
    return htmlmod.unescape(text(s)).replace("\n", " ").strip()


def _d(s):
    # 2023 entries are written 2023/9/25, which common.date() reads as month 23; turn them into ISO first.
    s = _t(s)
    m = re.search(r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b", s)
    return "%s-%s-%s" % m.groups() if m else s


def _link(cell):
    m = re.search(r'href="([^"]+)"', cell)
    if not m:
        return PAGE
    u = m.group(1)
    return u if u.startswith("http") else BASE + u


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    out, seen = [], set()

    def add(posted, company_html, county, workers, layoff, notice_no):
        key = (_t(notice_no), _t(company_html), _t(county))
        if key in seen:
            return
        seen.add(key)
        out.append(row(_t(company_html), _d(posted), county=_t(county).replace("Counties:", "").strip(),
                       jobs_=_t(workers), layoff_date=_d(re.split(r"\s+(?:to|/|-\s)\s*", _t(layoff))[0]),
                       url=_link(company_html)))

    for t in re.findall(r"(?is)<table.*?</table>", page):
        for tr in re.findall(r"(?is)<tr.*?</tr>", t):
            c = re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)
            if len(c) >= 6:
                add(c[0], c[1], c[2], c[3], c[4], c[5])

    for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", page):
        if "Date Notice Posted" not in p:
            continue
        f = {}
        for part in p.split("|"):
            m = re.match(r"(?is)\s*<strong>\s*([^<:]+):?\s*</strong>\s*:?(.*)", part)
            if m:
                f[_t(m.group(1)).rstrip(":").lower()] = m.group(2)
        county = f.get("county", f.get("counties", ""))
        add(f.get("date notice posted", ""), f.get("company", ""), county, f.get("affected workers", ""),
            f.get("closure/layoff date", ""), f.get("notice/type", ""))
    return out
