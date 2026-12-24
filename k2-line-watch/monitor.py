#!/usr/bin/env python3
"""K2 line monitor: find new Texas transmission-line signals before routes are approved.

It checks three kinds of public sources, earliest signal first:

  Step 2  ERCOT Regional Planning Group (RPG) meeting documents
          (new project submissions, scopes and recommendations; names the end substations)
  Step 2  SPP planning documents (Texas Panhandle, South Plains, Northeast Texas, Oklahoma):
          a new STEP project list or ITP report adds or moves SPP lines
  Step 3  Utility project pages (Oncor, AEP Texas, LCRA, CPS Energy, CenterPoint)
          and AEP's Oklahoma page (PSO)
          (a new page usually means open houses with preliminary route links are coming)
  Step 3  Oncor's CCN Public Viewer map: a new study area goes up before the open houses,
          with the end stations, months before ERCOT's TPIT report lists the line
  Step 3+ Google News: open houses, 765 kV and route news (covers CenterPoint and local press)
  Step 4-5 PUCT Interchange: new electric cases asking to amend a
          Certificate of Convenience and Necessity (CCN) for a transmission line
  Step 5-6 Key new filings inside the route cases already in the feed
          (orders, approvals, settlements, route decisions, the utility's own filings)

Every signal gets a stable ID. Pass the IDs you have already seen (one per line)
with --seen and only new signals are reported. Standard library only, so it runs
on Python 3.9+ with nothing to install.

Examples:
  python3 monitor.py                         # print everything found right now
  python3 monitor.py --seen seen.txt         # only what is new since last time
  python3 monitor.py --seen seen.txt --json new.json --rows rows.json
"""

import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass

import k2filter

USER_AGENT = "Mozilla/5.0 (compatible; K2LineMonitor/1.0)"

PUCT_SEARCH = "https://interchange.puc.texas.gov/search/search/"
PUCT_DOCKET = ("https://interchange.puc.texas.gov/search/filings/?UtilityType=A&ControlNumber={cn}"
               "&ItemMatch=Equal&DocumentType=ALL&SortOrder=Ascending")

# Any recent RPG meeting page works as a starting point; the walker follows the
# links between meetings to reach the newest one.
RPG_SEED = "https://www.ercot.com/calendar/09222026-RPG-Meeting"

UTILITY_PAGES = [
    # (utility, list page, prefix every project page starts with)
    ("Oncor",
     "https://www.oncor.com/content/oncorwww/us/en/home/about-us/transmission-systems/"
     "current-transmission-line-projects.html",
     "https://www.oncor.com/content/oncorwww/us/en/home/about-us/transmission-systems/"
     "current-transmission-line-projects/"),
    ("AEP Texas",
     "https://aeptransmission.com/texas/",
     "https://aeptransmission.com/texas/"),
    ("LCRA TSC",
     "https://www.lcra.org/energy/electric-transmission/transmission-line-routing/",
     "https://www.lcra.org/energy/electric-transmission/transmission-line-routing/"),
    ("CPS Energy",
     "https://www.cpsenergy.com/en/about-us/new-infrastructure.html",
     "https://www.cpsenergy.com/content/corporate/en/about-us/new-infrastructure/"),
    ("CenterPoint",
     "https://www.centerpointenergy.com/en-us/our-services/electric-construction-projects",
     "https://www.centerpointenergy.com/en-us/our-services/electric-construction-projects/"),
    ("AEP Oklahoma (PSO)",
     "https://aeptransmission.com/oklahoma/",
     "https://aeptransmission.com/oklahoma/"),
]
# SPP's transmission planning page: the yearly STEP project list and ITP reports (Line Watch's SPP source).
SPP_PLANNING = "https://www.spp.org/engineering/transmission-planning/"
# More SPP planning pages that post ITP documents (fact sheets, portfolio summaries) between the yearly reports.
SPP_PAGES = [SPP_PLANNING, "https://www.spp.org/engineering/transmission-planning/integrated-transmission-planning/",
             "https://www.spp.org/engineering/consolidated-planning-process/"]
SPP_DOC_KEEP = re.compile(r"STEP|Transmission Expansion Plan|\bITP\b|Integrated Transmission|Project List|20[- ]Year Assessment Report|"
                          r"765|Portfolio|Notification to Construct|\bNTC\b|Consolidated Planning|\bCPP\b|Fact Sheet|Summit|Education", re.I)
SPP_DOC_SKIP = re.compile(r"Scope|Manual|Form|Template|Late Data", re.I)   # process documents, not projects
ONCOR_CCN = "https://services6.arcgis.com/4U8AckBJXzVfzxBF/arcgis/rest/services/CCN_Data_AGOL/FeatureServer"
ONCOR_CCN_MAP = "https://www.oncor.com/content/oncorwww/us/en/home/about-us/transmission-systems.html"
# Link text that says nothing about the project; the page's address names it instead.
GENERIC_LINK = ("learn more", "read more", "view project", "more info", "details")
# Utility pages that are not transmission lines (CPS lists gas mains, pole swaps and so on).
UTILITY_SKIP = ("gas main", "pole replacement", "cable replacement", "conversion program", "mall",
                "community", "streetlight")

# Google News searches for Texas line news. Results are kept only if the headline is about lines.
NEWS_QUERIES = [
    '765-kV Texas',
    '"transmission line" Texas "open house"',
    '"transmission line" Texas route landowners',
    '"345-kV" Texas',
    'CenterPoint transmission line',
    'ERCOT transmission project',
    '"transmission line" Oklahoma',
    '"345-kV" Oklahoma OR Panhandle',
    'SPP transmission line Texas Panhandle',
]
NEWS_KEEP = ("kv", "transmission line", "power line", "open house", "substation", "ccn", "ercot",
             "transmission project")

