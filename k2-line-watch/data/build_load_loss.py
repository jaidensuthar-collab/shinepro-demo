"""Build the "big users leaving" list: large Texas facilities (plants, mills, refineries, food processing) that filed a
WARN notice of layoffs or closure, and the substations near them.

Why it matters (John, Nov 30, 2026): when a big electricity user shuts down, the substation and lines that fed it can
have room for a new large load or generation project, even when nothing new is planned there yet. Power plants
shutting down are the other half of this and are built by build_retirements.py.

What a WARN notice is: under the federal WARN Act, an employer must give 60 days' notice before a plant closing or a
mass layoff. The Texas Workforce Commission (TWC) posts every notice it gets. A notice lists the company, city,
county and number of jobs, but not the street address or whether the whole site is closing, so every row here is a
lead to check, not a confirmed closure.

Inputs
  data/sources/twc-warn-YYYY.xlsx         TWC WARN notice listings (https://www.twc.texas.gov/data-reports/warn-notice)
  data/sources/census-places.json         Census 2024 Gazetteer places (city locations)
  data/sources/hifld-tx-substations.json  HIFLD substations (location and highest voltage)
  data/sources/osm-tx-substations.json    OpenStreetMap substations (names where HIFLD has none)
  web/data/texas-lines.json               Line Watch stations (planned line work nearby)
Outputs
  web/data/load-loss.json, web/exports/k2-texas-load-loss.csv, web/exports/k2-texas-load-loss.geojson

Refresh: download the current year's file from the TWC page above into data/sources/twc-warn-YYYY.xlsx (the weekly
refresh does this), then run python3 data/build_load_loss.py.
"""
import csv
import datetime as dt
import glob
import json
import math
import os
import re

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "sources")
WEB = os.path.join(HERE, "..", "web")
TODAY = dt.date.today()
SINCE = dt.date(2023, 1, 1)        # same window as the power plants list: since 2023
MIN_JOBS = 50                      # smaller sites rarely use enough power to matter at transmission level
SUB_MI = 5.0                       # notices give only the city, so look this far from the city center
MIN_KV = 69
TWC_PAGE = "https://www.twc.texas.gov/data-reports/warn-notice"

# Sites that usually draw a lot of power. Matched against the job site name.
HEAVY = re.compile(
    r"manufactur|\bmfg\b|\bplant\b|\bmills?\b|refin|steel|metal|chemical|plastic|foundry|semiconductor|wafer|\bfab\b|"
    r"cement|paper|packag|glass|assembly|factory|processing|\bfoods?\b|poultry|beef|pork|meat|bakery|baking|brewing|"
    r"bottling|data cent|smelt|alumin|\btire|forg(e|ing)|elastomer|nylon|LNG|petro|polymer|resin|textile|furniture|"
    r"cold storage|\bice\b", re.I)
# Names that match the words above but are contractors, service firms, offices or stores, not the site's own load.
NOT_LOAD = re.compile(
    r"zachry|s&b plant|turner industries|\bABM\b|whole food|sunbelt|pharmaceutical|morning news|school bus|"
    r"compass group|fresh & ready|plant services|staffing|nuclear power plant|power plant|university|hospital|"
    r"rentals?\b|\bbank\b|insurance|office|corporate|\bservices?\b|education|church|\bmail\b|mission technologies", re.I)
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


def read_warn():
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
            rows.append({"site": str(name).strip(), "county": str(r[col["COUNTY_NAME"]] or "").strip().title(),
                         "city": str(r[col["CITY_NAME"]] or "").strip().title(),
                         "jobs": int(r[col["TOTAL_LAYOFF_NUMBER"]] or 0),
                         "notice_date": as_date(r[col["NOTICE_DATE"]]), "layoff_date": as_date(r[col["LAYOFF_DATE"]]),
                         "file": os.path.basename(path)})
    return rows


