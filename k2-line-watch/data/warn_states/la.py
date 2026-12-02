"""Louisiana: the Louisiana Workforce Commission links one PDF of WARN notices per year on its Workforce Development
downloads page (WarnNotices<year>.pdf; Company, Address, Notice Date, Layoff Date, Employees Affected, Industry).
Only the current and previous year are linked; older years' files are no longer served (404), so 2023-2024 notices
are not available from the agency. The table is rebuilt from pdftotext's word boxes: every table cell is its own text
flow, each notice is anchored on its Notice Date cell, and the other cells join the notice whose row they sit in.
In some years company and address share one cell; the address then starts at the first line with a street number.
Needs `pdftotext`."""
import os
import re
import subprocess
import tempfile

from .common import get, row

SOURCE = "Louisiana Workforce Commission WARN notices"
PAGE = "https://www.laworks.net/Downloads/Downloads_WFD.asp"
BASE = "https://www.laworks.net/"
DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")
COLS = ["Company", "Address", "Notice", "Layoff", "Employees", "Industry"]


def flows(pdf):
    """[(page, [lines]), ...] where each flow is a list of lines and each line a list of (x0, y, x1, word)."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf)
    try:
        tsv = subprocess.run(["pdftotext", "-tsv", f.name, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    finally:
        os.unlink(f.name)
    out = []
    for line in tsv.splitlines()[1:]:
        p = line.split("\t")
        if len(p) < 12:
            continue
        if p[0] == "3":
            out.append((int(p[1]), []))
        elif p[0] == "4" and out:
            out[-1][1].append([])
        elif p[0] == "5" and out and out[-1][1] and p[11].strip():
            x, y, w = float(p[6]), float(p[7]), float(p[8])
            out[-1][1][-1].append((x, y, x + w, p[11].strip()))
    return [(pg, [l for l in ls if l]) for pg, ls in out if any(ls)]


def text_of(lines):
    return [" ".join(w[3] for w in l) for l in lines]


def parse(pdf, url):
    fl = flows(pdf)
    out = []
    last_hdr = {}
    for page in sorted({pg for pg, _ in fl}):
        cells = [ls for pg, ls in fl if pg == page
                 and not re.search(r"Page \d+ of \d+|last updated|Rescinded on", " ".join(text_of(ls)))]
        words = [w for ls in cells for l in ls for w in l]
        nh = [w for w in words if w[3] == "Notice"]
        hdr = {}
        if nh:
            for w in words:
                if w[3] in COLS and w[3] not in hdr and abs(w[1] - nh[0][1]) < 15:
                    hdr[w[3]] = ((w[0] + w[2]) / 2, w[1])
        hdr = hdr or last_hdr
        last_hdr = hdr
        if "Employees" not in hdr:
            continue
        hdr.setdefault("Company", (0, 0))
        top = max(y for _, y in hdr.values()) + 5 if nh else 0

        def column(ls):
            x0 = min(w[0] for l in ls for w in l)
            x1 = max(w[2] for l in ls for w in l)
            return min(hdr, key=lambda c: abs(hdr[c][0] - (x0 + x1) / 2))

        body = [ls for ls in cells if ls[0][0][1] > top]
        anchors = [ls for ls in body if column(ls) == "Employees" and re.match(r"^\d[\d,]*$", ls[0][0][3])]
        if not anchors:
            continue
        ay = [ls[0][0][1] for ls in anchors]
        recs = [{c: [] for c in COLS} for _ in anchors]
        for ls in body:
            col = column(ls)
            ys = [l[0][1] for l in ls]
            inside = [i for i, y in enumerate(ay) if min(ys) - 2 <= y <= max(ys) + 2]
            if len(inside) > 1:            # one flow ran across several rows: split it line by line
                for l in ls:
                    i = min(range(len(ay)), key=lambda i: abs(ay[i] - l[0][1]))
                    recs[i][col].append([l])
                continue
            mid = (min(ys) + max(ys)) / 2
            i = min(range(len(ay)), key=lambda i: abs(ay[i] - mid))
            recs[i][col].append(ls)
        for r in recs:
            for c in COLS:
                r[c] = [l for ls in sorted(r[c], key=lambda ls: ls[0][0][1]) for l in ls]
        for r in recs:
            comp = text_of(r["Company"])
            addr = text_of(r["Address"])
            if comp and comp[0].startswith("(*)"):     # marked rescinded in the file's footnote
                continue
            if not addr:                    # company and address in one cell
                k = next((i for i, s in enumerate(comp) if i and re.match(r"^\(?\d|P\.?\s*O\.?\s+Box", s, re.I)), len(comp))
                comp, addr = comp[:k], comp[k:]
            addr = [s.strip("(), ") for s in addr if s.strip("(), ")]
            city = ""
            k = max([i for i, s in enumerate(addr) if re.search(r",\s*(?:LA|Louisiana)\.?,?(?:\s+\d{5}.*)?$|\s(?:LA|Louisiana)\.?,?\s+\d{5}", s)] or [-1])
            if k >= 0:                      # "City, LA 70xxx" closes the site address; later lines are another site
                city = re.sub(r",?\s+(?:LA|Louisiana)\.?,?(?:\s+\d{5}.*)?$", "", addr[k]).strip(", ")
                addr = addr[:k]
            elif addr and re.search(r",?\s+[A-Z]{2}\s+\d{5}", addr[-1]):
                addr = []                   # out-of-state employer address, not the Louisiana site
            elif len(addr) >= 2 and not re.search(r"\d", addr[-1]):
                city, addr = addr[-1], addr[:-1]
            notice = " ".join(text_of(r["Notice"]))
            layoff = " ".join(text_of(r["Layoff"]))
            n = " ".join(text_of(r["Employees"]))
            out.append(row(" ".join(comp), notice, city=city, address=", ".join(addr),
                           jobs_=n, layoff_date=layoff.split()[0] if layoff.split() else "",
                           industry=" ".join(text_of(r["Industry"])), url=url))
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    out = []
    for path in sorted(set(re.findall(r"""href=['"]([^'"]*WarnNotices(\d{4})\.pdf)['"]""", page))):
        if int(path[1]) < 2023:
            continue
        url = path[0] if path[0].startswith("http") else BASE + path[0].lstrip("/")
        out += [r for r in parse(get(url), url) if r]
    return dedupe(out)


def dedupe(rows):
    """The files repeat some notices in a second, per-facility table: drop exact repeats (same dates and count)
    and a notice whose count is the sum of two or more per-facility rows with the same dates."""
    by = {}
    for r in rows:
        by.setdefault((r["notice_date"], r["layoff_date"]), []).append(r)
    out = []
    for group in by.values():
        seen = set()
        for r in reversed(group):          # later rows (the per-facility table) win
            if r["jobs"] in seen:
                continue
            others = [o["jobs"] or 0 for o in group if o is not r]
            if len(others) >= 2 and r["jobs"] and sum(others) == r["jobs"]:
                continue
            seen.add(r["jobs"])
            out.append(r)
    return out
