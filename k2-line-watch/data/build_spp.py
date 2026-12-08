"""SPP lines for Line Watch: every SPP state (Texas Panhandle / South Plains / Northeast Texas, Oklahoma, Kansas,
Nebraska, New Mexico, the Dakotas, Montana, Wyoming, Colorado (RTO West, Apr 2026) and SPP's parts of Iowa,
Minnesota, Missouri, Arkansas and Louisiana).

Source: SPP's 2026 Transmission Expansion Plan (STEP) project list, Appendix 1 (sources/spp-step-2026.xlsx), from
https://www.spp.org/documents/76727/2026%20spp%20transmission%20expansion%20(step)%20plan.zip
Every upgrade SPP has approved or is tracking, with owner, state, in-service date, status and end buses.

Same scope and stages as the ERCOT list: new and rebuilt lines 10 kV and up and new 345 kV+ substations, built in the
last 3 years or due within the next 5. Terminal equipment, transformers, reactors and switching changes are left out.

    python3 data/build_spp.py        # prints what it would add
"""
import datetime
import difflib
import json
import math
import os
import re
from collections import Counter

import openpyxl

import build_catalog as B

STEP_URL = "https://www.spp.org/engineering/transmission-planning/"
STEP_FILE = os.path.join(B.HERE, "sources", "spp-step-2026.xlsx")
STEP_LABEL = "2026 STEP project list (Appendix 1, posted Oct 2026)"
STEP_DOC = "76727"   # SPP document id of the STEP zip this list was built from (lw.py texas watches for a newer one)
STATE_NAME = {"TX": "Texas", "OK": "Oklahoma", "AR": "Arkansas", "KS": "Kansas", "MO": "Missouri", "NM": "New Mexico", "LA": "Louisiana",
              "ND": "North Dakota", "SD": "South Dakota", "MN": "Minnesota", "WI": "Wisconsin", "IA": "Iowa", "IL": "Illinois",
              "IN": "Indiana", "MI": "Michigan", "KY": "Kentucky", "MS": "Mississippi",
              "PA": "Pennsylvania", "OH": "Ohio", "VA": "Virginia", "WV": "West Virginia", "MD": "Maryland", "NJ": "New Jersey",
              "DE": "Delaware", "DC": "District of Columbia", "NC": "North Carolina", "TN": "Tennessee",
              "NE": "Nebraska", "MT": "Montana", "WY": "Wyoming", "CO": "Colorado",
              "CA": "California", "NV": "Nevada", "AZ": "Arizona", "ID": "Idaho", "UT": "Utah",
              "NY": "New York", "CT": "Connecticut", "MA": "Massachusetts", "ME": "Maine", "NH": "New Hampshire",
              "RI": "Rhode Island", "VT": "Vermont", "OR": "Oregon", "WA": "Washington",
              "GA": "Georgia", "NC": "North Carolina", "SC": "South Carolina", "TN": "Tennessee", "AL": "Alabama", "FL": "Florida",
              "KY": "Kentucky", "MS": "Mississippi", "AK": "Alaska", "HI": "Hawaii"}
HOME = ("TX", "OK", "KS", "NE", "NM", "ND", "SD", "MT", "WY", "CO", "IA", "MN", "MO", "AR", "LA")   # SPP's states (Nov 2026)
NEIGHBORS = ()
STATE_BOX = {"TX": (-106.7, 25.8, -93.5, 36.6), "OK": (-103.1, 33.6, -94.4, 37.1)}
OWNERS = {"SPS": "SPS (Xcel Energy)", "OGE": "OG&E", "AEP": "AEP (PSO / SWEPCO)", "WFEC": "Western Farmers", "GRDA": "GRDA",
          "ETEC": "ETEC", "LEA": "Lea County Coop", "NEET": "NextEra (NEET)", "TBD": "not assigned yet"}
BUILT = {"complete", "in service", "closed out"}
EARLY = {"identified", "re-evaluation", "pending ntc/ntc-c"}
EXTRA = r"\b(INTERCHANGE|INT|EHV|SUBSTATION|SUB|SWITCHING|STATION|SW|CKT\s*\d*|CIRCUIT\s*\d*|PLANT)\b"


def norm(v):
    return re.sub(r"\s+", " ", str(v or "").replace("\n", " ")).strip()