# Regional plans move many lines at once, often weeks before a board vote and before any utility page or
# filing (SPP's $23.7B 2026 ITP was reported Oct 19 and voted Nov 17). Searched nationwide; trade press included.
PLAN_QUERIES = [
    '"Integrated Transmission Plan" SPP',
    'SPP board transmission plan',
    'SPP "765-kV"',
    'MISO "Tranche" transmission',
    'MISO MTEP transmission projects approved',
    'PJM board transmission projects',
    'PJM "765-kV"',
    'CAISO "transmission plan"',
    'NYISO transmission project selected',
    'ISO-NE transmission plan',
    'WestConnect OR NorthernGrid OR SERTP transmission plan',
    '"765-kV" transmission',
    'transmission portfolio billion approved',
    'site:rtoinsider.com transmission plan',
    'site:utilitydive.com transmission line',
]
PLAN_KEEP = ("transmission plan", "transmission portfolio", "itp", "mtep", "rtep", "tranche", "765", "transmission projects",
             "transmission line", "transmission expansion", "backbone", "kv")
NEWS_HIGH = ("open house", "765", "route", "routing")

# Inside a watched route case, these filings matter. Everything else (letters, protests,
# motions to intervene or withdraw) is skipped.
DOCKET_HIGH = ("FINAL ORDER", "NOTICE OF APPROVAL", "PROPOSAL FOR DECISION", "SETTLEMENT", "STIPULATION",
               "APPROVED ROUTE", "ORDER APPROVING", "ROUTE ADOPTED", "ORDER ON REHEARING",
               "MOTION FOR REHEARING")
DOCKET_SKIP_TYPES = ("COM", "PC")
# A utility's own filing counts only if it is about the route or the project itself.
DOCKET_UTILITY_WORDS = ("ROUTE", "MAP", "ERRATA", "AMEND", "SUPPLEMENT", "TESTIMONY", "APPLICATION",
                        "LANDOWNER", "CONSTRUCTION")
# Routine paperwork that never matters for land, even from the utility or the PUC.
DOCKET_NOISE = ("REQUEST FOR INFORMATION", "RFI", "COUNSEL", "PROTECTIVE", "CERTIFICATE OF SERVICE",
                "MOTION TO WITHDRAW", "MOTION TO INTERVENE")
# Route cases watched even if they are older than the new-case window.
WATCH_DOCKETS = ("59475",)  # Bell County East to Big Hill 765 kV (LCRA TSC and Oncor)

KNOWN_UTILITIES = [
    ("CENTERPOINT", "CenterPoint"), ("CNP", "CenterPoint"), ("CEHE", "CenterPoint"),
    ("ONCOR", "Oncor"), ("AEPSC", "AEP"), ("AEP", "AEP Texas"), ("CPS", "CPS Energy"),
    ("LCRA", "LCRA TSC"), ("TNMP", "TNMP"), ("TEXAS-NEW MEXICO", "TNMP"),
    ("WETT", "WETT"), ("WIND ENERGY TRANSMISSION", "WETT"), ("STEC", "STEC"),
    ("SOUTH TEXAS ELECTRIC", "STEC"), ("BRAZOS", "Brazos Electric"), ("BEC", "Brazos Electric"),
    ("DME", "Denton Municipal"), ("DENTON", "Denton Municipal"), ("AUSTIN ENERGY", "Austin Energy"),
    ("EL PASO ELECTRIC", "El Paso Electric"), ("SOUTHWESTERN ELECTRIC POWER", "SWEPCO"),
    ("SOUTHWESTERN PUBLIC SERVICE", "SPS (Xcel)"), ("ENTERGY TEXAS", "Entergy Texas"), ("ENTERGY LOUISIANA", "Entergy Louisiana"), ("ENTERGY ARKANSAS", "Entergy Arkansas"), ("ENTERGY MISSISSIPPI", "Entergy Mississippi"), ("ENTERGY NEW ORLEANS", "Entergy New Orleans"),
    ("GSEC", "Golden Spread"), ("GOLDEN SPREAD", "Golden Spread"), ("SHARYLAND", "Sharyland"),
    ("CROSS TEXAS", "Cross Texas"), ("CTT", "Cross Texas"), ("LONESTAR", "Lone Star Transmission"),
    ("LPL", "Lubbock Power & Light"), ("LUBBOCK", "Lubbock Power & Light"),
    ("PEC", "Pedernales Electric"), ("PEDERNALES", "Pedernales Electric"), ("AEN", "Austin Energy"),
    ("RAYBURN", "Rayburn Electric"), ("BRYAN TEXAS", "BTU"), ("GARLAND", "Garland Power & Light"),
]

KV_RE = re.compile(r"(\d{2,3})(?:\s*/\s*(\d{2,3}))?\s*-?\s*kv\b", re.I)
RPG_ID_RE = re.compile(r"\b\d{2}RPG\d{3}\b", re.I)
MEETING_RE = re.compile(r"https://www\.ercot\.com/calendar/(\d{2})(\d{2})(\d{4})-RPG-Meeting")
RPG_SKIP = ("agenda", "minutes", "miscellaneous", "financial assumptions", "antitrust",
            "meeting notes", "announcement", "batch zero", "batch-zero", "resiliency assessment")
RPG_KEEP = ("kv", "transmission", "line", "substation", "rpg", "reliability", "upgrade",
            "improvement", "project")


@dataclass
class Signal:
    id: str
    step: str
    source: str
    utility: str
    voltage_kv: str
    title: str
    source_date: str
    url: str
    priority: str = ""
    note: str = ""


def fetch(url, timeout=45, retries=2):
    """Download a page as text, retrying briefly on network errors."""
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            last = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("could not fetch %s: %s" % (url, last))


def short_id(prefix, url):
    """Stable short ID for a URL, so the Monitor Feed stays compact."""
    key = url.lower().rstrip("/")
    return "%s:%s" % (prefix, hashlib.sha1(key.encode("utf-8")).hexdigest()[:10])


def clean(fragment):
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("_", " ")
    return " ".join(text.split())


def priority(kv, title):
    """High: 345 kV and up. Low: rebuilds, small lines and routine status updates. Else Medium."""
    t = title.lower()
    top = max([int(v) for v in kv.split("/") if v] or [0])
    if any(w in t for w in ("status update", "statusupdate", "rebuild", "retermination", "replacement")):
        return "Low"
    if top >= 345 or "765" in t:
        return "High"
    if 0 < top < 100:
        return "Low"
    return "Medium"


def anchors(page_html):
    for href, inner in re.findall(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.S | re.I):
        yield html.unescape(href), clean(inner)


