"""Build the morning Line Watch alert email to John and Richard (John asked for it on the Nov 30, 2026 call; Richard added Dec 7).

Input: rows of the 'K2 Watch' sheet (A:M, as a JSON list of lists, header row optional) and the state file
state/john-alert.json, which lists the signal IDs already emailed. Output (stdout, JSON): {} when there is nothing new
worth sending, else {"subject", "body", "ids"} with the new IDs to add to the state file once the email is sent.

What goes in: every High signal (lines, plans, big closures), every WARN notice at a large site, and a count of the
smaller ones, from the last 3 days that were not in an earlier email. Each item says its stage: the step the signal
shows (route case filed, PUC decision, project page, permit...) and, when the line is in Line Watch, its stage there
(proposed / planned / approved / under construction / built) and due date. Plain text, no em dashes.

  python3 alert_email.py --rows sheet.json --state state/john-alert.json --today 2026-12-01
  python3 alert_email.py --state state/john-alert.json --mark id1 id2 ...   # after sending
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
import pagedata  # noqa: E402

PAGE = "https://claude.ai/artifact/FCARNQ1KQBr5r5DX9V6XfG"
LOOKBACK_DAYS = 3
HERE = os.path.dirname(os.path.abspath(__file__))
LINES = os.path.join(HERE, "web", "data", "texas-lines.json")

# The step a signal shows, keyed by the start of its "What this kind of signal means" text (column H).
STEP = [
    ("Route case filed", "route case filed at the PUC, route not picked yet"),
    ("Decision stage", "PUC deciding or has decided the route"),
    ("Utility project page", "utility project page or open houses, route still being chosen"),
    ("ERCOT review", "ERCOT review, early planning"),
    ("SPP planning", "in SPP's plan (proposed or approved there)"),
    ("Army Corps permit", "federal permit filed, route or site settled"),
    ("Regional plan news", "regional plan news, no single project yet"),
    ("In the news", "news report, stage not confirmed yet"),
]
LIFECYCLE = {"proposed": "proposed", "planned": "planned", "approved": "approved",
             "about to enter construction": "about to start construction",
             "in construction": "under construction", "operating": "built"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def load_lines(path=LINES):
    try:
        return pagedata.load(path, sites=False).get("lines", [])   # lines split across files since Dec 2026
    except (OSError, ValueError):
        return []


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def station(name):
    """End substation name without the owner in brackets or words like Switch / Substation."""
    name = re.sub(r"\(.*?\)", " ", name or "")
    return re.sub(r"\b(switch(ing)?|substation|station|sub|swtich)\b", " ", norm(name)).strip()


def find_line(lines, sid, project):
    """The Line Watch line a signal is about: by PUC docket, Oncor viewer id, or both end substations in its name."""
    kind, _, rest = sid.partition(":")
    key = rest.split(":")[0]
    if kind == "puct":
        hit = [l for l in lines if str(l.get("docket", "")) == key]
        if hit:
            return hit[0]
    if kind == "oncorccn":
        hit = [l for l in lines if l.get("id") == "oncor-ccn-" + key]
        if hit:
            return hit[0]
    p = " %s " % norm(project)
    if len(p) > 6:
        for l in lines:
            a, b = station(l.get("from")), station(l.get("to"))
            if len(a) > 3 and len(b) > 3 and " %s " % a in p and " %s " % b in p:
                return l
    return None


def stage_text(what, means, sid, project, lines):
    """One line for the email: the step this signal shows, plus the line's stage in Line Watch when it is listed."""
    if what.startswith("WARN notice:"):
        return "Stage: layoff notice filed with the state"
    if what.startswith("Closure news:"):
        return "Stage: closure or sale reported in the news, not yet confirmed"
    step = next((label for pre, label in STEP if means.startswith(pre)), "")
    line = find_line(lines, sid, project)
    if line:
        life = LIFECYCLE.get(line.get("lifecycle", ""), line.get("lifecycle", ""))
        due = line.get("in_service", "")
        if re.match(r"^\d{4}-\d{2}", due):
            due = "%s %s" % (MONTHS[int(due[5:7]) - 1], due[:4])
        lw = "Line Watch lists it as %s%s" % (life, ", due " + due if due else "")
        return "Stage: %s%s" % ((step + ". ") if step else "", lw)
    return "Stage: %s" % step if step else ""