def sbase(name):
    """'Lubbock South Interchange 230 kV' -> 'LUBBOCK SOUTH'; 'CLEO JCT' -> 'CLEO JUNCTION'; 'MATHEWSON 345' -> 'MATHEWSON'."""
    n = B.base(re.sub(r"\(.*?\)", " ", norm(name)))
    n = re.sub(EXTRA, " ", n)
    n = re.sub(r"\bJCT\b", "JUNCTION", n)
    n = re.sub(r"^FT\b", "FORT", n)
    n = re.sub(r"\s\d{2,3}(\s?KV)?$", "", re.sub(r"\s+", " ", n).strip())
    return re.sub(r"\s+", " ", n).strip()


def read_step(path=STEP_FILE):
    rows = list(openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True))
    head = next(i for i, r in enumerate(rows) if r and norm(r[0]) == "NTC ID")
    cols = [norm(c) for c in rows[head]]
    out = []
    for r in rows[head + 1:]:
        if not any(r):
            continue
        d = dict(zip(cols, r))
        states = set(re.findall(r"\b(" + "|".join(HOME) + r")\b", norm(d.get("State(s)"))))
        if states:
            d["states"] = sorted(states, key=HOME.index)
            out.append(d)
    return out


def kv_of(d):
    v = norm(d.get("Voltages (kV)"))
    kvs = [int(x) for x in re.findall(r"\d+", v)] or [int(x) for x in re.findall(r"(\d{2,3})\s*-?\s*kV", norm(d.get("Upgrade Name")), re.I)]
    return B.stated_kv(max(kvs), norm(d.get("Upgrade Name"))) if kvs else 0


ENDS = re.compile(r"^(?:Line\s*-\s*)?(.+?)\s+\d{2,3}(?:/\d{2,3})?\s*-?\s*kV", re.I)


def line_ends(name):
    """'Tecovas – Potter County 345 kV Ckt 1 New Line' -> ['Tecovas', 'Potter County']."""
    m = ENDS.match(norm(name).replace("–", "-"))
    if not m:
        return []
    parts = [re.sub(r"(?i)\s+(ckt|circuit)\s*\d+$", "", p.strip(" ,")) for p in re.split(r"\s+-\s+|\s*-\s+|\s+-\s*", m[1]) if p.strip(" ,")]
    return parts if len(parts) >= 2 else []


def classify(d):
    """kv, project type, upgrade kind, end names, miles new, miles upgraded; None for equipment and small work."""
    name, desc = norm(d.get("Upgrade Name")), norm(d.get("Project Description/ Comments"))
    text = f"{name} {desc}"
    kv = kv_of(d)
    gen0 = re.search(r"GEN-\d{4}-\d+", norm(d.get("Project Name")) + " " + text)
    new_station = kv >= 345 and re.search(r"(NEW|BUILD|INSTALL|CONSTRUCT|ESTABLISH)\b.{0,40}(SUBSTATION|SWITCHING STATION|SWITCHYARD)", text, re.I)
    kind = B.sub_upgrade(text) if kv >= 230 and not line_ends(name) and not new_station else None
    if kind and not re.search(r"(NEW|BUILD|INSTALL|CONSTRUCT|ESTABLISH)\b.{0,40}(SUBSTATION|SWITCHING STATION|SWITCHYARD)", name, re.I):
        site = re.sub(r"(?i)\s+\d{3}(/\d{2,3})?\s*kV.*$", "", name).strip() or name
        return kv, "substation upgrade", kind, [site], 0.0, 0.0, gen0
    if kv < B.MIN_KV or re.search(r"TERMINAL|TRANSFORMER|\bXFR\b|REACTOR|CAPACITOR|STATCOM|SVC\b|BREAKER|RELAY|METER|RING BUS|"
                             r"WAVE ?TRAP|JUMPER|SWITCHES|CT\b|BUS TIE", name, re.I):
        return None
    m = lambda rx: re.search(rx, text, re.I)
    mi = re.search(r"(\d+(?:\.\d+)?)[- ]mile", desc, re.I)
    miles = float(mi[1]) if mi else 0.0
    new_mi, upg_mi = B.num(d.get("Number of New")), B.num(d.get("Number of Rebuild/Reconductor")) or B.num(d.get("Number of Voltage Conversion"))
    ends = line_ends(name)
    gen = re.search(r"GEN-\d{4}-\d+", norm(d.get("Project Name")) + " " + text)
    if ends and m(r"NEW LINE|\bBUILD\b|NEW .{0,20}CIRCUIT|\bCONSTRUCT"):
        return kv, "new line", "second circuit" if m(r"CKT\s*2|CIRCUIT 2|SECOND CIRCUIT|DOUBLE CIRCUIT") else "", ends, new_mi or miles, 0.0, gen
    if ends and m(r"REBUILD|RECONDUCT|CONVER|UPRATE|UPGRADE"):
        kind = next((k for k, rx in B.UPGRADE_KIND if rx.search(text)), "upgrade")
        return kv, "upgrade", kind, ends, 0.0, upg_mi or miles, gen
    if kv >= 345 and m(r"(NEW|BUILD|INSTALL|CONSTRUCT|ESTABLISH)\b.{0,40}(SUBSTATION|SWITCHING STATION|SWITCHYARD)") and \
            not re.search(r"EXPAN|TERMINAL", name, re.I):   # the name, not the description: a new station's description often adds "terminal equipment"
        site = re.sub(r"(?i)^new\s+\d{3}(/\d{3})?\s*kV\s+substation\s+at\s+", "", name)
        site = re.sub(r"(?i)\s+\d{3}(/\d{3})?\s*kV.*$", "", site).strip()
        return kv, "new substation", "", [site], 0.0, 0.0, gen
    return None


