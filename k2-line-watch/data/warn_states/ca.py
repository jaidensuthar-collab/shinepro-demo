"""California: EDD posts the current program year (July 1 onward) as an Excel file (warn_report1.xlsx, sheet
"Detailed WARN Report") and each finished program year as a PDF report on the same page. This reader takes the xlsx
plus the PDF reports that overlap 2023 onward. notice_date is the date EDD received/processed the notice (the
employer's own notice date can be weeks earlier). The PDFs are read word-by-word (pdftotext -bbox) so the wider gap
EDD leaves between street and city survives, which is how the city is split out of the address."""
import html
import io
import os
import re
import subprocess
import tempfile

import openpyxl

from .common import get, row

SOURCE = "California EDD WARN reports"
PAGE = "https://edd.ca.gov/en/Jobs_and_Training/Layoff_Services_WARN"
BASE = "https://edd.ca.gov"
XLSX = BASE + "/siteassets/files/jobs_and_training/warn/warn_report1.xlsx"

D = r"\d{1,2}/\d{1,2}/\d{4}"
COUNTIES = ("Alameda|Alpine|Amador|Butte|Calaveras|Colusa|Contra Costa|Del Norte|El Dorado|Fresno|Glenn|Humboldt|Imperial|"
            "Inyo|Kern|Kings|Lake|Lassen|Los Angeles|Madera|Marin|Mariposa|Mendocino|Merced|Modoc|Mono|Monterey|Napa|"
            "Nevada|Orange|Placer|Plumas|Riverside|Sacramento|San Benito|San Bernardino|San Diego|San Francisco|"
            "San Joaquin|San Luis Obispo|San Mateo|Santa Barbara|Santa Clara|Santa Cruz|Shasta|Sierra|Siskiyou|Solano|"
            "Sonoma|Stanislaus|Sutter|Tehama|Trinity|Tulare|Tuolumne|Ventura|Yolo|Yuba")
MAIN = re.compile(r"^(?P<nd>%s)\s+(?P<rd>%s)\s+(?:(?P<ed>%s)\s+)?(?P<co>\S.*?)\s+(?P<county>(?:%s) County)\s+"
                  r"(?P<n>\d[\d,]*)\s+(?P<lc>Layoff|Closure)\b\s*(?P<type>Permanent|Temporary|Not known at(?: this time)?|"
                  r"Not Identified|Unknown)?\s*(?P<addr>.*)$" % (D, D, D, COUNTIES))


def kind_of(lc):
    lc = (lc or "").lower()
    return "closure" if lc.startswith("closure") else "layoff" if lc.startswith("layoff") else ""


def split_addr(a):
    """'17030 Green Drive  City of Industry CA 91745' -> (address, city). EDD separates street and city by 2 spaces."""
    a = html.unescape(a or "").strip()
    parts = re.split(r"\s{2,}", a)
    city = ""
    if len(parts) > 1:
        city = re.sub(r"\s*,?\s*\bCA\b\.?\s*(\d{5}(-\d{4})?)?\s*$", "", parts[-1]).strip(" ,")
    return " ".join(a.split()), city


def pdf_lines(pdf):
    """Yield lines as (text, [(char_index, x)]) rebuilt from word boxes; gaps wider than 0.3 x font height become two
    spaces and column-sized gaps four."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.pdf")
        open(p, "wb").write(pdf)
        xml = subprocess.run(["pdftotext", "-bbox", p, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")
    for page in re.findall(r"(?s)<page.*?</page>", xml):
        words = [(float(y0), float(x0), float(x1), float(y1) - float(y0), html.unescape(w)) for x0, y0, x1, y1, w in
                 re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', page)]
        words.sort()
        lines, cur = [], []
        for w in words:
            if cur and abs(w[0] - cur[0][0]) > 1.5:
                lines.append(cur)
                cur = []
            cur.append(w)
        if cur:
            lines.append(cur)
        for ln in lines:
            ln.sort(key=lambda w: w[1])
            s, idx, prev = "", [], None
            for y, x0, x1, h, w in ln:
                if prev is not None:
                    gap = x0 - prev
                    s += " " if gap < 0.3 * h else "  " if gap < 1.2 * h else "    "
                idx.append((len(s), x0))
                s += w
                prev = x1
            yield s, idx


def x_at(idx, i):
    return max((x for j, x in idx if j <= i), default=0)


def parse_pdf(pdf, url):
    recs, cont = [], False
    for s, idx in pdf_lines(pdf):
        m = MAIN.match(s)
        if not m and re.search(r"\bSummary\b|by Month|^Total\b|^[A-Z][a-z]+ \d{4}\s+\d", s):
            cont = False   # the per-month summary table at the end of each report
            continue
        if m:
            cont = True
            recs.append({"m": m.groupdict(), "co": m.group("co"), "addr": m.group("addr"),
                         "x_county": x_at(idx, m.start("county")),
                         "x_addr": x_at(idx, m.start("addr")) if m.group("addr") else 1e9})
            continue
        if not recs or not cont or re.match(r"^\s*%s" % D, s) or not idx:
            continue
        x = idx[0][1]
        r = recs[-1]
        if x < r["x_county"] - 5:
            r["co"] += " " + s.strip()
        elif x >= r["x_addr"] - 5:
            r["addr"] += " " + s.strip()
    out = []
    for r in recs:
        g = r["m"]
        addr, city = split_addr(r["addr"])
        out.append(row(html.unescape(r["co"]), g["rd"], city=city, county=g["county"], address=addr, jobs_=g["n"],
                       layoff_date=g["ed"] or "", kind=kind_of(g["lc"]), url=url))
    return out


def years(page):
    """PDF reports that cover any part of 2023 onward: warn-report-for-7-1-<y>-to-...pdf."""
    out = []
    for href in sorted(set(re.findall(r'href="([^"]*/warn/warn-?report-?for[^"]*\.pdf)"', page, re.I))):
        m = re.search(r"to-?0?6-30-(\d{2,4})\.pdf$", href, re.I)
        if m and int(m.group(1)[-2:]) >= 23:
            out.append(href if href.startswith("http") else BASE + href)
    return out


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    m = re.search(r'href="([^"]*warn_report[^"]*\.xlsx)"', page, re.I)
    xurl = (BASE + m.group(1) if m.group(1).startswith("/") else m.group(1)) if m else XLSX
    wb = openpyxl.load_workbook(io.BytesIO(get(xurl)), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        if ws.title.strip().lower() not in ("detailed warn report", "call center relocations report"):
            continue
        hdr = None
        for r in ws.iter_rows(values_only=True):
            cells = [re.sub(r"\s+", " ", str(c or "")).strip().lower() for c in r]
            if "company" in cells and any(c.startswith("county") for c in cells):
                hdr = cells
                continue
            if not hdr or not r[hdr.index("company")]:
                continue
            v = dict(zip(hdr, r))
            addr, city = split_addr(str(v.get("address") or ""))
            out.append(row(v.get("company"), v.get("processed date") or v.get("notice date"), city=city,
                           county=v.get("county/parish"), address=addr, jobs_=v.get("no. of employees"),
                           layoff_date=v.get("effective date"), kind=kind_of(v.get("layoff/ closure")),
                           industry=v.get("related industry") or "", url=xurl))
    for u in years(page):
        out += parse_pdf(get(u), u)
    # the call-center sheet repeats notices that are in the detailed sheet or the PDFs
    seen, uniq = set(), []
    for r in out:
        if not r:
            continue
        k = (r["site"].lower(), r["notice_date"], r["address"].lower(), r["jobs"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq
