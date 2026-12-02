"""South Carolina: the Department of Employment and Workforce posts one PDF WARN report per year on SC Works
(Company, County, Notice Date, Layoff/Closure Date, Impacted, Layoff/Closure type, Address), re-issued as the year
goes on; this reads the newest report for each year since 2023. The PDF cells wrap onto several lines, so the
table is rebuilt from pdftotext's word positions: each notice is anchored on its Notice Date and the words around it
are sorted into columns by x position. The address is the employer's notice address; when it is outside South
Carolina (an out-of-state headquarters) it is left out so it is not mistaken for the site. Needs `pdftotext`."""
import collections
import os
import re
import subprocess
import tempfile

from .common import SINCE, get, row

SOURCE = "South Carolina Department of Employment and Workforce WARN reports"
PAGE = "https://scworks.org/employer/employer-programs/risk-closing/layoff-notification-reports"
BASE = "https://scworks.org"
COUNTIES = set("""Abbeville Aiken Allendale Anderson Bamberg Barnwell Beaufort Berkeley Calhoun Charleston Cherokee Chester
Chesterfield Clarendon Colleton Darlington Dillon Dorchester Edgefield Fairfield Florence Georgetown Greenville Greenwood
Hampton Horry Jasper Kershaw Lancaster Laurens Lee Lexington McCormick Marion Marlboro Newberry Oconee Orangeburg Pickens
Richland Saluda Spartanburg Sumter Union Williamsburg York Statewide Multiple""".split())
DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
NUM = re.compile(r"^\d[\d,]*$")


def reports(html):
    """Newest report PDF for each year >= SINCE.year, from the links on the page."""
    best = {}
    for href in re.findall(r'href="([^"]+\.pdf)"', html):
        name = re.sub(r"%20|_", " ", href.rsplit("/", 1)[-1])
        m = re.match(r"(\d{4}) South Carolina WARN Report (\d{2})(\d{2})(\d{4})", name, re.I)
        if not m or int(m.group(1)) < SINCE.year:
            continue
        stamp = m.group(4) + m.group(2) + m.group(3)
        if m.group(1) not in best or stamp > best[m.group(1)][0]:
            best[m.group(1)] = (stamp, href if href.startswith("http") else BASE + href)
    return [u for _, u in sorted(best.values())]