def load_state(path):
    if os.path.exists(path):
        return json.load(open(path))
    return {"approved": False, "sent_ids": []}


def is_capacity(what):
    return what.startswith(("Closure news:", "WARN notice:"))


def clean(text):
    return " ".join((text or "").replace("—", ",").replace("–", "-").split())


def short(what):
    """'Plan news: Headline - Source' -> 'Headline (Source)'."""
    for pre in ("Plan news: ", "News: ", "Closure news: ", "WARN notice: "):
        if what.startswith(pre):
            what = what[len(pre):]
            break
    else:
        return what   # PUC, utility and permit titles have no "- Source" part ("Liggett Switch - Skyview Switch")
    head, sep, src = what.rpartition(" - ")
    return "%s (%s)" % (head, src) if sep and len(src) < 40 else what


def link(url):
    return "" if "news.google.com" in (url or "") else url


def build(rows, state, today, lines=None):
    lines = load_lines() if lines is None else lines
    since = (today - dt.timedelta(days=LOOKBACK_DAYS)).isoformat()
    sent = set(state.get("sent_ids", []))
    found, capacity, smaller, ids = [], [], 0, []
    for r in rows:
        r = (list(r) + [""] * 13)[:13]
        date, importance, what, url, sid = r[0], r[1], clean(r[2]), r[10], r[11]
        stage = stage_text(what, r[7] or "", sid or "", r[3] or "", lines)
        if not sid or sid == "ID" or sid in sent or not date or date < since:
            continue
        ids.append(sid)
        if importance != "High" and not what.startswith("WARN notice:"):
            smaller += 1
        elif is_capacity(what):
            capacity.append((what, url, stage))
        else:
            found.append((what, url, stage))
    if not found and not capacity:
        return {}
    n = len(found) + len(capacity)
    day = "%s %d" % (today.strftime("%b"), today.day)
    item = lambda w, u, st: "- %s%s%s" % (short(w), ("\n  " + st) if st else "", ("\n  " + link(u)) if link(u) else "")
    parts = ["Hi John and Richard,", "", "Here is what Line Watch found since the last update."]
    if found:
        parts += ["", "New lines and plans"] + [item(*f) for f in found]
    if capacity:
        parts += ["", "Capacity opening up (big users or plants leaving)"] + [item(*c) for c in capacity]
    if smaller:
        parts += ["", "Plus %d smaller item%s on the page." % (smaller, "" if smaller == 1 else "s")]
    parts += ["", "Full list, links and map: %s" % PAGE, "", "Jaiden"]
    return {"subject": "Line Watch: %d new item%s (%s)" % (n, "" if n == 1 else "s", day),
            "body": "\n".join(parts), "ids": ids}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rows")
    p.add_argument("--state", required=True)
    p.add_argument("--today", default=dt.date.today().isoformat())
    p.add_argument("--mark", nargs="*")
    a = p.parse_args()
    state = load_state(a.state)
    if a.mark is not None:
        state["sent_ids"] = sorted(set(state.get("sent_ids", [])) | set(a.mark))
        state["last_sent"] = a.today
        json.dump(state, open(a.state, "w"), indent=1)
        print("marked %d ids" % len(a.mark))
        return
    rows = json.load(open(a.rows))
    if isinstance(rows, dict):
        rows = rows.get("values", [])
    print(json.dumps(build(rows, state, dt.date.fromisoformat(a.today)), indent=1))


if __name__ == "__main__":
    main()
