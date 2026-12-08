"""Build the "big users leaving" list: large facilities (plants, mills, refineries, food processing) in every state that
filed a WARN notice of layoffs or closure since 2023, and the substations near them.

Why it matters (John, Nov 30, 2026): when a big electricity user shuts down, the substation and lines that fed it can
have room for a new large load or generation project, even when nothing new is planned there yet. Power plants
shutting down are the other half of this and are built by build_retirements.py. Texas came first (Dec 1, 2026);
Jaiden asked for the rest of the regions on Dec 2, 2026.

What a WARN notice is: under the federal WARN Act, an employer must give 60 days' notice before a plant closing or a
mass layoff, and each state posts the notices it gets. A notice lists the company, usually the city or county and the
number of jobs, but rarely says whether the whole site is closing, so every row here is a lead to check, not a
confirmed closure.

Inputs
  data/sources/twc-warn-YYYY.xlsx         Texas: TWC WARN notice listings (https://www.twc.texas.gov/data-reports/warn-notice)
  data/sources/warn/<st>.json             every other state that publishes its notices (data/fetch_warn.py)
  data/sources/census-places.json         Census 2024 Gazetteer places (city locations)
  data/sources/census-counties.json       Census 2024 Gazetteer counties (used when a notice gives only the county)
  data/sources/hifld-<st>-substations.json HIFLD substations (location and highest voltage), all states
  data/sources/osm-<st>-substations.json  OpenStreetMap substations (names where HIFLD has none), where we have them
  web/data/texas-lines.json               Line Watch lines and stations (planned line work nearby, and each area's market)
Outputs
  web/data/load-loss.json
  web/exports/k2-all-load-loss.csv/.geojson, and k2-<region>-load-loss.csv/.geojson for each Line Watch region
  (k2-texas-load-loss.* is the Texas one, as before)

Refresh: python3 data/fetch_warn.py (all states), download the current year's TWC file into
data/sources/twc-warn-YYYY.xlsx, then python3 data/build_load_loss.py. The weekly refresh does all three.
"""
import csv
import datetime as dt
import difflib
import glob
import json
import math
import os
import re
from collections import defaultdict

import openpyxl

import pagedata

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "sources")
WEB = os.path.join(HERE, "..", "web")
TODAY = dt.date.today()
SINCE = dt.date(2023, 1, 1)        # same window as the power plants list: since 2023
MIN_JOBS = 50                      # smaller sites rarely use enough power to matter at transmission level
SUB_MI = 5.0                       # notices give only the city, so look this far from the city center
COUNTY_SUB_MI = 12.0               # and farther when all we have is the county
MARKET_MI = 30.0                   # a site takes the market of the nearest Line Watch substation within this distance
MIN_KV = 69
TWC_PAGE = "https://www.twc.texas.gov/data-reports/warn-notice"