def words(pdf):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf)
    try:
        tsv = subprocess.run(["pdftotext", "-tsv", f.name, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    finally:
        os.unlink(f.name)
    pages = collections.defaultdict(list)
    for line in tsv.splitlines()[1:]:
        p = line.split("\t")
        if len(p) < 12 or p[0] != "5" or not p[11].strip():
            continue
        x, y, w, t = float(p[6]), float(p[7]), float(p[8]), p[11].strip()
        m = re.match(r"^(.*[A-Za-z)])(\d{1,2}/\d{1,2}/\d{4})$", t)    # "Multiple1/8/2026": county ran into the date
        if m:
            cut = x + w * len(m.group(1)) / len(t)
            pages[p[1]].append((x, y, cut, m.group(1)))
            pages[p[1]].append((cut + 0.5, y, x + w, m.group(2)))
        else:
            pages[p[1]].append((x, y, x + w, t))
    return [pages[k] for k in sorted(pages, key=int)]


def lines(ws):
    """Words in reading order: grouped into lines (tops within 3pt, as superscripts sit higher), then by x."""
    out, cur = [], []
    for w in sorted(ws, key=lambda w: w[1]):
        if cur and w[1] - cur[0][1] > 3:
            out += sorted(cur)
            cur = []
        cur.append(w)
    return out + sorted(cur)


def join(ws):
    """Join words with spaces, except pieces of one word set in two fonts ("C" + superscript "2")."""
    s, prev = "", None
    for w in ws:
        tight = prev is not None and abs(w[1] - prev[1]) <= 3 and 0 <= w[0] - prev[2] < 0.8
        s += ("" if tight or prev is None else " ") + w[3]
        prev = w
    return s


def mode(xs):
    return collections.Counter(round(x) for x in xs).most_common(1)[0][0] if xs else None


def bottom_aligned(pages):
    """Older reports align wrapped cells to the bottom line of a row (the Notice Date line), newer ones to the top:
    text sitting above the first notice date on a page means bottom-aligned."""
    for ws in pages:
        hdr = [w[1] for w in ws if w[3] == "Notice"]
        dates = [w[1] for w in ws if DATE.match(w[3]) and hdr and w[1] > hdr[0] + 6]
        if hdr and dates and any(hdr[0] + 6 < w[1] < min(dates) - 2 for w in ws):
            return True
    return False


def assign(anchors, y, bottom):
    if bottom:
        return next((i for i, a in enumerate(anchors) if a[1] >= y - 2), len(anchors) - 1)
    return max([i for i, a in enumerate(anchors) if a[1] <= y + 2] or [0])


def parse_page(ws, url, bottom=False):
    hdr = {}
    for i, (x0, y, x1, t) in enumerate(ws):
        if t in ("Notice", "Impacted", "Company") and t not in hdr:
            hdr[t] = (x0, y, x1)
    if "Notice" not in hdr or "Impacted" not in hdr:
        return []
    top = hdr["Notice"][1] + 6
    nx = hdr["Notice"][0] + 25
    lay = [w for w in ws if w[3].startswith("Layoff/Closure") and abs(w[1] - hdr["Notice"][1]) < 4 and w[0] > nx]
    lx = (lay[0][0] + 30) if lay else nx + 90
    ix = (hdr["Impacted"][0] + hdr["Impacted"][2]) / 2
    foot = min([w[1] for w in ws if "dew.sc.gov" in w[3] or w[3] == "Dislocated"]
               + [w[1] for i, w in enumerate(ws[:-1]) if w[3] == "Total" and ws[i + 1][3].startswith("WARN")] + [1e9]) - 4
    body = [w for w in ws if top < w[1] < foot]
    anchors = [w for w in body if DATE.match(w[3]) and abs((w[0] + w[2]) / 2 - nx) < abs((w[0] + w[2]) / 2 - lx)]
    if not anchors:
        return []
    anchors.sort(key=lambda w: w[1])
    recs = collections.defaultdict(list)
    for w in body:
        recs[assign(anchors, w[1], bottom)].append(w)
    # column edges from the page: counties and addresses are left-aligned columns
    county_x = mode([w[0] for w in body if w[3] in COUNTIES and w[2] < anchors[0][0]
                     and w[0] > min(v[0] for v in body) + 20])
    addr_x = []
    for a, rw in recs.items():
        typ = [w for w in rw if w[3] in ("Layoff", "Closure") and w[0] > ix]
        if typ:
            t1 = max(w[2] for w in typ)
            nxt = [w[0] for w in rw if w[0] > t1 and abs(w[1] - typ[0][1]) < 3]
            if nxt:
                addr_x.append(min(nxt))
    addr_left = mode(addr_x)
    out = []
    for a, rw in recs.items():
        anc = anchors[a]
        rw[:] = lines(rw)
        left = [w for w in rw if w[2] <= anc[0] + 1]
        if county_x is not None:
            company = [w for w in left if w[0] < county_x - 3
                       or w[3].strip(",.") not in COUNTIES | {"-", "Counties", "and", "&"}]
            county = [w for w in left if w not in company]
        else:
            company, county = left, []
        right = [w for w in rw if w[0] >= anc[2] - 1 and w is not anc]
        address = [w for w in right if addr_left is not None and w[0] >= addr_left - 3]
        mid = [w for w in right if addr_left is None or w[0] < addr_left - 3]
        nums = [w for w in mid if NUM.match(w[3]) and abs((w[0] + w[2]) / 2 - ix) < 40]
        n = min(nums, key=lambda w: abs((w[0] + w[2]) / 2 - ix))[3] if nums else None
        dates = [w[3] for w in mid if DATE.match(w[3])]
        typ = " ".join(w[3] for w in mid if w[3] in ("Permanent", "Temporary", "Layoff", "Closure"))
        kind = "closure" if "Closure" in typ else "layoff" if "Layoff" in typ else ""
        addr = join(address)
        city = ""
        m = re.search(r",\s*([^,]+?),?\s+(SC|South\s+Carolina)\.?\s+\d{5}", addr)
        if m:
            city = m.group(1).strip()
        elif re.search(r"\b[A-Z]{2}\s+\d{5}|\b(?:California|Texas|Nevada|Georgia|Florida|New York|North Carolina|Virginia|"
                       r"Illinois|Ohio|Tennessee|New Jersey|Pennsylvania|Massachusetts|Colorado|Arizona|Washington|"
                       r"Michigan|Minnesota|Missouri|Kentucky|Wisconsin|Delaware|Utah|Oregon|Connecticut|Maryland|"
                       r"Indiana|Alabama|Louisiana)\b", addr):
            addr = ""
        county_s = join(county)
        if county_s.startswith("Statewide"):
            county_s = ""
        out.append(row(join(company), anc[3], city=city, county=county_s, address=addr, jobs_=n,
                       layoff_date=dates[0] if dates else "", kind=kind, url=url))
    return out


def fetch():
    out, seen = [], set()
    for url in reports(get(PAGE).decode("utf-8", "ignore")):
        pages = words(get(url))
        bottom = bottom_aligned(pages)
        for ws in pages:
            for r in parse_page(ws, url, bottom):
                if not r:
                    continue
                key = (r["site"].lower(), r["notice_date"], r["county"], r["jobs"])
                if key not in seen:
                    seen.add(key)
                    out.append(r)
    return out
