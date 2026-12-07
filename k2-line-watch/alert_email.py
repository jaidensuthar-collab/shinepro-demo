"""Build the morning Line Watch alert email to John and Richard (John asked for it on the Nov 30, 2026 call; Richard added Dec 7).

Input: rows of the 'K2 Watch' sheet (A:M, as a JSON list of lists, header row optional) and the state file
state/john-alert.json, which lists the signal IDs already emailed. Output (stdout, JSON): {} when there is nothing new
worth sending, else {"subject", "body", "ids"} with the new IDs to add to the state file once the email is sent.

What goes in: every High signal (lines, plans, big closures), every WARN notice at a large site, and a count of the
smaller ones, from the last 3 days that were not in an earlier email. Plain text, no em dashes.

  python3 alert_email.py --rows sheet.json --state state/john-alert.json --today 2026-12-01
  python3 alert_email.py --state state/john-alert.json --mark id1 id2 ...   # after sending
"""
import argparse
import datetime as dt
import json
import os

PAGE = "https://claude.ai/artifact/FCARNQ1KQBr5r5DX9V6XfG"
LOOKBACK_DAYS = 3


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
    head, sep, src = what.rpartition(" - ")
    return "%s (%s)" % (head, src) if sep and len(src) < 40 else what


def link(url):
    return "" if "news.google.com" in (url or "") else url


def build(rows, state, today):
    since = (today - dt.timedelta(days=LOOKBACK_DAYS)).isoformat()
    sent = set(state.get("sent_ids", []))
    lines, capacity, smaller, ids = [], [], 0, []
    for r in rows:
        r = (list(r) + [""] * 13)[:13]
        date, importance, what, url, sid = r[0], r[1], clean(r[2]), r[10], r[11]
        if not sid or sid == "ID" or sid in sent or not date or date < since:
            continue
        ids.append(sid)
        if importance != "High" and not what.startswith("WARN notice:"):
            smaller += 1
        elif is_capacity(what):
            capacity.append((what, url))
        else:
            lines.append((what, url))
    if not lines and not capacity:
        return {}
    n = len(lines) + len(capacity)
    day = "%s %d" % (today.strftime("%b"), today.day)
    item = lambda w, u: "- %s%s" % (short(w), ("\n  " + link(u)) if link(u) else "")
    parts = ["Hi John and Richard,", "", "Here is what Line Watch found since the last update."]
    if lines:
        parts += ["", "New lines and plans"] + [item(w, u) for w, u in lines]
    if capacity:
        parts += ["", "Capacity opening up (big users or plants leaving)"] + [item(w, u) for w, u in capacity]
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