# Market when no Line Watch substation is near. States split between markets get the one most of their load is in;
# the nearest-substation rule above handles the edges (Chicago is PJM, Kentucky's east is PJM, and so on).
STATE_MARKET = {
    "TX": "ERCOT (Texas)", "OK": "SPP", "KS": "SPP", "NE": "SPP", "SD": "SPP", "ND": "MISO",
    "MN": "MISO", "IA": "MISO", "WI": "MISO", "MI": "MISO", "IN": "MISO", "IL": "MISO", "MO": "MISO", "AR": "MISO",
    "LA": "MISO", "MS": "Southeast",
    "PA": "PJM", "OH": "PJM", "NJ": "PJM", "MD": "PJM", "DC": "PJM", "DE": "PJM", "VA": "PJM", "WV": "PJM",
    "NY": "NYISO", "CT": "ISO-NE", "MA": "ISO-NE", "RI": "ISO-NE", "NH": "ISO-NE", "VT": "ISO-NE", "ME": "ISO-NE",
    "CA": "CAISO",
    "GA": "Southeast", "FL": "Southeast", "AL": "Southeast", "SC": "Southeast", "NC": "Southeast", "TN": "Southeast",
    "KY": "Southeast",
    "AZ": "West", "CO": "West", "UT": "West", "NM": "West", "NV": "West", "ID": "West", "MT": "West", "OR": "West",
    "WA": "West", "WY": "West", "AK": "West", "HI": "West",
}
# Same regions and tests as build_catalog.REGIONS and the page's REGION_TEST, so the region menus line up.
REGIONS = {
    "texas": ("Texas", lambda r: r["state"] == "TX"),
    "ercot-texas": ("Texas, ERCOT", lambda r: r["market"] == "ERCOT (Texas)"),
    "spp-texas": ("Texas, SPP", lambda r: r["market"] == "SPP" and r["state"] == "TX"),
    "el-paso": ("El Paso Electric", lambda r: r["market"] == "WECC"),
    "oklahoma": ("Oklahoma (SPP)", lambda r: r["state"] == "OK"),
    "spp": ("SPP", lambda r: r["market"] == "SPP"),
    "miso-texas": ("Texas, MISO", lambda r: r["market"] == "MISO" and r["state"] == "TX"),
    "miso": ("MISO", lambda r: r["market"] == "MISO"),
    "pjm": ("PJM", lambda r: r["market"] == "PJM"),
    "caiso": ("CAISO (California)", lambda r: r["market"] == "CAISO"),
    "nyiso": ("New York (NYISO)", lambda r: r["market"] == "NYISO"),
    "iso-ne": ("New England (ISO-NE)", lambda r: r["market"] == "ISO-NE"),
    "west": ("West outside California and SPP", lambda r: r["market"] == "West"),
    "southeast": ("Southeast (SERTP and Florida)", lambda r: r["market"] == "Southeast"),
}

# Sites that usually draw a lot of power. Matched against the site name and the industry the state gives.
HEAVY = re.compile(
    r"manufactur|\bmfg\b|\bplant\b|\bmills?\b|refin|steel|metal|chemical|plastic|foundry|semiconductor|wafer|\bfab\b|"
    r"cement|paper|packag|glass|assembly|factory|processing|\bfoods?\b|poultry|beef|pork|meat|bakery|baking|brewing|"
    r"bottling|data cent|smelt|alumin|\btire|forg(e|ing)|elastomer|nylon|LNG|petro|polymer|resin|textile|furniture|"
    r"cold storage|\bice\b|\bmining\b|\bmine\b|lumber|sawmill|\bpulp\b|automotive|stamping|casting", re.I)
NAICS_MFG = re.compile(r"^\s*(3[1-3]\d*|21\d*)\b")   # NAICS manufacturing (31-33) and mining (21), when a state gives it
# A NAICS code outside goods-making (retail, transport, offices, health, food service...) means the site is not a big
# load even when its name says "foods" or "plant". 22 (utilities) and 49 (warehousing, cold storage) stay in.
NAICS_NOT = re.compile(r"^\s*(4[2-8]|5\d|6\d|7\d|8\d|9\d)\d*\b")
NOT_INDUSTRY = re.compile(r"food service|restaurant|retail|staffing|hospital|school|office", re.I)
# Names that match the words above but are contractors, service firms, offices or stores, not the site's own load.
NOT_LOAD = re.compile(
    r"zachry|s&b plant|turner industries|\bABM\b|whole food|sunbelt|pharmaceutical|morning news|school bus|"
    r"compass group|fresh & ready|plant services|staffing|nuclear power plant|power plant|university|hospital|"
    r"rentals?\b|\bbank\b|insurance|office|corporate|\bservices?\b|education|church|\bmail\b|mission technologies|"
    r"headquarters|\bhq\b|call center|restaurant|\bstores?\b|retail|grocery|supermarket|pharmacy|casino|hotel|"
    r"remote|telework|statewide|various locations|randstad|adecco|aerotek|manpower|kelly services|labor ready", re.I)
# Words that point to only part of a site going (a shift or line), so the load may only drop, not disappear.
PARTIAL = re.compile(r"shift|line\b|department|division", re.I)


def miles(a, b, c, d):
    p = math.pi / 180
    x = (d - b) * p * math.cos((a + c) / 2 * p)
    return 3958.8 * math.hypot(x, (c - a) * p)


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def as_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


