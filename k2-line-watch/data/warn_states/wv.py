"""West Virginia: WorkForce West Virginia's WARN Listing page links (a) a summary PDF, "West Virginia WARN Notices
1/1/22 to 1/3/25", with one labelled block per notice (Company, Address, Region, County, Date of Notice, Projected
Date, Closure/Mass Layoff, Number Affected), and (b) the employers' own notice letters as PDFs, one link per notice,
titled "<Company> WARN <m-d-yy>".

Notices through 2025-01-03 come from the summary PDF (full detail, one row per site when it splits the count by
town). Later notices exist only as the letters, most of them scanned images, so for those the reader takes the
company and date from the link title (or the letter's first date when the title has none) and leaves jobs empty
unless a text letter states "approximately N employees" or "(N) employees"; city, county and kind are left empty."""
import html as htmlmod
import io
import re
import shutil
import subprocess
import tempfile
import urllib.parse

from .common import date, get, jobs, row

SOURCE = "WorkForce West Virginia WARN listing"
PAGE = "https://workforcewv.org/job-seeker/layoffs-downsizing/warn-listing/"
LABELS = ["Company", "Address", "Contact Information", "Region", "County", "Date of Notice", "Projected Date",
          "Closure/Mass Layoff", "Number Affected"]
MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december")


def _pdf_text(b, layout=True):
    if shutil.which("pdftotext"):
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(b)
            f.flush()
            args = ["pdftotext"] + (["-layout"] if layout else []) + [f.name, "-"]
            return subprocess.run(args, capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
    import pypdf
    return "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(b)).pages)


def _city(line):
    m = re.search(r"^(.*?),\s*([A-Z]{2})\b", line.strip())
    return m.group(1).strip() if m else ""


def parse_summary(t, url):
    lab_re = re.compile(r"^\s*(" + "|".join(re.escape(l) for l in LABELS) + r")(?:\s{2,}(.*))?$")
    skip = re.compile(r"(?i)^\s*(WEST VIRGINIA WARN NOTICES|\d+/\d+/\d+ to \d+/\d+/\d+|Organized by notice date|"
                      r"Note: Entries|notice\.$|Page \d+ of \d+|(" + MONTHS + r")\s+\d{4}$|Postponement)")
    recs, cur, last, upd = [], None, None, False
    for line in t.splitlines():
        if not line.strip() or skip.search(line):
            continue
        if re.match(r"(?i)^\s*update\s*$", line):
            upd = True      # the next block re-states an earlier notice
            continue
        m = lab_re.match(line)
        if m:
            if m.group(1) == "Company":
                cur = {"_update": upd}
                upd = False
                recs.append(cur)
            if cur is not None:
                last = m.group(1)
                cur.setdefault(last, []).append((m.group(2) or "").strip())
        elif cur is not None and last:
            cur[last].append(line.strip())
    out = []
    originals = {" ".join(r.get("Company", [])).strip().lower() for r in recs if not r["_update"]}
    for r in recs:
        if r.pop("_update") and " ".join(r.get("Company", [])).strip().lower() in originals:
            continue
        f = {k: [v for v in vs if v] for k, vs in r.items()}
        company = " ".join(f.get("Company", []))
        addr = f.get("Address", [])
        county = " ".join(f.get("County", []))
        county = "" if re.search(r",| and ", county) else county
        kind_t = " ".join(f.get("Closure/Mass Layoff", [])).lower()
        kind = "closure" if re.search(r"clos", kind_t) else "layoff" if re.search(r"layoff|termination", kind_t) else ""
        nd, lay = " ".join(f.get("Date of Notice", [])), " ".join(f.get("Projected Date", []))
        na = f.get("Number Affected", [])
        sites = [re.match(r"^(.+?,\s*WV)\s+(\d[\d,]*)$", s) for s in na[1:]]
        if na and na[0].lower().startswith("total") and sites and all(sites):
            for s in sites:   # per-town split of a multi-site notice
                out.append(row(company, nd, city=_city(s.group(1)), jobs_=s.group(2), layoff_date=lay, kind=kind,
                               url=url))
            continue
        out.append(row(company, nd, city=_city(addr[-1]) if addr else "", county=county,
                       address=", ".join(addr), jobs_=jobs(" ".join(na)) if na else None, layoff_date=lay,
                       kind=kind, url=url))
    return [r for r in out if r]


def _title_site(title):
    s = re.sub(r"[_–—]", " ", title)
    s = re.sub(r"(?i)\b(warn|notice|state|supplemental|received|update|r\d|revisedsigned|" + MONTHS + r")\b", " ", s)
    s = re.sub(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b\d{1,2}[-/]\d{4}\b|\b\d{4,6}\b|\b\d{1,2}\s+\d{1,2}\s+\d{4}\b",
               " ", s)
    return " ".join(s.replace(" - ", " ").split()).strip(" -")


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    links = []
    for href, label in re.findall(r"(?is)<a[^>]*href=\"([^\"]+\.pdf)\"[^>]*>(.*?)</a>", page):
        label = htmlmod.unescape(re.sub(r"<[^>]+>", " ", label))
        links.append((urllib.parse.urljoin(PAGE, htmlmod.unescape(href)), " ".join(label.split())))
    summary = [u for u, _ in links if re.search(r"WV-WARN-Notices-.*\.pdf$", u)]
    out, cutoff = [], "2023-01-01"
    if summary:
        url = sorted(summary)[-1]
        m = re.search(r"to-(\d+)-(\d+)-(\d+)", url)
        cutoff = date("%s/%s/%s" % m.groups()) if m else cutoff
        out += parse_summary(_pdf_text(get(url)), url)
    have = {(re.sub(r"[^a-z]", "", r["site"].lower())[:8], r["notice_date"]) for r in out}
    seen = set()
    for url, title in links:
        if url in summary or url in seen or re.search(r"(?i)supplemental|update|occupations", title):
            continue
        seen.add(url)
        t2 = title.replace("_", "-")
        nd = date(re.sub(r"(\d{1,2})-(\d{1,2})-(\d{2,4})", r"\1/\2/\3", t2))
        if nd and nd <= cutoff:
            continue    # already in the summary PDF
        if not nd and not re.search(r"/uploads/20(2[5-9])/", url):
            continue
        txt = ""
        m_month = re.search(r"\b(\d{1,2})-(20\d\d)\b", t2)
        if not nd or nd > cutoff:
            txt = _pdf_text(get(url), layout=False)
            if not nd:
                md = re.search(r"(?i)\b(?:" + MONTHS + r")\s+\d{1,2},?\s+20\d\d", txt)   # letter date
                nd = date(md.group(0)) if md else (date("%s/1/%s" % m_month.groups()) if m_month else "")
        if not nd or nd <= cutoff:
            continue
        site = _title_site(title)
        if (re.sub(r"[^a-z]", "", site.lower())[:8], nd) in have:
            continue
        have.add((re.sub(r"[^a-z]", "", site.lower())[:8], nd))
        n = re.search(r"(?i)approximately\s+(\d[\d,]*)\s+(?:[\w-]+\s+){0,4}employees|\((\d[\d,]*)\)\s+employees", txt)
        out.append(row(site, nd, jobs_=(n.group(1) or n.group(2)) if n else None, url=url))
    return out
