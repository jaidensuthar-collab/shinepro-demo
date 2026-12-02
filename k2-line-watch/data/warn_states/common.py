"""Shared helpers for the per-state WARN readers.

Contract for a state module data/warn_states/<st>.py (st = two-letter lowercase postal code):
  SOURCE = "<agency name>"            e.g. "California EDD WARN reports"
  PAGE = "<official page a person can open>"
  def fetch() -> list[dict]            one dict per notice (per site, when a notice lists several sites), keys:
      site         str   company or job-site name as the state gives it (required)
      city         str   city or town ("" if not given)
      county       str   county ("" if not given; no "County" suffix)
      address      str   street address if given, else ""
      jobs         int|None  number of workers affected
      notice_date  "YYYY-MM-DD"  date the state received / posted the notice (required)
      layoff_date  "YYYY-MM-DD" or ""   first layoff / effective date
      kind         "closure" | "layoff" | ""   only when the state says so
      industry     str   industry or NAICS text if given, else ""
      url          str   link to the notice or the listing it came from
  Keep only notices with notice_date on or after SINCE (2023-01-01).

Rules every reader follows (the project's standing rules, not optional):
  - Fetch only through get() below: every request says User-Agent "K2-Line-Watch/1.0". Never send a browser
    User-Agent, never use a headless browser, never replay cookies or tokens to get past a block.
  - If a site answers 401/403/429, shows a captcha or a bot-check page, get() raises Blocked: let it propagate.
    The runner records the state as blocked and moves on. Do not retry around it.
  - Official state sources only (the state agency's own site, or a file it links to, including a Google Sheet or
    Tableau/ArcGIS export the agency itself publishes).
"""
import datetime as dt
import html as html_lib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "K2-Line-Watch/1.0"
SINCE = dt.date(2023, 1, 1)
_last = [0.0]


class Blocked(Exception):
    pass


def get(url, data=None, headers=None, timeout=90, pause=1.0):
    """GET (or POST when data is given) and return bytes. Raises Blocked on 401/403/429 or a bot-check page."""
    wait = _last[0] + pause - time.time()
    if wait > 0:
        time.sleep(wait)
    h = {k: v for k, v in (headers or {}).items() if k.lower() != "user-agent"}
    h["User-Agent"] = UA
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=data, headers=h)
    for attempt in (1, 2):
        try:
            body = urllib.request.urlopen(req, timeout=timeout).read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise Blocked("%s answered %d" % (url, e.code))
            raise
        except (ConnectionResetError, urllib.error.URLError) as e:
            # one retry for a dropped connection only (never for a refusal above)
            reason = getattr(e, "reason", e)
            if attempt == 2 or not isinstance(reason, (ConnectionResetError, ConnectionAbortedError, TimeoutError)):
                raise
            time.sleep(5)
        finally:
            _last[0] = time.time()
    head = body[:6000].lower()
    # Markers only challenge pages carry, anywhere in the head; and generic words only on a short page (a real
    # listing that happens to say "access denied" somewhere is long).
    for marker in (b"_incapsula_resource", b"incapsula incident", b"cf-chl", b"challenge-platform", b"g-recaptcha",
                   b"h-captcha", b"are you a robot", b"request rejected", b"perimeterx", b"px-captcha"):
        if marker in head:
            raise Blocked("%s returned a bot-check page (%s)" % (url, marker.decode()))
    if len(body) < 15000:
        for marker in (b"captcha", b"access denied", b"verify you are human", b"enable javascript and cookies"):
            if marker in head:
                raise Blocked("%s returned a short page saying '%s'" % (url, marker.decode()))
    return body


def get_or_none(url, **kw):
    """Like get(), but a 404 (a year archive that doesn't exist yet) gives None instead of an error."""
    try:
        return get(url, **kw)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def pdftext(data):
    """Text of a PDF (bytes) with its columns kept in place, via pdftotext -layout."""
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, check=True).stdout.decode(
            "utf-8", "ignore")


def text(html):
    """Strip tags and collapse whitespace."""
    html = re.sub(r"(?is)<(script|style).*?</\1>", " ", html if isinstance(html, str) else html.decode("utf-8", "ignore"))
    html = re.sub(r"(?i)<br\s*/?>|</br>|</(p|div|tr|li|td|th)>", "\n", html)
    s = re.sub(r"<[^>]+>", " ", html)
    s = html_lib.unescape(s).replace("\xa0", " ")
    return "\n".join(" ".join(l.split()) for l in s.split("\n") if l.strip())


def tables(html):
    """Return every <table> as a list of rows (list of cell text)."""
    if isinstance(html, bytes):
        html = html.decode("utf-8", "ignore")
    out = []
    for t in re.findall(r"(?is)<table.*?</table>", html):
        rows = []
        for tr in re.findall(r"(?is)<tr.*?</tr>", t):
            cells = [text(c).replace("\n", " ") for c in re.findall(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>", tr)]
            if any(cells):
                rows.append(cells)
        out.append(rows)
    return out


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def date(v):
    """Parse most date shapes states use into 'YYYY-MM-DD', or '' if it can't."""
    if v is None or v == "":
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, (int, float)) and 20000 < v < 80000:   # Excel serial
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(v))).isoformat()
    s = str(v).strip()
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)
        if m:
            mo, d, y = map(int, m.groups())
            y += 2000 if y < 100 else 0
        else:
            m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", s)
            if not m or m.group(1).lower()[:3] not in _MONTHS:
                return ""
            mo, d, y = _MONTHS[m.group(1).lower()[:3]], int(m.group(2)), int(m.group(3))
    if not 1990 <= y <= 2100:    # typos such as "0202"
        return ""
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def jobs(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"\d[\d,]*", str(v))
    return int(m.group().replace(",", "")) if m else None


def row(site, notice_date, city="", county="", address="", jobs_=None, layoff_date="", kind="", industry="", url=""):
    """Build one normalized notice dict, or None if it is before SINCE or has no site/date."""
    nd = date(notice_date)
    site = " ".join(str(site or "").split())
    if not site or not nd or nd < SINCE.isoformat():
        return None
    county = re.sub(r"\s+(county|parish|borough)$", "", " ".join(str(county or "").split()), flags=re.I)
    return {"site": site, "city": " ".join(str(city or "").split()), "county": county,
            "address": " ".join(str(address or "").split()), "jobs": jobs(jobs_) if not isinstance(jobs_, int) else jobs_,
            "notice_date": nd, "layoff_date": date(layoff_date), "kind": kind, "industry": " ".join(str(industry or "").split()),
            "url": url}
