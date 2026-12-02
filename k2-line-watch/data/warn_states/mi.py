"""Michigan: LEO Workforce Development lists WARN notices on its "Notices of Layoffs and Closures" page, fed by the
site's own search service (JSON, one HTML snippet per notice: site address(es), county, type of action, layoff date,
jobs). LEO only posts notices from 2025 on (plus a few late-2024 ones still open); older notices need a FOIA request,
so this covers ~Nov 2024 onward. The snippets carry no received date: notice_date is the "Original WARN Notice
(m/d/y)" date when the snippet links the PDF, else the date LEO posted the item (from its search path). A notice
listing several sites (address list or site table) becomes one row per site with jobs left empty, since LEO gives
only the notice total."""
import html as htmlmod
import json
import re
import urllib.parse

from .common import get, row, tables, text

SOURCE = "Michigan LEO Workforce Development WARN notices"
PAGE = "https://www.michigan.gov/leo/bureaus-agencies/wd/data-public-notices/warn-notices"
API = ("https://www.michigan.gov/leo/sxa/search/results/?s={8E97AB1D-D2D4-47F8-8CC4-3F1039C8854F}"
       "&itemid={BE81F7C2-36A8-4FDE-853C-B05B6E090055}&sig=&autoFireSearch=true"
       "&v={1FFFCC21-5151-4A2B-ABFC-F7FE4E5C9783}&p=%d&o=Created%%20Date%%20sort%%2CDescending")
STATE = re.compile(r"^(MI|Ml|Michigan)\b", re.I)


def _kind(t):
    t = t.lower()
    if "closure" in t and "layoff" not in t:
        return "closure"
    if "layoff" in t and "closure" not in t:
        return "layoff"
    return ""


def _addr(a):
    """'815 Opdyke Road, Suite 500, Auburn Hills, MI 48326' -> (street, city)."""
    parts = [p.strip() for p in a.split(",")]
    for i, p in enumerate(parts):
        if i and STATE.match(p):
            return ", ".join(parts[:i - 1]), parts[i - 1]
    return a, ""


def _one(res):
    h = res["Html"]
    title = re.search(r'(?is)<a class="content-title-link"[^>]*>(.*?)</a>', h)
    body = re.search(r"(?is)</a></div>\s*<div>(.*?)</div>\s*<div>", h)
    body = body.group(1) if body else h
    h3 = re.search(r"(?is)<h3>(.*?)</h3>", body)
    site = htmlmod.unescape(text(h3.group(1) if h3 else title.group(1) if title else ""))
    if h3:
        body = body.replace(h3.group(0), "")
    grid = re.search(r"(?is)<table.*?</table>", body)
    if grid:
        body = body.replace(grid.group(0), "")
    lines = [htmlmod.unescape(l).strip() for l in text(body).split("\n") if l.strip()]
    f, addrs, key = {}, [], None
    for l in lines:
        m = re.match(r"([A-Za-z ()/-]+?)\s*:\s*(.*)$", l)
        if m and len(m.group(1)) < 40 and not re.match(r"\d", l):
            key = m.group(1).strip().lower()
            f.setdefault(key, m.group(2).strip())
        elif key and key.startswith("site address"):
            addrs.append(l)
    if f.get("site address"):
        addrs.insert(0, f["site address"])
    sites = []
    for i, a in enumerate(addrs):     # addresses sometimes span "street" / "City, MI zip" lines
        if re.search(r",\s*(MI|Ml|Michigan)\b,?\s*\d{5}", a):
            if not re.match(r"\d", a) and i and re.match(r"\d", addrs[i - 1]):
                a = addrs[i - 1] + ", " + a
            sites.append(_addr(a))
    pdf = re.search(r'(?is)href="([^"]+\.pdf[^"]*)"', h)
    url = urllib.parse.urljoin(PAGE, htmlmod.unescape(pdf.group(1)).replace("\\", "")) if pdf else PAGE
    orig = re.search(r"(?i)original\s+warn\s+notice\s*\(([^)]+)\)", text(h))
    posted = re.search(r"SearchData/(\d{4})/(\d{2})/(\d{2})/", res.get("Path") or "")
    nd = orig.group(1) if orig else "%s-%s-%s" % posted.groups() if posted else ""
    county = f.get("county") or f.get("counties") or ""
    city = re.sub(r",?\s*(Michigan|MI)$", "", f.get("city") or f.get("cities") or "").strip()
    layoff = next((f[k] for k in ("first layoff date", "layoff date", "layoff dates", "commencing date",
                                  "closure date") if re.search(r"\d", f.get(k, ""))), "")
    jobs = f.get("number of jobs impacted") or f.get("number of jobs affected") or f.get("total number of jobs impacted")
    kind = _kind(f.get("type of company action", ""))
    common = dict(layoff_date=layoff, kind=kind, industry="")
    if grid:     # a Site / City / County table, one line per site (each may link its own notice PDF)
        t = tables(grid.group(0))[0]
        head = [c.lower() for c in t[0]]
        ci, co = next((i for i, c in enumerate(head) if "city" in c), None), next((i for i, c in enumerate(head) if "county" in c), None)
        trs = re.findall(r"(?is)<tr.*?</tr>", grid.group(0))[1:]
        out = []
        for tr, r in zip(trs, t[1:]):
            label = htmlmod.unescape(r[0]).strip()
            name = site if not label or re.match(r"(?i)site\s*\d*$", label) else "%s (%s)" % (site, label)
            a = re.search(r'(?is)href="([^"]+\.pdf[^"]*)"', tr)
            u = urllib.parse.urljoin(PAGE, htmlmod.unescape(a.group(1))) if a else url
            c = re.sub(r",?\s*(Michigan|MI)$", "", r[ci]).strip() if ci is not None and ci < len(r) else ""
            out.append(row(name, nd, city=c, county=r[co] if co is not None and co < len(r) else "",
                           jobs_=jobs if len(t) == 2 else None, url=u, **common))
        return out
    common["url"] = url
    if len(sites) <= 1:
        street, c = sites[0] if sites else ("", "")
        return [row(site, nd, city=c or city, county=county, address=street, jobs_=jobs, **common)]
    one_county = county if "," not in county else ""
    return [row(site, nd, city=c, county=one_county, address=street, jobs_=None, **common) for street, c in sites]


def fetch():
    res = json.loads(get(API % 1000))["Results"]
    out = []
    for r in res:
        out += _one(r)
    return out