def stage(d, ptype):
    status = norm(d.get("Project Status")).lower()
    isd = d.get("Project Owner Indicated In-Service Date")
    isd = isd.date() if isinstance(isd, datetime.datetime) else isd if isinstance(isd, datetime.date) else None
    label = norm(d.get("Project Status"))
    if status in BUILT:
        if isd and isd >= B.CUTOFF:
            return "built", f"SPP: {label.lower()}, in service {isd:%Y-%m}"
        return None, ""
    if status in EARLY:
        return "proposed", f"SPP: {label.lower()}; in SPP's plan but no notice to construct yet"
    if isd and isd < B.TODAY.replace(day=1):
        return "in construction", f"estimated: planned in-service date {isd:%Y-%m} has passed and SPP has not marked it complete"
    if ptype == "upgrade":
        return "approved", f"SPP: notice to construct issued ({label}); an upgrade in its existing corridor, so there is no new route to approve"
    if ptype == "substation upgrade":
        return "approved", f"SPP: notice to construct issued ({label}); work inside an existing substation, so there is no new site to approve"
    if isd and isd <= B.TODAY + datetime.timedelta(days=548):
        return "approved", f"estimated: SPP notice to construct issued ({label}) and due within 18 months, so its route and site should be settled"
    return "planned", f"SPP: notice to construct issued ({label}); the route or site is not final yet"