def voltage(text):
    found = []
    for a, b in KV_RE.findall(text):
        for v in (a, b):
            if v and v not in found:
                found.append(v)
    found.sort(key=int, reverse=True)
    return "/".join(found)


def guess_utility(text):
    upper = text.upper()
    names = []
    for key, name in KNOWN_UTILITIES:
        if re.search(r"(?<![A-Z])" + re.escape(key) + r"(?![A-Z])", upper) and name not in names:
            names.append(name)
    return ", ".join(names)


# ---------------------------------------------------------------- PUCT (steps 4-5)

def is_transmission_case(description):
    d = description.upper()
    if "CERTIFICATE OF CONVENIENCE" not in d:
        return False
    # Battery or plant purchases also amend CCNs but name no line voltage.
    return bool(KV_RE.search(d)) or "TRANSMISSION LINE" in d


def parse_puct_dockets(page_html):
    """Rows of the PUCT docket list: control number, item, filing party, description."""
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, re.S | re.I):
        cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        if len(cells) >= 4 and cells[0].isdigit():
            rows.append({"control": cells[0], "party": cells[2], "description": cells[3]})
    return rows


def puct_signals(days, today):
    signals = []
    start = today - dt.timedelta(days=days)
    # Query in two-week windows so a busy month never hits a page limit.
    window_start = start
    while window_start <= today:
        window_end = min(window_start + dt.timedelta(days=13), today)
        query = urllib.parse.urlencode({
            "UtilityType": "E", "ItemMatch": "Equal", "ItemNumber": "1", "DocumentType": "ALL",
            "DateFiledFrom": window_start.isoformat(), "DateFiledTo": window_end.isoformat(),
        })
        for row in parse_puct_dockets(fetch(PUCT_SEARCH + "?" + query)):
            if not is_transmission_case(row["description"]):
                continue
            signals.append(Signal(
                id="puct:%s" % row["control"],
                step="4-5 PUCT route case opened",
                source="PUCT Docket %s" % row["control"],
                utility=guess_utility(row["party"] + " " + row["description"]) or row["party"].title(),
                voltage_kv=voltage(row["description"]),
                title=row["description"].title(),
                source_date="filed %s to %s" % (window_start.isoformat(), window_end.isoformat()),
                url=PUCT_DOCKET.format(cn=row["control"]),
            ))
        window_start = window_end + dt.timedelta(days=1)
    return signals


# ---------------------------------------------------------------- ERCOT RPG (step 2)

def meeting_date(url):
    m = MEETING_RE.match(url)
    if not m:
        return None
    month, day, year = (int(x) for x in m.groups())
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_rpg_page(page_html):
    """Return (links to other RPG meetings, documents posted for this meeting)."""
    meetings, docs = set(), []
    for href, text in anchors(page_html):
        if MEETING_RE.match(href):
            meetings.add(MEETING_RE.match(href).group(0))
        elif "/files/docs/" in href:
            url = urllib.parse.urljoin("https://www.ercot.com/", href)
            docs.append((text, url))
    return meetings, docs


def is_relevant_rpg_doc(title):
    t = title.lower()
    if any(word in t for word in RPG_SKIP):
        return False
    return any(word in t for word in RPG_KEEP)


def rpg_signals(today, seed=RPG_SEED, max_pages=8, lookback_days=120):
    """Walk RPG meeting pages from the seed toward the newest, newest first."""
    signals, fetched, known = [], set(), {seed}
    oldest = today - dt.timedelta(days=lookback_days)
    while len(fetched) < max_pages:
        candidates = sorted(
            (u for u in known - fetched
             if meeting_date(u) and oldest <= meeting_date(u) <= today + dt.timedelta(days=45)),
            key=meeting_date, reverse=True)
        if not candidates:
            break
        url = candidates[0]
        fetched.add(url)
        try:
            meetings, docs = parse_rpg_page(fetch(url))
        except RuntimeError:
            continue
        known |= meetings
        held = meeting_date(url)
        for title, doc_url in docs:
            if not is_relevant_rpg_doc(title):
                continue
            ids = sorted(set(x.upper() for x in RPG_ID_RE.findall(title + " " + doc_url)))
            signals.append(Signal(
                id=short_id("rpg", doc_url),
                step="2 ERCOT planning review",
                source="ERCOT RPG meeting %s%s" % (held.isoformat(), (" (" + ", ".join(ids) + ")") if ids else ""),
                utility=guess_utility(title),
                voltage_kv=voltage(title),
                title=re.sub(r"^\d+\.\s*", "", title),
                source_date=held.isoformat(),
                url=doc_url,
            ))
        time.sleep(1)
    if not fetched:
        raise RuntimeError("no RPG meeting page could be read; update RPG_SEED to a recent meeting")
    return signals


# ---------------------------------------------------------------- utility pages (step 3)

def parse_utility_projects(page_html, page_url, prefix):
    """Project links that sit exactly one level below the utility's project-list prefix."""
    projects, seen = [], set()
    pre = prefix.lower()
    for href, text in anchors(page_html):
        url = urllib.parse.urljoin(page_url, href).split("#")[0].split("?")[0]
        low = url.lower()
        if not low.startswith(pre):
            continue
        rest = low[len(pre):].strip("/")
        if not rest or "/" in rest or rest.endswith((".pdf", ".php")) or not text:
            continue
        key = low.rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        if text.strip().lower() in GENERIC_LINK:
            text = rest.replace("-", " ").title()
        projects.append((text, url))
    return projects


def spp_signals(today):
    """One signal per SPP planning document posted this year or last (STEP project list, ITP report)."""
    page = ""
    for url in SPP_PAGES:
        try:
            page += fetch(url)
        except RuntimeError:
            if url == SPP_PLANNING:
                raise
    signals, done = [], set()
    for href, text in re.findall(r'<a[^>]*href="(/documents/\d+/[^"]+)"[^>]*>([^<]*)', page, re.I):
        doc = re.search(r"/documents/(\d+)/", href, re.I).group(1)
        title = clean(text) or urllib.parse.unquote(href.rsplit("/", 1)[-1])
        years = [int(y) for y in re.findall(r"\b(20\d\d)\b", title + " " + href)]
        if doc in done or not SPP_DOC_KEEP.search(title + " " + href) or SPP_DOC_SKIP.search(title) or not years or max(years) < today.year - 1:
            continue
        done.add(doc)
        signals.append(Signal(
            id="spp:%s" % doc,
            step="2 SPP planning document",
            source="SPP transmission planning",
            utility="SPP",
            voltage_kv="",
            title=title,
            source_date="",
            url=urllib.parse.urljoin("https://www.spp.org/", urllib.parse.quote(href, safe="/%&()")),
        ))
    return signals


