"""Hawaii: DLIR lists each WARN notice as a link to the employer's letter, titled "<date> - <company>" on the yearly
archive pages (labor.hawaii.gov/wdc/<year>-warn-notices/, through July 2026) and "<company> <subject> - <date>" on the
current WDD WARN page (August 2026 onward). Worker counts and locations are only inside the letters (scanned/free-form
PDFs), so this reader gives company, date and link only: jobs, city and county are blank. kind is set only when the
listing title says closure/closing or layoff/workforce reduction/furlough. Notices marked cancelled or rescinded (and the
cancellation entries) are skipped."""
import html as htmlmod
import re

from .common import get, row, text

SOURCE = "Hawaii Department of Labor and Industrial Relations WARN notices"
PAGE = "https://labor.hawaii.gov/wdd/warn-notices/"
ARCHIVE = "https://labor.hawaii.gov/wdc/warn-archive/"
MD = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
DASH = r"\s*[–—-]\s*"


def kind_of(t):
    if re.search(r"(?i)clos(ure|ing)", t):
        return "closure"
    if re.search(r"(?i)layoff|lay-off|reduction|furlough|terminations", t):
        return "layoff"
    return ""


def entries(page_html, url):
    out = []
    for block in re.findall(r"(?is)<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", page_html):
        link = re.search(r'href="([^"]+)"', block)
        t = htmlmod.unescape(text(block)).replace("\n", " ").strip()
        if not link or re.search(r"(?i)cancel|rescind", t):
            continue
        m = re.match(r"^(%s)%s(.+)$" % (MD, DASH), t) or re.match(r"^(.+?)%s(%s)$" % (DASH, MD), t)
        if not m:
            continue
        d, name = (m.group(1), m.group(2)) if re.match(MD, m.group(1)) else (m.group(2), m.group(1))
        out.append(row(name.strip(), d, kind=kind_of(name), url=htmlmod.unescape(link.group(1))))
    return out


def fetch():
    out = entries(get(PAGE).decode("utf-8", "ignore"), PAGE)
    arch = get(ARCHIVE).decode("utf-8", "ignore")
    for href in dict.fromkeys(re.findall(r'href="(https://labor\.hawaii\.gov/wdc/(\d{4})-warn-notices/)"', arch)):
        if int(href[1]) >= 2023:
            out += entries(get(href[0]).decode("utf-8", "ignore"), href[0])
    seen, uniq = set(), []
    for r in out:
        if r and (r["site"].lower(), r["notice_date"]) not in seen:
            seen.add((r["site"].lower(), r["notice_date"]))
            uniq.append(r)
    return uniq