class SppPlaces:
    """HIFLD and OpenStreetMap substations in Texas and Oklahoma, by name. SPP gives no county, so a name must be
    unique (one place) among transmission-level substations, or the nearest one to the line's other end."""
    def __init__(self, researched=None, states=None):
        self.pts = {}
        self.researched = researched or {}
        self.states = tuple(states or HOME + NEIGHBORS)   # MISO uses this finder too, with its own states
        for st in self.states:
            f = os.path.join(B.HERE, "sources", f"hifld-{st.lower()}-substations.json")
            for s in json.load(open(f))["substations"] if os.path.exists(f) else []:
                if re.match(r"(UNKNOWN|TAP)\d+$", s["name"]):
                    continue
                self.pts.setdefault(sbase(s["name"]), []).append(
                    {"lat": s["lat"], "lon": s["lon"], "kv": s.get("max_kv") or 0, "state": st, "county": str(s["county"]).title(),
                     "basis": f"HIFLD substation {s['name']} ({str(s['county']).title()} County, {STATE_NAME[st]}, {s['max_kv']} kV max)",
                     "source": B.HIFLD_URL})
            f = os.path.join(B.HERE, "sources", f"osm-{st.lower()}-substations.json")
            for s in json.load(open(f))["substations"] if os.path.exists(f) else []:
                volts = [int(v) for v in re.findall(r"\d+", s.get("voltage") or "")]
                self.pts.setdefault(sbase(s["name"]), []).append(
                    {"lat": s["lat"], "lon": s["lon"], "kv": max(volts) // 1000 if volts else (115 if s.get("kind") == "transmission" else 0),
                     "state": st, "county": "", "source": "https://www.openstreetmap.org/" + s["osm"],
                     "basis": f"OpenStreetMap substation '{s['name']}'" + (f", {s['voltage']} V" if s.get("voltage") else "")
                              + (f", {s['operator']}" if s.get("operator") else "")})

        self.keys = list(self.pts)
        # Hand-researched points for line ends the maps don't place by name (sources/kv115-locations-2026.json, Dec 2026):
        # keyed by name and state, used before the maps. County-only finds sit at the county's center.
        self.manual = {}
        f = os.path.join(B.HERE, "sources", "kv115-locations-2026.json")
        for s in json.load(open(f))["stations"] if os.path.exists(f) else []:
            self.manual[(sbase(s["name"]), s["state"])] = s
        self.towns = {}
        f = os.path.join(B.HERE, "sources", "census-places.json")
        for st, name, lat, lon in json.load(open(f))["places"] if os.path.exists(f) else []:
            self.towns.setdefault((sbase(name), st), []).append((name, lat, lon))

    def county_at(self, pt):
        """County from the point (OpenStreetMap and town points carry none), so one substation is one record across sources."""
        if not hasattr(self, "rings"):
            self.rings = json.load(open(os.path.join(B.WEB, "counties.json")))
            self.boxes = {k: (min(x for r in v for x, _ in r), min(y for r in v for _, y in r), max(x for r in v for x, _ in r),
                              max(y for r in v for _, y in r)) for k, v in self.rings.items() if k[:2] in self.states}
        for k, (x0, y0, x1, y1) in self.boxes.items():
            if k[:2] == pt.get("state") and x0 <= pt["lon"] <= x1 and y0 <= pt["lat"] <= y1 and B.in_county(self, k, pt):
                return k.split("|")[1]
        return ""

    def town(self, name, states):
        """Many SPP substations are named for their town ('Kingfisher', 'Talihina'). If the name is one town in the
        line's states, place the substation at that town: good enough to see the area, not to find the parcel."""
        b = sbase(re.sub(r"(?i)\b(tap|sw|switch|switchyard|east|west|north|south|ne|nw|se|sw)\b", " ", name))
        hits = [(st, t) for st in states for t in self.towns.get((b, st), [])]
        if len(hits) != 1:
            return None
        st, (town, lat, lon) = hits[0]
        return {"name": name, "county": "", "state": st, "lat": lat, "lon": lon, "confidence": "town",
                "basis": f"Center of {town}, {STATE_NAME[st]}: the substation is named for the town but is not on public maps by this name",
                "source": "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"}

    def find(self, name, kv, states, near=None, strict=True):
        """strict: only substations in the states SPP lists for the row. Otherwise any state, but only within about
        200 miles of the line's other end (a line from Oklahoma into the Panhandle ends in Texas)."""
        b = sbase(name)
        m = next((self.manual[(b, st)] for st in states if (b, st) in self.manual), None)
        if m:
            return {"name": name, "county": m.get("county", ""), "state": m["state"], "lat": m["lat"], "lon": m["lon"],
                    "confidence": m["confidence"], "basis": m["basis"], "source": m["source"]}
        r = self.researched.get(b)
        if r:
            return {"name": name, "county": r.get("county", ""), "state": r.get("state", states[0]), "lat": r["lat"], "lon": r["lon"],
                    "confidence": r["confidence"], "basis": r["basis"], "source": r["source"]}
        ok = (lambda c: c["state"] in states) if strict else \
            (lambda c: near is not None and miles(c, near) <= 200)
        keys = [b, b + " COUNTY", re.sub(r" COUNTY$", "", b)]   # 'Potter' / 'Potter County'
        cands = next(([c for c in self.pts.get(k, []) if ok(c)] for k in keys if any(ok(c) for c in self.pts.get(k, []))), [])
        spelled = ""
        if not cands and len(b) >= 6:
            # One-letter spelling differences between SPP and the maps ('Matthewson' / 'MATHEWSON', 'Talequah' / 'TAHLEQUAH'),
            # only for a transmission-level station that passes the same state rule.
            close = [k for k in difflib.get_close_matches(b, self.keys, n=3, cutoff=0.88) if k[0] == b[0]]
            close = [k for k in close if any(ok(c) and c["kv"] >= 115 for c in self.pts[k])]
            if len(close) == 1:
                cands, spelled = [c for c in self.pts[close[0]] if ok(c)], close[0]
        if not cands:
            return None
        hi = [c for c in cands if c["kv"] >= min(kv, 115)] or cands
        groups = []
        for c in hi:   # one station's HIFLD and OSM points differ a little: group points within about 5 miles
            g = next((g for g in groups if abs(g[0]["lat"] - c["lat"]) < 0.08 and abs(g[0]["lon"] - c["lon"]) < 0.08), None)
            g.append(c) if g else groups.append([c])
        conf, why = ("approx", f"; matched by spelling (SPP writes '{name}')") if spelled else ("exact", "")
        if len(groups) > 1:
            top = max(max(c["kv"] for c in g) for g in groups)
            biggest = [g for g in groups if max(c["kv"] for c in g) == top]
            if near:
                groups.sort(key=lambda g: miles(g[0], near))
                why += f"; one of {len(groups)} places with this name, the nearest to the line's other end"
            elif len(biggest) == 1 and top >= 230:
                groups = biggest
                why += f"; one of {len(groups)} places with this name, the only one at {top} kV"
            else:
                return None
            conf = "approx"
        g = groups[0]
        c = next((c for c in g if c["county"]), g[0])   # HIFLD carries the county
        return {"name": name, "county": c["county"], "state": c["state"], "lat": g[0]["lat"], "lon": g[0]["lon"], "confidence": conf,
                "basis": g[0]["basis"] + why, "source": g[0]["source"]}