def utility_signals():
    signals, errors = [], []
    for utility, page, prefix in UTILITY_PAGES:
        try:
            projects = parse_utility_projects(fetch(page), page, prefix)
        except RuntimeError as err:
            errors.append("%s: %s" % (utility, err))
            continue
        if not projects:
            errors.append("%s: page loaded but no project links matched; the site layout may have changed" % utility)
        for title, url in projects:
            if any(word in title.lower() for word in UTILITY_SKIP):
                continue
            signals.append(Signal(
                id=short_id("util", url),
                step="3 utility project page (open houses)",
                source="%s project list" % utility,
                utility=utility,
                voltage_kv=voltage(title),
                title=title,
                source_date="",
                url=url,
            ))
    return signals, errors


def oncor_ccn_signals():
    """One signal per project on Oncor's CCN Public Viewer, keyed by Oncor's project id. A study area appears
    before the open houses; 'Filed' means the route case is at the PUC."""
    q = urllib.parse.urlencode({"where": "1=1", "outFields": "*", "returnGeometry": "false", "f": "json"})
    areas = json.loads(fetch("%s/0/query?%s" % (ONCOR_CCN, q)))
    ends = json.loads(fetch("%s/3/query?%s" % (ONCOR_CCN, q)))
    if "error" in areas or "error" in ends:
        raise RuntimeError("Oncor CCN viewer query failed")
    kv, stations = {}, {}
    for f in ends.get("features", []):
        a = f["attributes"]
        kv[a["project_id"]] = re.sub(r"\D", "", a.get("project_voltage") or "")
        stations.setdefault(a["project_id"], []).append(" ".join((a.get("name") or "").split()))
    signals, done = [], set()
    for f in areas.get("features", []):
        a = f["attributes"]
        pid, status = a["project_id"], a.get("status") or ""
        if pid is None:   # a new study area Oncor hasn't numbered yet: key it by its map object so each one alerts once
            pid = "area%s" % a.get("OBJECTID")
        if pid in done:
            continue
        done.add(pid)
        name = " ".join((a.get("name") or "").split()) or " - ".join(stations.get(pid, [])) or "project %s" % pid
        filed = status.lower() == "filed"
        signals.append(Signal(
            id="oncorccn:%s%s" % (pid, ":filed" if filed else ""),
            step="5 route case filed (Oncor CCN viewer)" if filed else "3 Oncor CCN viewer study area (before open houses)",
            source="Oncor CCN Public Viewer",
            utility="Oncor",
            voltage_kv=kv.get(pid, ""),
            title="%s (%s kV, %s)" % (name, kv.get(pid, "?"), "route filed at the PUC" if filed else "study area / open houses")
                  + ("; stations: " + ", ".join(dict.fromkeys(stations[pid])) if stations.get(pid) else ""),
            source_date="",
            url=ONCOR_CCN_MAP,
        ))
    return signals


# ---------------------------------------------------------------- watched route cases (steps 5-6)

def parse_puct_filings(page_html):
    """Rows of one docket's filing list: item, date, party, type, description."""
    rows = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, re.S | re.I):
        cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S | re.I)]
        if len(cells) >= 5 and cells[0].isdigit():
            rows.append({"item": cells[0], "date": cells[1], "party": cells[2], "type": cells[3].strip(),
                         "description": cells[4]})
    return rows


def classify_filing(row):
    """'High', 'Medium' or None (skip) for one filing inside a watched route case."""
    if row["type"] in DOCKET_SKIP_TYPES:
        return None
    desc = row["description"].upper()
    party = row["party"].upper()
    if any(word in desc for word in DOCKET_HIGH):
        return "High"
    if any(word in desc for word in DOCKET_NOISE):
        return None
    if party.startswith("PUC") and "PRELIMINARY ORDER" in desc:
        return "Medium"
    if guess_utility(party) and row["type"] != "LTRS" and any(word in desc for word in DOCKET_UTILITY_WORDS):
        return "Medium"
    return None


def docket_signals(controls, days, today):
    signals, errors = [], []
    start = today - dt.timedelta(days=days)
    for control in sorted(controls):
        query = urllib.parse.urlencode({
            "UtilityType": "A", "ControlNumber": control, "ItemMatch": "Equal", "DocumentType": "ALL",
            "DateFiledFrom": start.isoformat(), "DateFiledTo": today.isoformat(),
        })
        try:
            rows = parse_puct_filings(fetch(PUCT_SEARCH + "?" + query))
        except RuntimeError as err:
            errors.append("PUCT docket %s: %s" % (control, err))
            continue
        for row in rows:
            if row["item"] == "1":  # the case opening itself is already reported as a new case
                continue
            level = classify_filing(row)
            if not level:
                continue
            signals.append(Signal(
                id="puct:%s:%s" % (control, row["item"]),
                step="5-6 filing in a watched route case",
                source="PUCT Docket %s item %s" % (control, row["item"]),
                utility=guess_utility(row["party"]) or row["party"].title(),
                voltage_kv="",
                title=row["description"],
                source_date=row["date"],
                url=PUCT_DOCKET.format(cn=control),
                priority=level,
            ))
        time.sleep(0.5)
    return signals, errors


# ---------------------------------------------------------------- news (step 3+)

def parse_news(xml_text):
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        # Some WordPress feeds put raw HTML in <content:encoded> and break strict XML. Fall back to reading
        # each <item>'s title, link and date with a regex so one bad post doesn't hide the whole feed.
        def tag(block, name):
            m = re.search(r"<%s[^>]*>(.*?)</%s>" % (name, name), block, re.S)
            text = m.group(1).strip() if m else ""
            text = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", text, flags=re.S)
            return html.unescape(text)
        for block in re.findall(r"<item\b.*?</item>", xml_text, re.S):
            items.append({"title": tag(block, "title"), "link": tag(block, "link"),
                          "date": tag(block, "pubDate"), "source": tag(block, "source")})
        if not items:
            raise
        return items
    for item in root.iter("item"):
        items.append({"title": item.findtext("title") or "", "link": item.findtext("link") or "",
                      "date": item.findtext("pubDate") or "", "source": item.findtext("source") or ""})
    return items


