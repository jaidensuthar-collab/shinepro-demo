"""Connecticut: CT DOL keeps WARN notices in its public document library (dolpublicdocumentlibrary.ct.gov, folder
rapid_response/warn_documents/<year>). The library's own JSON listing (the one its page loads) gives, per notice PDF:
affected company, document date, date received, number of impacted workers, layoff location(s) as free text,
layoff dates, closing dates. The reader asks for one year folder at a time from 2023.

Data caveats: locations are free text (a street address, a town, several sites, or "Remote"), so city is filled
only when it can be read off; no county. A few notices give the company's national headcount (David's Bridal
lists 9,248) or "Not provided". kind is "closure" when the notice gives a closing date, "layoff" when it gives only
layoff dates. Supplemental/amended notices are dropped when the original is listed."""
import datetime as dt
import json
import re
import urllib.parse

from .common import date, get, jobs, row

SOURCE = "Connecticut Department of Labor WARN notices (DOL public document library)"
PAGE = "https://dolpublicdocumentlibrary.ct.gov/CsblrCategory?prefix=%2Frapid_response%2Fwarn_documents"
API = ("https://dolpublicdocumentlibrary.ct.gov/CsblrCategory/GetSpecializedData?pageSize=5000&pageIndex=1"
       "&prefix=%s&sortedCol=warn_document_date&module=WARN")


def _ok(d):
    return d if d and "2000" <= d[:4] <= "2099" else ""


STREET = (r"(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ct|Court|Cir|Circle|Blvd|Boulevard|Way|Lane|Ln|Pl|Place|"
          r"Highway|Hwy|Terrace|Pkwy|Parkway|Turnpike|Tpke|Park|Plaza|Sq|Square)\.?")


def _town(s):
    s = re.sub(r"(?i)^in\s+", "", s.strip(" ,."))
    s = s.title() if s.islower() else s
    return s if re.fullmatch(r"[A-Za-z][A-Za-z.' ]*", s) and len(s.split()) <= 3 else ""


def _city(loc):
    loc = " ".join((loc or "").replace("in the city of", ",").split())
    if not loc or "/" in loc or ";" in loc or re.search(r"(?i)remote|various|multiple|statewide|not provided|"
                                                         r"not indicated|^\d+/", loc):
        return ""
    m = re.search(r"^(.*)[,\s]+(?:CT|Conn\.?|Connecticut)\b", loc)
    head = m.group(1) if m else loc
    if "," in head:
        segs = [x for x in head.split(",") if x.strip()]
        if not m and all(_town(x) for x in segs):
            return ""       # a list of towns
        if len(segs) > 1 or not m:
            t = _town(segs[-1]) if segs else ""
            if t and (len(segs) > 1 or m):
                return t
    m2 = re.search(r"^.*\d.*?\b" + STREET + r"\s+(.+)$", head)
    if m2 and _town(m2.group(1)):
        return _town(m2.group(1))
    return _town(head) if not re.search(r"\d", head) else ""


def fetch():
    out = []
    for y in range(2023, dt.date.today().year + 1):
        prefix = urllib.parse.quote("/rapid_response/warn_documents/%d" % y, safe="")
        data = json.loads(get(API % prefix).decode("utf-8", "ignore"))
        for b in data.get("blobItems", []):
            p = {k: (v or "").strip() if isinstance(v, str) else v for k, v in (b.get("blobProperties") or {}).items()}
            name = b.get("name", "")
            fm = re.search(r"(\d{1,2}-\d{1,2}-\d{2,4})\.pdf$", name)
            nd = (_ok(date(p.get("warn_document_received_date"))) or _ok(date(p.get("warn_document_date")))
                  or (date(fm.group(1).replace("-", "/")) if fm else ""))
            company = p.get("affected_company") or p.get("title") or re.sub(r"\.pdf$", "", name.rsplit("/", 1)[-1])
            loc = p.get("layoff_locations__", "")
            loc = "" if re.fullmatch(r"[\d/ ,-]*", loc) else loc
            n = p.get("number_of_impacted_workers")
            closing, layoff = p.get("closing_dates_", ""), p.get("layoff_dates", "")
            kind = "closure" if date(closing) else "layoff" if date(layoff) else ""
            r = row(company, nd, city=_city(loc), address=loc if re.search(r"\d", loc) else "",
                    jobs_=jobs(n) if n and re.search(r"\d", str(n)) else None, layoff_date=layoff or closing,
                    kind=kind, url=PAGE)
            if r:
                r["_supp"] = bool(re.search(r"(?i)suple|supple|amend|update|revis", name + " " + p.get("title", "")))
                out.append(r)
    originals = {r["site"].lower() for r in out if not r["_supp"]}
    uniq = {}
    for r in out:
        if r.pop("_supp") and r["site"].lower() in originals:
            continue
        uniq.setdefault((r["site"].lower(), r["notice_date"], r["address"].lower()), r)
    return list(uniq.values())