def miles(a, b):
    return 69.0 * math.hypot(a["lat"] - b["lat"], (a["lon"] - b["lon"]) * math.cos(math.radians(a["lat"])))


def owner(d):
    o = norm(d.get("Project Owner"))
    return OWNERS.get(o, o)


def spp_lines(researched=None):
    """Line records in the same shape as the ERCOT ones, market 'SPP'."""
    places = SppPlaces(researched)
    groups = {}
    for d in read_step():
        c = classify(d)
        if not c:
            continue
        kv, ptype, detail, ends, new_mi, upg_mi, gen = c
        life, basis = stage(d, ptype)
        if not life:
            continue
        isd = d.get("Project Owner Indicated In-Service Date")
        isd = B.ym(isd)
        if isd and isd > B.HORIZON:
            continue
        ckt = re.search(r"CKT\s*(\d)", norm(d.get("Upgrade Name")), re.I)
        key = (frozenset(sbase(e) for e in ends), kv, ptype, ckt[1] if ckt else "1")
        g = groups.setdefault(key, {"rows": [], "kv": kv, "ptype": ptype, "detail": detail, "ends": ends, "gen": gen})
        g["rows"].append((d, life, basis, new_mi, upg_mi, isd))
    out = []
    for key, g in groups.items():
        rows = g["rows"]
        # One line SPP splits between two owners (each builds its part) is one line; it is as far along as its slower part.
        d, life, basis, _, _, isd = max(rows, key=lambda t: B.STAGES.index(t[1]))
        states = sorted({s for r in rows for s in r[0]["states"]}, key=HOME.index)
        ids = sorted({str(r[0].get("Upgrade ID")) for r in rows})
        ends = []
        for n in g["ends"]:
            ends.append(places.find(n, g["kv"], states) or {"name": n, "county": "", "state": "", "confidence": "unknown",
                                                              "basis": "Not on public maps by this name (SPP gives no county)"})
        for i, e in enumerate(ends):   # ambiguous names: take the one nearest the other end; then across the state line
            near = next((o for o in ends if o is not e and o.get("lat") is not None), None)
            if e.get("lat") is None and near:
                ends[i] = places.find(e["name"], g["kv"], states, near) or places.find(e["name"], g["kv"], states, near, strict=False) or e
        for i, e in enumerate(ends):
            if e.get("lat") is None:
                ends[i] = places.town(e["name"], [s for s in states if s in HOME]) or e
        for e in ends:
            e["name"] = re.sub(r"\s+", " ", e["name"]).strip()
            if e.get("lat") is not None and not e.get("county"):
                e["county"] = places.county_at(e)
        placed = [e for e in ends if e.get("lat") is not None]
        if placed and not any(e["state"] in HOME for e in placed):
            continue   # SPP lists the state that pays; the line itself is outside SPP's states
        placed_states = sorted({e["state"] for e in placed if e["state"] in HOME} or set(states), key=list(HOME).index)
        name = norm(d.get("Upgrade Name")).replace("–", "-")
        name = re.sub(r"\s+", " ", re.sub(r"\s*\((SPS|OGE|AEP|WFEC|GRDA)\)\s*$", "", name))
        purpose = "generator hookup" if g["gen"] else "shared grid"
        rec = {"id": "spp-" + ids[0], "ercot_project": "", "spp_upgrades": ids, "spp_project": str(d.get("Project ID") or ""),
               "spp_ntc": str(d.get("NTC ID") or ""), "name": name,
               "description": norm(d.get("Project Description/ Comments"))[:400], "kv": g["kv"], "project_type": g["ptype"],
               "upgrade_kind": g["detail"], "lifecycle": life, "lifecycle_basis": basis, "tpit_status": "",
               "spp_status": norm(d.get("Project Status")), "utility": " / ".join(dict.fromkeys(owner(r[0]) for r in rows)),
               "from": ends[0]["name"], "to": ends[-1]["name"] if len(ends) > 1 else "",
               "county_from": ends[0].get("county", ""), "county_to": ends[-1].get("county", "") if len(ends) > 1 else "",
               "miles_new": round(max(r[3] for r in rows), 1), "miles_upgraded": round(max(r[4] for r in rows), 1), "transformer_mva": 0,
               "in_service": max((r[5] for r in rows if r[5]), default=""), "in_service_kind": "actual" if life == "built" else "projected",
               "construction_start": "", "capacity_mw": None, "purpose": purpose,
               "program": f"SPP {norm(d.get('Source Study'))}".strip(), "rpg": "", "tier": "", "ercot_board": "", "docket": "",
               "route_status": "existing corridor" if g["ptype"] == "upgrade" else "existing substation" if g["ptype"] == "substation upgrade" else "end substations only",
               "card_id": "", "card_ids": [], "endpoints": ends, "market": "SPP", "state": ", ".join(placed_states),
               "source": f"SPP STEP ({STEP_URL}), {STEP_LABEL}", "checked": "SPP " + STEP_LABEL.split(" (")[0]}
        if life == "built" and rec["in_service"] > B.TODAY.strftime("%Y-%m"):   # SPP marks it in service but kept the owner's old future date
            rec["lifecycle_basis"] += f" SPP's date for it ({rec['in_service']}) is the owner's old projected date, so it is left blank."
            rec["in_service"] = ""
        if not rec["in_service"]:
            rec["in_service_kind"] = ""
        rec["tappable"], rec["tap_note"] = B.tap(g["kv"])
        rec["recommended_next_step"], rec["recommendation_reason"] = B.recommend(rec)
        rec["recommendation_reason"] = rec["recommendation_reason"].replace("ERCOT endorsement", "an SPP notice to construct")
        rec["priority_score"] = B.priority(rec)
        out.append(rec)
    return out