class Grid:
    """Points bucketed by half-degree cells, for 'what is within N miles' without scanning the whole country."""

    def __init__(self, pts):
        self.cells = defaultdict(list)
        for p in pts:
            self.cells[(int(p["lat"] * 2 // 1), int(p["lon"] * 2 // 1))].append(p)

    def near(self, lat, lon, mi):
        r = int(mi / 30) + 1           # a half-degree cell is at least ~17 miles wide in the lower 48
        ci, cj = int(lat * 2 // 1), int(lon * 2 // 1)
        out = []
        for i in range(ci - r, ci + r + 1):
            for j in range(cj - r, cj + r + 1):
                for p in self.cells.get((i, j), ()):
                    d = miles(lat, lon, p["lat"], p["lon"])
                    if d <= mi:
                        out.append((d, p))
        return sorted(out, key=lambda x: x[0])


def read_twc():
    rows = []
    for path in sorted(glob.glob(os.path.join(SRC, "twc-warn-*.xlsx"))):
        ws = openpyxl.load_workbook(path, read_only=True).active
        it = ws.iter_rows(values_only=True)
        head = [str(h or "").strip().upper() for h in next(it)]
        col = {h: i for i, h in enumerate(head)}
        for r in it:
            name = r[col["JOB_SITE_NAME"]] if "JOB_SITE_NAME" in col else None
            if not name:
                continue
            rows.append({"state": "TX", "site": str(name).strip(), "county": str(r[col["COUNTY_NAME"]] or "").strip().title(),
                         "city": str(r[col["CITY_NAME"]] or "").strip().title(), "address": "", "industry": "", "kind": "",
                         "jobs": int(r[col["TOTAL_LAYOFF_NUMBER"]] or 0),
                         "notice_date": as_date(r[col["NOTICE_DATE"]]), "layoff_date": as_date(r[col["LAYOFF_DATE"]]),
                         "source": "TWC WARN notice (%s)" % os.path.basename(path)[9:13], "link": TWC_PAGE})
    return rows


# States with no list on the page, and why (shown on the page). Checked Dec 2, 2026.
NOT_COVERED = {
    "MO": "site answers with an anti-bot challenge", "OK": "list is a web app that needs session tokens",
    "OH": "site answers 'not found' to automated requests", "MA": "site refuses automated requests (403)",
    "TN": "site refuses automated requests (403) most of the time", "CO": "site refuses automated requests (403)",
    "NM": "site rejects automated requests", "NV": "site refuses automated requests (403)",
    "GA": "list loads only through a request with a page token", "MS": "quarterly PDFs too irregular to read reliably",
    "AR": "notices are confidential under Arkansas law", "NH": "no published list (on request only)",
    "WY": "no published list", "FL": "held: waiting on a decision about the agency's separate listing app",
}

# States whose file is kept but left out of the list until Jaiden decides. FL: floridajobs.org answers 403 to our
# agent, but the agency's own WARN listing app on a separate address (reactwarn.floridajobs.org) answers normally.
HOLD = {"FL"}


def read_states():
    rows, sources = [], []
    for path in sorted(glob.glob(os.path.join(SRC, "warn", "*.json"))):
        d = json.load(open(path))
        st = d["state"]
        if st in HOLD:
            continue
        sources.append({"state": st, "name": d["source"], "url": d["page"], "fetched": d["fetched"], "count": d["count"]})
        for n in d["notices"]:
            rows.append({"state": st, "site": n["site"], "city": n.get("city") or "", "county": n.get("county") or "",
                         "address": n.get("address") or "", "industry": n.get("industry") or "", "kind": n.get("kind") or "",
                         "jobs": n.get("jobs"), "notice_date": as_date(n["notice_date"]),
                         "layoff_date": as_date(n["layoff_date"]) if n.get("layoff_date") else None,
                         "source": "%s WARN notice" % st, "link": n.get("url") or d["page"]})
    return rows, sources


def company_key(site):
    """Group a company's notices for one site (updates repeat the notice with '(Updated)' and the like)."""
    s = re.sub(r"\([^)]*\)?|\bupdated?\b|\bupd\b\.?|\bamend(ed|ment)?\b|-\s*\(.*$", " ", site, flags=re.I)
    s = re.sub(r",?\s*\b(inc|llc|lp|ltd|co|corp|company|corporation|l\.l\.c|us|usa)\b\.?", " ", s, flags=re.I)
    return norm(s)


def city_candidates(city, address):
    """'Passaic, Bergen' -> ['passaic', 'bergen']; 'Houston, TX' -> ['houston']; also the city part of an address."""
    out = []
    for part in re.split(r"[,;/&]|\band\b", city or ""):
        p = norm(re.sub(r"\b(city of|town of|village of|twp|township|borough|boro)\b", " ", part, flags=re.I))
        for q in (p, re.sub(r"\s[a-z]{2}$", "", p)):   # 'houston tx' -> also 'houston'
            if q and q not in out:
                out.append(q)
    m = re.search(r",\s*([A-Za-z .'-]+),?\s+[A-Z]{2}\s+\d{5}", address or "")
    if m and norm(m.group(1)) not in out:
        out.append(norm(m.group(1)))
    return out


def main():
    places = {}
    for st, name, lat, lon in json.load(open(os.path.join(SRC, "census-places.json")))["places"]:
        places.setdefault((st, norm(name)), (lat, lon))
        places.setdefault((st, norm(re.sub(r"^(saint|st\.?)\s", "st ", name, flags=re.I))), (lat, lon))
    counties = {}
    for st, name, lat, lon in json.load(open(os.path.join(SRC, "census-counties.json")))["counties"]:
        counties[(st, norm(re.sub(r"\s+(county|parish|borough|census area|municipality|city and borough)$", "", name, flags=re.I)))] = (lat, lon)
    subs = []
    for path in glob.glob(os.path.join(SRC, "hifld-*-substations.json")):
        subs += [s for s in json.load(open(path))["substations"]
                 if s.get("lat") is not None and (s.get("max_kv") or 0) >= MIN_KV
                 and (s.get("status") or "").upper() in ("IN SERVICE", "")]
    subs = Grid(subs)
    osm = []
    for path in glob.glob(os.path.join(SRC, "osm-*-substations.json")):
        osm += [o for o in json.load(open(path))["substations"] if o.get("name") and o.get("lat") is not None]
    osm = Grid(osm)
    lw = pagedata.load(os.path.join(WEB, "data", "texas-lines.json"), sites=False)   # lines split across files since Dec 2026
    stations = Grid([s for s in lw.get("stations") or [] if s.get("lat") is not None])
    eps = []
    for x in lw["lines"]:
        for e in x.get("endpoints") or []:
            if e.get("lat") is not None and x.get("market"):
                eps.append({"lat": e["lat"], "lon": e["lon"], "market": x["market"]})
    eps = Grid(eps)

    twc = read_twc()
    other, sources = read_states()
    raw = twc + other
    keep = {}
    for r in raw:
        if not r["notice_date"] or r["notice_date"] < SINCE:
            continue
        hay = r["site"] + " " + r["industry"]
        if not (HEAVY.search(hay) or NAICS_MFG.match(r["industry"])) or NOT_LOAD.search(r["site"]):
            continue
        if NAICS_NOT.match(r["industry"]) or NOT_INDUSTRY.search(r["industry"]):
            continue
        k = (r["state"], company_key(r["site"]), norm(r["city"]) or norm(r["county"]))
        cur = keep.get(k)
        if not cur:
            keep[k] = dict(r, notices=1, first_notice=r["notice_date"])
        else:
            cur["notices"] += 1
            cur["first_notice"] = min(cur["first_notice"], r["notice_date"])
            if r["notice_date"] >= cur["notice_date"]:
                for f in ("site", "notice_date", "layoff_date", "source", "link", "kind"):
                    cur[f] = r[f] or cur[f]
            cur["jobs"] = max(cur["jobs"] or 0, r["jobs"] or 0) or None
    # The same company and place spelled two ways ("Dreyer's" / "Dryer's"): merge into the one with the newer notice.
    by_place, merged = defaultdict(list), []
    for r in sorted(keep.values(), key=lambda r: r["notice_date"], reverse=True):
        place = (r["state"], norm(r["city"]) or norm(r["county"]))
        ck = company_key(r["site"])
        twin = next((m for m in by_place[place] if difflib.SequenceMatcher(None, ck, company_key(m["site"])).ratio() >= 0.9), None)
        if twin:
            twin["notices"] += r["notices"]
            twin["first_notice"] = min(twin["first_notice"], r["first_notice"])
            twin["jobs"] = max(twin["jobs"] or 0, r["jobs"] or 0) or None
            continue
        by_place[place].append(r)
        merged.append(r)
    sites = [r for r in merged if (r["jobs"] or 0) >= MIN_JOBS or (r["jobs"] is None and r["kind"] == "closure")]

    def sub_name(s):
        name = s.get("name") or ""
        if not name or re.match(r"^(UNKNOWN|TAP)\d*", name.upper()):
            named = osm.near(s["lat"], s["lon"], 0.6)
            return named[0][1]["name"] if named else "Unnamed substation"
        return name.title() if name.isupper() else name

    out = []
    for r in sites:
        st = r["state"]
        loc, where = None, ""
        for c in city_candidates(r["city"], r["address"]):
            loc = places.get((st, c))
            if loc:
                where = "city"
                break
        if not loc and r["county"]:
            loc = counties.get((st, norm(r["county"])))
            where = "county" if loc else ""
        found, near = [], []
        market = STATE_MARKET.get(st, "")
        lat = lon = None
        if loc:
            lat, lon = loc
            radius = SUB_MI if where == "city" else COUNTY_SUB_MI
            cand = subs.near(lat, lon, radius)
            # the biggest-voltage ones first, then the nearest: a large site usually hangs off a 138 kV+ station
            top = sorted(cand, key=lambda x: (-(x[1].get("max_kv") or 0), x[0]))[:3]
            found = [{"name": sub_name(s), "kv": s.get("max_kv"), "miles_from_city": round(d, 1), "hifld_id": s.get("id"),
                      "lat": s["lat"], "lon": s["lon"]} for d, s in top]
            for d, s in stations.near(lat, lon, radius)[:4]:
                near.append({"station": s["name"], "miles": round(d, 1), "lines": s.get("lines", []),
                             "queued_projects": len(s.get("projects") or []),
                             "queued_mw": round(sum(x.get("mw") or 0 for x in s.get("projects") or []), 1)})
            m = eps.near(lat, lon, MARKET_MI)
            if m:
                market = m[0][1]["market"]
        when = r["layoff_date"] or r["notice_date"]
        group = "closed or cut back since 2023" if when and when <= TODAY else "closing soon"
        place = r["city"] if where == "city" or not r["county"] else r["county"] + (" Parish" if st == "LA" else " County")
        rec = {"id": "warn-%s-" % st.lower() + re.sub(r"\s+", "-", company_key(r["site"]))[:60] + "-" +
                     re.sub(r"\s+", "-", norm(r["city"]) or norm(r["county"])),
               "state": st, "market": market, "site": r["site"], "city": r["city"], "county": r["county"],
               "place": place, "located_by": where or "not placed", "jobs": r["jobs"], "kind": r["kind"],
               "industry": r["industry"], "notice_date": r["notice_date"].isoformat(),
               "first_notice": r["first_notice"].isoformat(),
               "layoff_date": r["layoff_date"].isoformat() if r["layoff_date"] else "",
               "notices": r["notices"], "group": group, "partial": bool(PARTIAL.search(r["site"])),
               "lat": lat, "lon": lon, "substations": found, "line_watch": near,
               "source": r["source"], "link": r["link"]}
        rec["regions"] = [k for k, (_, test) in REGIONS.items() if test(rec)]
        out.append(rec)
    order = ["closing soon", "closed or cut back since 2023"]
    out.sort(key=lambda r: (order.index(r["group"]), -(r["jobs"] or 0)))
    covered = sorted({"TX"} | {s["state"] for s in sources})
    doc = {"built": TODAY.isoformat(), "states": covered,
           "not_covered": {k: v for k, v in sorted(NOT_COVERED.items()) if k not in covered}, "window": "notices since %s" % SINCE.isoformat(),
           "min_jobs": MIN_JOBS, "groups": order, "count": len(out), "scanned": len(raw),
           "regions": {k: {"title": t, "sites": sum(k in r["regions"] for r in out)} for k, (t, _) in REGIONS.items()},
           "sources": [{"state": "TX", "name": "Texas Workforce Commission WARN notices (2023 to %d)" % TODAY.year,
                        "url": TWC_PAGE, "count": len(twc)}] + sources + [
                       {"name": "Census 2024 Gazetteer places and counties (locations)",
                        "url": "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"},
                       {"name": "HIFLD Electric Substations (location and voltage)", "url": "https://hifld-geoplatform.hub.arcgis.com/"}],
           "how": "A WARN notice gives the company, usually the city or county, and the number of jobs, not always the street "
                  "address, and rarely whether the whole site is closing. Each site is placed at its city's center (or the "
                  "county's center when the notice names only the county), and the three highest-voltage substations "
                  "(%d kV and up) within %.0f miles of a city (%.0f of a county center) are listed as the likely ones. The "
                  "market is the one of the nearest Line Watch substation within %.0f miles, else the state's main market. "
                  "Treat every row as a lead: check the notice, the county appraisal record and local news before relying on "
                  "it. Jobs are a rough stand-in for size; a refinery or steel mill uses far more power per job than a food "
                  "plant." % (MIN_KV, SUB_MI, COUNTY_SUB_MI, MARKET_MI),
           "sites": out}
    json.dump(doc, open(os.path.join(WEB, "data", "load-loss.json"), "w"), separators=(",", ":"))

    cols = ["group", "state", "market", "site", "city", "county", "jobs", "notice_date", "layoff_date", "closure",
            "partial", "located_by", "substation_1", "substation_1_kv", "substation_1_miles", "substation_2", "substation_3",
            "line_watch_nearby", "lat", "lon", "source", "link"]

    def write(key, rows):
        with open(os.path.join(WEB, "exports", "k2-%s-load-loss.csv" % key), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in rows:
                s = r["substations"] + [{}] * 3
                w.writerow([r["group"], r["state"], r["market"], r["site"], r["city"], r["county"], r["jobs"] or "",
                            r["notice_date"], r["layoff_date"], "yes" if r["kind"] == "closure" else "",
                            "yes" if r["partial"] else "", r["located_by"], s[0].get("name", ""), s[0].get("kv", ""),
                            s[0].get("miles_from_city", ""), s[1].get("name", ""), s[2].get("name", ""),
                            "; ".join(n["station"] for n in r["line_watch"]), r["lat"] or "", r["lon"] or "", r["source"],
                            r["link"]])
        feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
                  "properties": {"site": r["site"], "group": r["group"], "state": r["state"], "market": r["market"],
                                 "jobs": r["jobs"], "city": r["city"], "county": r["county"], "notice_date": r["notice_date"],
                                 "layoff_date": r["layoff_date"], "substation": (r["substations"] or [{}])[0].get("name"),
                                 "kv": (r["substations"] or [{}])[0].get("kv"), "location": r["located_by"] + " center"}}
                 for r in rows if r["lat"] is not None]
        json.dump({"type": "FeatureCollection", "features": feats},
                  open(os.path.join(WEB, "exports", "k2-%s-load-loss.geojson" % key), "w"))

    write("all", out)
    for k in REGIONS:
        write(k, [r for r in out if k in r["regions"]])
    print("%d WARN notices scanned in %d states, %d large sites kept (%d closing soon), %d placed by county, %d not placed"
          % (len(raw), len(covered), len(out), sum(r["group"] == "closing soon" for r in out),
             sum(r["located_by"] == "county" for r in out), sum(r["lat"] is None for r in out)))
    for k, v in doc["regions"].items():
        print("  %-12s %4d sites" % (k, v["sites"]))


if __name__ == "__main__":
    main()