def plan_news_signals(days, today):
    """Regional transmission plans and big portfolios across the U.S., from news and the trade press."""
    signals = []
    for query in PLAN_QUERIES:
        url = ("https://news.google.com/rss/search?" +
               urllib.parse.urlencode({"q": "%s when:%dd" % (query, days), "hl": "en-US", "gl": "US",
                                       "ceid": "US:en"}))
        for item in parse_news(fetch(url)):
            title = item["title"]
            low = title.lower()
            if not any(word in low for word in PLAN_KEEP):
                continue
            if NON_US_RE.search(title.rpartition(" - ")[0] or title):   # headline only, not the paper's name
                continue
            signals.append(Signal(
                id=short_id("news", re.sub(r"\s+-\s+[^-]+$", "", low)),   # same id as the local news feed: one alert per story
                step="2+ regional plan news",
                source="News: %s" % (item["source"] or "Google News"),
                utility=guess_utility(title),
                voltage_kv=voltage(title),
                title=title,
                source_date=item["date"][:16],
                url=item["link"],
            ))
        time.sleep(0.5)
    return signals


def news_signals(days, today):
    signals = []
    for query in NEWS_QUERIES:
        url = ("https://news.google.com/rss/search?" +
               urllib.parse.urlencode({"q": "%s when:%dd" % (query, days), "hl": "en-US", "gl": "US",
                                       "ceid": "US:en"}))
        for item in parse_news(fetch(url)):
            title = item["title"]
            low = title.lower()
            if not any(word in low for word in NEWS_KEEP):
                continue
            if NON_US_RE.search(title.rpartition(" - ")[0] or title):
                continue
            signals.append(Signal(
                id=short_id("news", re.sub(r"\s+-\s+[^-]+$", "", low)),
                step="3+ news (open houses, routes)",
                source="News: %s" % (item["source"] or "Google News"),
                utility=guess_utility(title),
                voltage_kv=voltage(title),
                title=title,
                source_date=item["date"][:16],
                url=item["link"],
                priority="High" if any(word in low for word in NEWS_HIGH) else "Medium",
            ))
        time.sleep(0.5)
    return signals


# Capacity opening up (John, Nov 30, 2026): when a big electricity user or a power plant shuts down, the substation
# and lines that fed it can have room for a new project. News about Texas closures, and new WARN notices.
CLOSURE_QUERIES = [
    'Texas plant closing',
    'Texas refinery closing OR shutdown',
    'Texas mill OR smelter closure',
    'Texas factory closing layoffs',
    'Texas "data center" canceled OR scrapped OR paused',
    'Texas power plant retire OR retirement OR mothball',
    'ERCOT "suspension of operations"',
]
CLOSE_RE = re.compile(r"\b(closing|closes|closed|closure|shut|shuts|shutting|shutdown|shuttered|idle[sd]?|idling|"
                      r"retir\w*|mothball\w*|demoli\w*|halt\w*|cancel\w*|scrap\w*|wind(ing)? down|layoffs?|"
                      r"lay(ing)? off|ceas\w*|paus\w*|suspension)\b", re.I)
CLOSE_NOT = re.compile(r"close to|closing\b.{0,40}\bgap|closing in on|close the gap|closing arguments|closing date|"
                       # meetings "behind closed doors" and home-sale closings are not plants shutting
                       r"closed[- ]doors?|before closing|day of closing|at closing\b|"
                       # a closure set for 2030 or later is too far off to act on now
                       r"\b20[3-9]\d\s+(closure|retirement|shutdown)|\b(clos\w*|retir\w*|shut\w*)\b.{0,40}\b(by|in)\s+20[3-9]\d|"
                       r"\bclos(es|ed|ing)\b.{0,40}\b(deal|purchase|acquisition|sale|merger|financing|transaction|v?ppa|power purchase|offtake|loan|funding)|"
                       r"\b(deal|purchase|acquisition|sale|merger|financing|transaction|v?ppa|offtake|loan)s?\b.{0,40}\bclos(es|ed|ing)\b", re.I)
FOREIGN_RE = re.compile(r"\b(german[y]?|europe(an)?|uk|britain|british|canada|canadian|mexic(o|an)|china|chinese|"
                        r"japan(ese)?|india|australia(n)?)\b", re.I)
# Plan and route news is searched nationwide, so stories from other countries get in ("Waaree arm wins 400 kV and
# 765 kV transmission line contracts", Dec 24, 2026). Line Watch is U.S. only: 400 kV is not a U.S. voltage, and
# these are Indian grid firms and money words.
NON_US_RE = re.compile(FOREIGN_RE.pattern + r"|\b400[- ]?kv\b|\b(waaree|vikran|adani|power ?grid corp\w*|pgcil|"
                       r"sterlite|kec international|kalpataru|tata power|ntpc|crore|lakh)\b", re.I)


SITE_WORDS = ("plant", "refinery", "mill", "smelter", "factory", "facility", "data center", "power station", "coal",
              "steel", "chemical", "manufactur", "generat", "site")
TX_WORDS = ("texas", "ercot", "houston", "dallas", "fort worth", "san antonio", "austin", "el paso", "corpus christi",
            "beaumont", "port arthur", "baytown", "pasadena", "deer park", "freeport", "odessa", "midland", "amarillo",
            "lubbock", "waco", "tyler", "longview", "abilene", "laredo", "brownsville", "texarkana", "sherman",
            "temple", "victoria", "lufkin", "permian", "panhandle", "orange, tx", "texas city", "bryan", "killeen")