ITP_FILE = os.path.join(B.HERE, "sources", "spp-itp-2026.json")


def itp_lines():
    """SPP's 2026 ITP 765 kV Southern Stage lines (sources/spp-itp-2026.json, kept by hand from SPP's draft report).
    Not in the STEP list yet: they get a notice to construct only if SPP's board approves them (vote Nov 17, 2026).
    Until then they are proposed; once approved, set "approved": true and they become planned."""
    if not os.path.exists(ITP_FILE):
        return []
    src, places = json.load(open(ITP_FILE)), SppPlaces()
    out = []
    for p in src["projects"]:
        where = src.get("station_states", {})
        ends = [(places.find(n, p["kv"], where.get(n, list(HOME))) if n not in p["new_stations"] else None) or
                {"name": n, "county": "", "state": (where.get(n) or [""])[0], "confidence": "unknown",
                 "basis": ("New substation; SPP has not published its location" if n in p["new_stations"]
                           else "Not on public maps by this name (SPP gives no county)")}
                for n in p["ends"]]
        for i, e in enumerate(ends):
            near = next((o for o in ends if o is not e and o.get("lat") is not None), None)
            if e.get("lat") is None and near and e["name"] not in p["new_stations"]:
                ends[i] = places.find(e["name"], p["kv"], where.get(e["name"], list(HOME)), near) or e
        for i, e in enumerate(ends):   # named for a town (Viola, Kansas): place it at the town
            if e.get("lat") is None and e["name"] not in p["new_stations"]:
                ends[i] = places.town(e["name"], where.get(e["name"], list(HOME))) or e
        for e in ends:
            if e.get("lat") is not None and not e.get("county"):
                e["county"] = places.county_at(e)
        placed = [e for e in ends if e.get("lat") is not None]
        in_home = sorted({e["state"] for e in ends if e.get("state") in HOME}, key=list(HOME).index)   # placed or hinted
        if not in_home:
            continue
        if src.get("approved") and p["ntc_recommended"]:
            life, basis = "planned", "SPP board approved the 2026 ITP; notice to construct issued, route not set"
        elif p["ntc_recommended"]:
            life, basis = "proposed", f"SPP 2026 ITP: recommended for construction; SPP board vote {src['board_vote']}"
        else:
            life, basis = "proposed", "SPP 2026 ITP: deferred, not recommended for construction this cycle"
        new = [n for n in p["new_stations"]]
        desc = ("Part of SPP's 765 kV overlay in the 2026 Integrated Transmission Plan. " +
                (f"Includes a new {', '.join(new)} 765 kV substation. " if new else "") + src["status"])
        slug = re.sub(r"[^a-z0-9]+", "-", " ".join(p["ends"]).lower()).strip("-")
        rec = {"id": "sppitp26-" + slug, "ercot_project": "", "spp_project": "", "spp_status": "2026 ITP (" + ("recommended" if p["ntc_recommended"] else "deferred") + ")",
               "name": p["name"], "description": desc, "kv": p["kv"], "project_type": "new line", "upgrade_kind": "",
               "lifecycle": life, "lifecycle_basis": basis, "tpit_status": "", "utility": "not assigned yet",
               "from": ends[0]["name"], "to": ends[-1]["name"], "county_from": ends[0].get("county", ""), "county_to": ends[-1].get("county", ""),
               "miles_new": p["miles"], "miles_upgraded": 0, "transformer_mva": 0, "in_service": "", "in_service_kind": "",
               "construction_start": "", "capacity_mw": None, "purpose": "shared grid", "program": "SPP 2026 ITP (765 kV overlay)",
               "rpg": "", "tier": "", "ercot_board": "", "docket": "", "route_status": "end substations only", "card_id": "", "card_ids": [],
               "endpoints": ends, "market": "SPP",
               "state": ", ".join(in_home),
               "source": src["source"], "checked": "SPP 2026 ITP draft report (Sept 24, 2026); board approval Nov 17, 2026" if src.get("approved") else "SPP 2026 ITP draft report (Sept 24, 2026)"}
        rec["tappable"], rec["tap_note"] = B.tap(p["kv"])
        rec["recommended_next_step"], rec["recommendation_reason"] = B.recommend(rec)
        rec["recommendation_reason"] = rec["recommendation_reason"].replace("ERCOT endorsement", "SPP's board vote")
        rec["priority_score"] = B.priority(rec)
        out.append(rec)
    return out


if __name__ == "__main__":
    ls = spp_lines()
    print(len(ls), "SPP lines")
    print(Counter(x["state"] for x in ls), Counter(x["lifecycle"] for x in ls), Counter(x["project_type"] for x in ls), Counter(x["kv"] for x in ls))
    print(Counter(e["confidence"] for x in ls for e in x["endpoints"]))
    for x in sorted(ls, key=lambda x: -x["priority_score"])[:25]:
        print(x["id"], x["state"], x["kv"], x["lifecycle"], x["in_service"], "|", x["name"], "|", [(e["name"], e["confidence"], e.get("county")) for e in x["endpoints"]])
    print("unplaced:", [(x["name"], [e["name"] for e in x["endpoints"] if e.get("lat") is None]) for x in ls if any(e.get("lat") is None for e in x["endpoints"])][:40])