def company_key(site):
    """Group a company's notices for one site (updates repeat the notice with '(Updated)' and the like)."""
    s = re.sub(r"\([^)]*\)?|\bupdated?\b|\bupd\b\.?|-\s*\(.*$", " ", site, flags=re.I)
    s = re.sub(r",?\s*\b(inc|llc|lp|ltd|co|corp|company|corporation)\b\.?", " ", s, flags=re.I)
    return norm(s)


def main():
    places = {}
    for st, name, lat, lon in json.load(open(os.path.join(SRC, "census-places.json")))["places"]:
        if st == "TX":
            places.setdefault(norm(name), (lat, lon))
    hifld = [s for s in json.load(open(os.path.join(SRC, "hifld-tx-substations.json")))["substations"]
             if s.get("lat") is not None and (s.get("max_kv") or 0) >= MIN_KV
             and (s.get("status") or "").upper() in ("IN SERVICE", "")]
    osm = [o for o in json.load(open(os.path.join(SRC, "osm-tx-substations.json")))["substations"] if o.get("name")]
    lw = json.load(open(os.path.join(WEB, "data", "texas-lines.json")))
    stations = [s for s in lw.get("stations") or [] if s.get("lat") is not None]

    raw = read_warn()
    keep = {}
    for r in raw:
        if not r["notice_date"] or r["notice_date"] < SINCE:
            continue
        if not HEAVY.search(r["site"]) or NOT_LOAD.search(r["site"]):
            continue
        k = (company_key(r["site"]), norm(r["city"]))
        cur = keep.get(k)
        if not cur:
            keep[k] = dict(r, notices=1, first_notice=r["notice_date"])
        else:
            cur["notices"] += 1
            cur["first_notice"] = min(cur["first_notice"], r["notice_date"])
            if r["notice_date"] >= cur["notice_date"]:
                for f in ("site", "notice_date", "layoff_date", "file"):
                    cur[f] = r[f]
            cur["jobs"] = max(cur["jobs"], r["jobs"])
    sites = [r for r in keep.values() if r["jobs"] >= MIN_JOBS]

    def sub_name(s):
        name = s.get("name") or ""
        if not name or re.match(r"^(UNKNOWN|TAP)\d*", name.upper()):
            named = [(miles(s["lat"], s["lon"], o["lat"], o["lon"]), o) for o in osm]
            named = [x for x in named if x[0] <= 0.6]
            return min(named, key=lambda x: x[0])[1]["name"] if named else "Unnamed substation"
        return name.title() if name.isupper() else name

    out = []
    for r in sites:
        loc = places.get(norm(r["city"]))
        subs, near = [], []
        if loc:
            lat, lon = loc
            cand = sorted(((miles(lat, lon, s["lat"], s["lon"]), s) for s in hifld), key=lambda x: x[0])
            cand = [x for x in cand if x[0] <= SUB_MI]
            # the biggest-voltage ones first, then the nearest: a large site usually hangs off a 138 kV+ station
            top = sorted(cand, key=lambda x: (-(x[1].get("max_kv") or 0), x[0]))[:3]
            subs = [{"name": sub_name(s), "kv": s.get("max_kv"), "miles_from_city": round(d, 1), "hifld_id": s.get("id"),
                     "lat": s["lat"], "lon": s["lon"]} for d, s in top]
            for st in stations:
                d = miles(lat, lon, st["lat"], st["lon"])
                if d <= SUB_MI:
                    near.append({"station": st["name"], "miles": round(d, 1), "lines": st.get("lines", []),
                                 "queued_projects": len(st.get("projects") or []),
                                 "queued_mw": round(sum(x.get("mw") or 0 for x in st.get("projects") or []), 1)})
            near.sort(key=lambda n: n["miles"])
        else:
            lat = lon = None
        when = r["layoff_date"] or r["notice_date"]
        group = "closed or cut back since 2023" if when and when <= TODAY else "closing soon"
        out.append({"id": "warn-" + re.sub(r"\s+", "-", company_key(r["site"]))[:60] + "-" + re.sub(r"\s+", "-", norm(r["city"])),
                    "site": r["site"], "city": r["city"], "county": r["county"], "jobs": r["jobs"],
                    "notice_date": r["notice_date"].isoformat(), "first_notice": r["first_notice"].isoformat(),
                    "layoff_date": r["layoff_date"].isoformat() if r["layoff_date"] else "",
                    "notices": r["notices"], "group": group, "partial": bool(PARTIAL.search(r["site"])),
                    "lat": lat, "lon": lon, "substations": subs, "line_watch": near[:4],
                    "source": "TWC WARN notice (%s)" % r["file"].replace("twc-warn-", "").replace(".xlsx", ""),
                    "link": TWC_PAGE})
    order = ["closing soon", "closed or cut back since 2023"]
    out.sort(key=lambda r: (order.index(r["group"]), -r["jobs"]))
    doc = {"built": TODAY.isoformat(), "state": "TX", "window": "notices since %s" % SINCE.isoformat(),
           "min_jobs": MIN_JOBS, "groups": order, "count": len(out), "scanned": len(raw),
           "sources": [{"name": "Texas Workforce Commission WARN notices (2023 to %d)" % TODAY.year, "url": TWC_PAGE},
                       {"name": "Census 2024 Gazetteer places (city locations)",
                        "url": "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"},
                       {"name": "HIFLD Electric Substations (location and voltage)", "url": "https://hifld-geoplatform.hub.arcgis.com/"}],
           "how": "A WARN notice gives the company, city and number of jobs, not the street address, and does not say whether "
                  "the whole site is closing. Each site is placed at its city's center, and the three highest-voltage "
                  "substations (%d kV and up) within %.0f miles are listed as the likely ones. Treat every row as a lead: "
                  "check the notice, the county appraisal record and local news before relying on it. Jobs are a rough "
                  "stand-in for size; a refinery or steel mill uses far more power per job than a food plant." % (MIN_KV, SUB_MI),
           "sites": out}
    json.dump(doc, open(os.path.join(WEB, "data", "load-loss.json"), "w"), indent=1)

    cols = ["group", "site", "city", "county", "jobs", "notice_date", "layoff_date", "partial", "substation_1",
            "substation_1_kv", "substation_1_miles", "substation_2", "substation_3", "line_watch_nearby", "city_lat",
            "city_lon", "source", "link"]
    with open(os.path.join(WEB, "exports", "k2-texas-load-loss.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in out:
            s = r["substations"] + [{}] * 3
            w.writerow([r["group"], r["site"], r["city"], r["county"], r["jobs"], r["notice_date"], r["layoff_date"],
                        "yes" if r["partial"] else "", s[0].get("name", ""), s[0].get("kv", ""),
                        s[0].get("miles_from_city", ""), s[1].get("name", ""), s[2].get("name", ""),
                        "; ".join(n["station"] for n in r["line_watch"]), r["lat"] or "", r["lon"] or "", r["source"],
                        r["link"]])
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
              "properties": {"site": r["site"], "group": r["group"], "jobs": r["jobs"], "city": r["city"],
                             "county": r["county"], "notice_date": r["notice_date"], "layoff_date": r["layoff_date"],
                             "substation": (r["substations"] or [{}])[0].get("name"),
                             "kv": (r["substations"] or [{}])[0].get("kv"), "location": "city center"}}
             for r in out if r["lat"] is not None]
    json.dump({"type": "FeatureCollection", "features": feats},
              open(os.path.join(WEB, "exports", "k2-texas-load-loss.geojson"), "w"))
    print("%d WARN notices scanned, %d large sites kept (%d closing soon, %d closed or cut back), %d without a city match"
          % (len(raw), len(out), sum(r["group"] == "closing soon" for r in out),
             sum(r["group"] != "closing soon" for r in out), sum(r["lat"] is None for r in out)))


if __name__ == "__main__":
    main()