def closure_news_signals(days, today):
    """Texas plants, refineries, mills, data centers and power plants closing, idling or cancelled."""
    signals = []
    for query in CLOSURE_QUERIES:
        url = ("https://news.google.com/rss/search?" +
               urllib.parse.urlencode({"q": "%s when:%dd" % (query, days), "hl": "en-US", "gl": "US",
                                       "ceid": "US:en"}))
        for item in parse_news(fetch(url)):
            title = item["title"]
            # Match on the headline only: a Texas paper's name (" - The Lufkin Daily News") is not a Texas site.
            low = title.rpartition(" - ")[0].lower() or title.lower()
            if FOREIGN_RE.search(low):
                continue
            if not (CLOSE_RE.search(title) and not CLOSE_NOT.search(title) and any(w in low for w in SITE_WORDS)
                    and any(w in low for w in TX_WORDS)):
                continue
            signals.append(Signal(
                id=short_id("news", re.sub(r"\s+-\s+[^-]+$", "", low)),
                step="cap closure news",
                source="News: %s" % (item["source"] or "Google News"),
                utility="",
                voltage_kv="",
                title=title,
                source_date=item["date"][:16],
                url=item["link"],
            ))
        time.sleep(0.5)
    return signals


TWC_WARN_PAGE = "https://www.twc.texas.gov/data-reports/warn-notice"
TWC_WARN_FILE = "https://www.twc.texas.gov/sites/default/files/oei/docs/warn-act-listings-%d-twc.xlsx"
# Same rules as data/build_load_loss.py: large sites that use a lot of power, not contractors or offices.
WARN_HEAVY = re.compile(
    r"manufactur|\bmfg\b|\bplant\b|\bmills?\b|refin|steel|metal|chemical|plastic|foundry|semiconductor|wafer|\bfab\b|"
    r"cement|paper|packag|glass|assembly|factory|processing|\bfoods?\b|poultry|beef|pork|meat|bakery|baking|brewing|"
    r"bottling|data cent|smelt|alumin|\btire|forg(e|ing)|elastomer|nylon|LNG|petro|polymer|resin|textile|furniture|"
    r"cold storage|\bice\b", re.I)
WARN_NOT_LOAD = re.compile(
    r"zachry|s&b plant|turner industries|\bABM\b|whole food|sunbelt|pharmaceutical|morning news|school bus|"
    r"compass group|fresh & ready|plant services|staffing|nuclear power plant|power plant|university|hospital|"
    r"rentals?\b|\bbank\b|insurance|office|corporate|\bservices?\b|education|church|\bmail\b|mission technologies", re.I)
WARN_BIG = re.compile(r"refin|steel|chemical|\bmills?\b|smelt|alumin|glass|paper|data cent|semiconductor|wafer|LNG|petro", re.I)
WARN_MIN_JOBS = 50


def read_xlsx(data):
    """First sheet of an .xlsx file as rows of cell values (standard library only)."""
    import io
    import zipfile
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    rows = []
    for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % ns["m"]):
        vals = {}
        for c in row.findall("m:c", ns):
            ref = re.match(r"([A-Z]+)", c.get("r", "A")).group(1)
            col = 0
            for ch in ref:
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", ns)
            if c.get("t") == "inlineStr":
                text = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
            elif v is None:
                text = None
            elif c.get("t") == "s":
                text = shared[int(v.text)]
            else:
                text = v.text
            vals[col - 1] = text
        rows.append([vals.get(i) for i in range(max(vals) + 1)] if vals else [])
    return rows


def excel_date(v):
    try:
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(float(v)))
    except (TypeError, ValueError):
        try:
            return dt.date.fromisoformat(str(v)[:10])
        except ValueError:
            return None


