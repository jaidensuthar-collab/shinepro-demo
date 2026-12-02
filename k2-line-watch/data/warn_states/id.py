"""Idaho: IDOL publishes one PDF ("Idaho WARN Notices", linked from its layoff-assistance page) with every notice since
2009: Date of Letter, Updates, Company, Address, City, State, Zip, No. of Employees Affected, Effective Date. Cells wrap
onto several lines, so the PDF is read word by word (pdftotext -bbox): column edges come from each page's header and
the left edges of the Company and Address columns, and every word goes to the notice row whose letter date is nearest
vertically. notice_date is the "received" date from the Updates column when IDOL gives one, else the letter date.
When a multi-state notice says "(N in ID)", jobs is the Idaho count. Notices whose address is the employer's
out-of-state office keep the row but leave city and address blank."""
import collections
import html as htmlmod
import os
import re
import subprocess
import tempfile

from .common import get, row, date

SOURCE = "Idaho Department of Labor WARN notices"
PAGE = "https://www.labor.idaho.gov/businesss/layoff-assistance/"
DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")


def words_by_page(pdf):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "id.pdf")
        open(p, "wb").write(pdf)
        xml = subprocess.run(["pdftotext", "-bbox", p, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    for page in re.findall(r"(?s)<page.*?</page>", xml):
        yield [(float(a), float(b), float(c), float(e), htmlmod.unescape(w)) for a, b, c, e, w in
               re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', page)]


def parse_page(words):
    hdr = {}
    top = [w for w in words if w[4] == "Company" and w[1] < 150]
    if not top:
        return []
    yc = top[0][1]
    for x0, y0, x1, y1, w in words:
        if abs(y0 - yc) < 12 and w in ("Updates", "Company", "Address", "City", "State", "Zip", "Employees") and w not in hdr:
            hdr[w] = (x0, x1)
    if len(hdr) < 7:
        return []
    cx = {k: (a + b) / 2 for k, (a, b) in hdr.items()}
    body = [w for w in words if w[1] > yc + 10 and not w[4].startswith("Updated")]
    anchors = [w for w in body if w[0] < hdr["Updates"][0] - 15 and DATE.match(w[4])]
    if not anchors:
        return []
    # left edges of the left-aligned Company and Address columns: the most common word start between the headers
    def edge(lo, hi):
        c = collections.Counter(round(w[0]) for w in body if lo < w[0] < hi)
        return c.most_common(1)[0][0] - 2 if c else (lo + hi) / 2
    b_date = max(a[2] for a in anchors) + 3
    b_comp = edge(cx["Updates"] + 15, cx["Company"])
    b_addr = edge(cx["Company"], cx["Address"])
    b_state = hdr["State"][0] - 2
    b_zip = (hdr["State"][1] + hdr["Zip"][0]) / 2
    b_emp = hdr["Zip"][1] + 8
    b_eff = hdr["Employees"][1] + 10
    cols = [("updates", b_date), ("company", b_comp), ("address", b_addr), ("state", b_state), ("zip", b_zip),
            ("emp", b_emp), ("eff", b_eff)]

    def col(x):
        name = "date"
        for n, b in cols:
            if x >= b:
                name = n
        return name

    recs = [{"y": (a[1] + a[3]) / 2, "date": a[4], "w": collections.defaultdict(list)} for a in anchors]
    for w in body:
        if w in anchors:
            continue
        yc = (w[1] + w[3]) / 2
        r = min(recs, key=lambda r: abs(r["y"] - yc))
        if abs(r["y"] - yc) <= 14:
            r["w"][col(w[0])].append(w)
    out = []
    for r in recs:
        cells = {k: " ".join(w[4] for w in sorted(v, key=lambda w: (round(w[1]), w[0]))) for k, v in r["w"].items()}
        # address and city share the span before State: split at the widest gap on the notice's own line
        ac = sorted((w for w in r["w"].get("address", []) if abs((w[1] + w[3]) / 2 - r["y"]) < 3), key=lambda w: w[0])
        addr, city = cells.get("address", ""), ""
        if len(ac) > 1:
            gaps = [(ac[i + 1][0] - ac[i][2], i) for i in range(len(ac) - 1)]
            g, i = max(gaps)
            if g > 8:
                addr = " ".join(w[4] for w in ac[:i + 1])
                city = " ".join(w[4] for w in ac[i + 1:])
        out.append(dict(cells, date=r["date"], address=addr, city=city))
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    m = re.search(r'href="([^"]*labor\.idaho\.gov/wp-content/[^"]*WARN[^"]*\.pdf)"', page, re.I)
    if not m:
        raise RuntimeError("no WARN PDF link on the IDOL page")
    url = m.group(1)
    out = []
    for words in words_by_page(get(url)):
        for c in parse_page(words):
            upd = c.get("updates", "")
            rec = re.search(r"(?i)received\s+(\d{1,2}/\d{1,2}/\d{2,4})", upd)
            nd = rec.group(1) if rec else c["date"]
            emp = c.get("emp", "")
            idn = re.search(r"\((\d[\d,]*)\s+in\s+ID\)", emp)
            n = idn.group(1) if idn else (emp if re.match(r"^\s*\d", emp) else None)
            st = c.get("state", "").strip()
            city, addr = c.get("city", ""), c.get("address", "")
            if st and st != "ID":
                city = addr = ""
            if re.search(r"(?i)no address|^n/?a$", addr):
                addr = ""
            if re.fullmatch(r"(?i)n/?a", city):
                city = ""
            eff = next((d for d in re.findall(r"\d{1,2}/\d{1,2}/\d{2,4}", c.get("eff", "")) if date(d)), "")
            out.append(row(c.get("company", ""), nd, city=city, address=addr, jobs_=n, layoff_date=eff, url=url))
    return out