def warn_signals(days, today):
    """New Texas WARN notices (closures and mass layoffs) at large plants, mills and refineries."""
    since = today - dt.timedelta(days=days)
    req = urllib.request.Request(TWC_WARN_FILE % today.year, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
        raise RuntimeError("could not fetch the TWC WARN list: %s" % err)
    rows = read_xlsx(data)
    head = [str(h or "").strip().upper() for h in rows[0]]
    col = {h: i for i, h in enumerate(head)}
    signals = []
    for r in rows[1:]:
        get = lambda k: r[col[k]] if k in col and col[k] < len(r) else None
        site, city = (get("JOB_SITE_NAME") or "").strip(), (get("CITY_NAME") or "").strip().title()
        notice = excel_date(get("NOTICE_DATE"))
        try:
            jobs = int(float(get("TOTAL_LAYOFF_NUMBER") or 0))
        except ValueError:
            jobs = 0
        if not site or not notice or notice < since or jobs < WARN_MIN_JOBS:
            continue
        if not WARN_HEAVY.search(site) or WARN_NOT_LOAD.search(site):
            continue
        last = excel_date(get("LAYOFF_DATE"))
        county = (get("COUNTY_NAME") or "").strip().title()
        title = "%s, %s (%s County): %d jobs%s" % (site, city, county, jobs,
                                                   ", last day %s" % last.isoformat() if last else "")
        signals.append(Signal(
            id="warn:" + hashlib.sha1(("%s|%s|%s" % (site.lower(), city.lower(), notice)).encode()).hexdigest()[:10],
            step="warn WARN notice",
            source="Texas Workforce Commission WARN notices",
            utility="",
            voltage_kv="",
            title=title,
            source_date=notice.isoformat(),
            url=TWC_WARN_PAGE,
            priority="High" if (jobs >= 150 or WARN_BIG.search(site)) else "Medium",
        ))
    return signals


# Trade press feeds (third sweep, Nov 17, 2026): construction starts, energizations and contract awards
# for named lines and substations anywhere in the U.S.
TRADE_FEEDS = [
    ("T&D World: overhead transmission",
     "https://www.tdworld.com/__rss/website-scheduled-content.xml?input=%7B%22sectionAlias%22%3A%22overhead-transmission%22%7D"),
    ("T&D World: substations",
     "https://www.tdworld.com/__rss/website-scheduled-content.xml?input=%7B%22sectionAlias%22%3A%22substations%22%7D"),
    ("MYR Group (Sturgeon, Harlan, Great Southwestern, High Country)", "https://myrgroup.com/feed/"),
]


def trade_feed_signals(days, today):
    """New items from transmission trade-press and contractor feeds, kept if they are about lines or substations."""
    signals, errors = [], []
    since = today - dt.timedelta(days=days)
    for name, url in TRADE_FEEDS:
        try:
            items = parse_news(fetch(url))
        except (RuntimeError, ET.ParseError) as err:
            errors.append("%s: %s" % (name, err))
            continue
        for item in items:
            title = clean(item["title"])
            low = title.lower()
            try:
                when = email.utils.parsedate_to_datetime(item["date"]).date()
            except (TypeError, ValueError):
                when = today
            if when < since or not any(word in low for word in NEWS_KEEP):
                continue
            signals.append(Signal(
                id=short_id("news", re.sub(r"\s+-\s+[^-]+$", "", low)),   # one alert per story across feeds
                step="3+ news (open houses, routes)",
                source="Trade press: %s" % name,
                utility=guess_utility(title),
                voltage_kv=voltage(title),
                title=title,
                source_date=when.isoformat(),
                url=item["link"],
                priority="High" if any(word in low for word in NEWS_HIGH) else "Medium",
            ))
    return signals, errors


# U.S. Army Corps of Engineers permit records (public ORM data, every district): a permit, levee-crossing request
# or wetland determination for a named line or substation means its route or site is settled enough to permit.
CORPS_API = "https://permits.ops.usace.army.mil/orm-public-api/permits/search"
CORPS_TERMS = ("kV", "transmission line", "substation", "switching station", "switchyard")   # one query each: the site refuses brackets
CORPS_KEEP = re.compile(r"\b\d{2,3}\s*-?\s*kV\b|transmission line|substation|switching station|switchyard", re.I)
CORPS_SKIP = re.compile(r"vegetation|maintenance|fiber|\bgas\b|pipeline|telecom|distribution|\bOPGW\b|\bwater\b|sewer|"
                        r"Transmission Services|cable replacement|emergency", re.I)
CORPS_KINDS = {"issued": "permit issued", "pending": "permit application pending",
               "wrda": "permit review paid for by the applicant (WRDA Section 214)",
               "s408": "request to cross or alter a Corps levee or waterway (Section 408)",
               "jds": "wetland determination for the site", "nepa_ea": "environmental assessment",
               "nepa_eis": "environmental impact statement"}


def corps_signals(today, lookback_days=60):
    """Army Corps permit records dated in the last two months that name a line or substation."""
    start = (today - dt.timedelta(days=lookback_days)).strftime("%Y%m%d")
    features = []
    for term in CORPS_TERMS:
        query = "%s AND vdate:[%s TO %s]" % (term, start, today.strftime("%Y%m%d"))
        data = json.loads(fetch(CORPS_API + "?" + urllib.parse.urlencode({"da": "true", "max": "1000", "q": query},
                                                                         quote_via=urllib.parse.quote)))
        features += data.get("results", {}).get("features", [])
        time.sleep(0.5)
    signals = []
    for feature in features:
        rec = feature.get("properties", {})
        title = clean(rec.get("requestName") or rec.get("projectName") or rec.get("locationName") or "")
        ident = rec.get("identifier") or rec.get("daNumber") or rec.get("requestId")
        if not ident or not CORPS_KEEP.search(title) or CORPS_SKIP.search(title):
            continue
        vdate = str(rec.get("vdate") or "")
        lon, lat = (feature.get("geometry") or {}).get("coordinates") or (None, None)
        signals.append(Signal(
            id="usace:%s" % ident,
            step="4p Army Corps permit",
            source="Army Corps permits (%s)" % (rec.get("district") or rec.get("org") or "district"),
            utility=guess_utility(title),
            voltage_kv=voltage(title),
            title=title,
            source_date="%s-%s-%s" % (vdate[:4], vdate[4:6], vdate[6:8]) if len(vdate) == 8 else "",
            url=CORPS_API + "?" + urllib.parse.urlencode({"da": "true", "q": ident}),
            note="%s%s" % (CORPS_KINDS.get(rec.get("vtype"), rec.get("vtype") or ""),
                           "; at %.5f, %.5f" % (lat, lon) if lat is not None and lon is not None else ""),
        ))
    return signals


# ---------------------------------------------------------------- reading project pages

# Only phrases that say THIS line is finished ("energized" alone also appears in history and plans).
DONE_WORDS = ("complete and energized", "has been energized", "was energized", "is energized",
              "is now energized", "placed in service", "project is complete", "construction is complete",
              "construction was completed", "now in service", "project has been completed")


def enrich_project_page(sig):
    """Open a utility project page to read its voltage and whether it is already built."""
    try:
        text = clean(fetch(sig.url, timeout=30, retries=1)).lower()
    except RuntimeError:
        return
    if not sig.voltage_kv:
        sig.voltage_kv = voltage(text)
    if any(word in text for word in DONE_WORDS):
        sig.note = "completed"


# ---------------------------------------------------------------- main

SHEET_HEADER = ["Found", "Importance", "What happened", "Project", "Utility", "kV", "Where",
                "What this kind of signal means",
                "Why K2 cares", "What to do next", "Link", "ID", "Status"]


def to_row(sig, k2, found, status):
    """One row for the K2 Watch tab. The ID is column L; the leading apostrophe keeps kV as text."""
    kv_text = sig.voltage_kv or k2.get("kv", "")
    kv = ("'" + kv_text) if kv_text else ""
    return [found, k2["importance"], k2["what_happened"], k2["project"], sig.utility, kv, k2["where"],
            k2["stage"], k2["why_k2"], k2["next_step"], sig.url, sig.id, status]


def to_record(sig, k2, found, status):
    """The same signal as a database record for the K2 Line Watch page."""
    rec = asdict(sig)
    rec.update(k2)
    rec.update({"found": found, "status": status})
    return rec


def run(args):
    today = dt.date.today() if not args.today else dt.date.fromisoformat(args.today)
    seen = set()
    if args.seen:
        try:
            with open(args.seen, encoding="utf-8") as fh:
                seen = {line.strip() for line in fh if line.strip()}
        except FileNotFoundError:
            pass

    signals, errors = [], []
    sources = {"puct", "rpg", "spp", "util", "news", "dockets", "permits", "cap"} if args.only == "all" else {args.only}
    if "puct" in sources:
        try:
            signals += puct_signals(args.puct_days, today)
        except RuntimeError as err:
            errors.append("PUCT: %s" % err)
    if "rpg" in sources:
        try:
            signals += rpg_signals(today, seed=args.rpg_seed)
        except RuntimeError as err:
            errors.append("ERCOT RPG: %s" % err)
    if "spp" in sources:
        try:
            signals += spp_signals(today)
        except RuntimeError as err:
            errors.append("SPP planning: %s" % err)
    if "util" in sources:
        util, util_errors = utility_signals()
        signals += util
        errors += util_errors
        try:
            signals += oncor_ccn_signals()
        except (RuntimeError, ValueError) as err:
            errors.append("Oncor CCN viewer: %s" % err)
    if "news" in sources:
        try:
            signals += news_signals(args.news_days, today)
        except (RuntimeError, ET.ParseError) as err:
            errors.append("News: %s" % err)
        try:
            signals += plan_news_signals(args.news_days, today)
        except (RuntimeError, ET.ParseError) as err:
            errors.append("Regional plan news: %s" % err)
        trade, trade_errors = trade_feed_signals(max(args.news_days, 7), today)
        signals += trade
        errors += trade_errors
    if "cap" in sources:
        try:
            signals += closure_news_signals(args.news_days, today)
        except (RuntimeError, ET.ParseError) as err:
            errors.append("Closure news: %s" % err)
        try:
            signals += warn_signals(max(args.news_days, 14), today)
        except (RuntimeError, ET.ParseError, KeyError, IndexError, ValueError) as err:
            errors.append("TWC WARN notices: %s" % err)
    if "permits" in sources:
        try:
            signals += corps_signals(today)
        except (RuntimeError, ValueError) as err:
            errors.append("Army Corps permits: %s" % err)
    if "dockets" in sources:
        # Watch every route case already in the feed, the ones found today, and the fixed list.
        controls = set(WATCH_DOCKETS) | set(args.watch or [])
        controls |= {i.split(":")[1] for i in seen if re.fullmatch(r"puct:\d+", i)}
        controls |= {s.id.split(":")[1] for s in signals if re.fullmatch(r"puct:\d+", s.id)}
        dockets, docket_errors = docket_signals(controls, args.watch_days, today)
        signals += dockets
        errors += docket_errors

    unique, ids = [], set()
    for sig in signals:
        if sig.id not in ids:
            ids.add(sig.id)
            if not sig.priority:
                sig.priority = priority(sig.voltage_kv, sig.title)
            unique.append(sig)
    order = {"High": 0, "Medium": 1, "Low": 2}
    unique.sort(key=lambda s: (order[s.priority], s.step))
    new = [s for s in unique if s.id not in seen]

    # Utility project pages rarely put the voltage in the title: read the page itself.
    for sig in new:
        if sig.step.startswith("3 ") and sig.id.startswith("util:"):
            enrich_project_page(sig)
            time.sleep(0.3)

    # Keep only what K2 cares about, explained in plain English (unless --all).
    kept, filing_keys = [], set()
    for sig in new:
        if sig.step.startswith("5-6"):
            # A filing split into parts ("- PART 2") is one event: keep the first part only.
            key = (sig.source.split(" item")[0], re.sub(r"\s*-\s*PART\s*\d+$", "", sig.title.upper()))
            if key in filing_keys:
                sig.note = "duplicate part"
            filing_keys.add(key)
    for sig in new:
        if sig.note == "duplicate part":
            continue
        k2 = k2filter.explain(asdict(sig))
        if k2 is None and not args.all:
            continue
        kept.append((sig, k2 or {"importance": sig.priority, "what_happened": sig.title, "project": "",
                                 "where": "", "stage": sig.step, "why_k2": "", "next_step": ""}))
    dropped = len(new) - len(kept)
    kept.sort(key=lambda pair: (pair[1]["importance"] != "High", pair[0].step))
    new = [sig for sig, _ in kept]

    status = "Known at start" if args.baseline else "New"
    found = today.isoformat()
    rows = [to_row(sig, k2, found, status) for sig, k2 in kept]
    records = [to_record(sig, k2, found, status) for sig, k2 in kept]
    report = {"checked": found, "total_found": len(unique), "dropped_not_k2": dropped,
              "new": records, "errors": errors}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    if args.rows:
        with open(args.rows, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
    if args.db_dir:
        write_db_files(args.db_dir, records)

    print("Checked %s: %d signals found, %d new for K2, %d new but not relevant to K2."
          % (found, len(unique), len(kept), dropped))
    for sig, k2 in kept:
        print("- %-6s %s" % (k2["importance"], k2["what_happened"]))
    for e in errors:
        print("! " + e, file=sys.stderr)
    return 2 if errors and not unique else 0


def db_doc_id(signal_id):
    """K2 Line Watch database id for a signal: 'puct:60319:83' -> 'puct_60319_83'."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", signal_id)


def write_db_files(folder, records):
    """One JSON file per new signal plus writes.json, ready for a database batch write."""
    os.makedirs(folder, exist_ok=True)
    writes = []
    for rec in records:
        path = os.path.abspath(os.path.join(folder, db_doc_id(rec["id"]) + ".json"))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rec, fh)
        writes.append({"op": "set", "collection": "signals", "doc_id": db_doc_id(rec["id"]), "file_path": path})
    with open(os.path.join(folder, "writes.json"), "w", encoding="utf-8") as fh:
        json.dump(writes, fh)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seen", help="file of IDs already reported, one per line")
    p.add_argument("--json", help="write the full report as JSON here")
    p.add_argument("--rows", help="write new K2 signals as rows for the K2 Watch tab (JSON 2D array)")
    p.add_argument("--all", action="store_true", help="keep signals the K2 filter would drop")
    p.add_argument("--db-dir", help="write new K2 signals as K2 Line Watch database files (one JSON each + writes.json)")
    p.add_argument("--baseline", action="store_true", help="mark everything as 'Known at start' (first run)")
    p.add_argument("--only", choices=["all", "puct", "rpg", "spp", "util", "news", "dockets", "permits", "cap"], default="all")
    p.add_argument("--news-days", type=int, default=3, help="how many days of news to scan")
    p.add_argument("--watch-days", type=int, default=4,
                   help="how many days of filings to scan inside watched route cases")
    p.add_argument("--watch", action="append", help="extra PUCT control number to watch (repeatable)")
    p.add_argument("--puct-days", type=int, default=30, help="how far back to look for new PUCT cases")
    p.add_argument("--rpg-seed", default=RPG_SEED, help="any recent ERCOT RPG meeting page URL")
    p.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    return run(p.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
