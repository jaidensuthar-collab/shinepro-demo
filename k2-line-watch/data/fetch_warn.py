"""Download WARN (layoff and closure) notices from each state's official source into data/sources/warn/<st>.json.

  python3 data/fetch_warn.py            all states that have a reader in data/warn_states/
  python3 data/fetch_warn.py ca il ny   just these

Each reader follows data/warn_states/common.py (User-Agent K2-Line-Watch/1.0, stops at any block). A state that is
blocked or fails keeps its previous file, so one bad site never empties the list. Texas is read by build_load_loss.py
from the TWC xlsx files directly.
"""
import datetime as dt
import importlib
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from warn_states import common  # noqa: E402

OUT = os.path.join(HERE, "sources", "warn")


def states():
    d = os.path.join(HERE, "warn_states")
    return sorted(f[:-3] for f in os.listdir(d) if len(f) == 5 and f.endswith(".py"))


def main(argv):
    os.makedirs(OUT, exist_ok=True)
    todo = [s.lower() for s in argv] or states()
    status = {}
    for st in todo:
        try:
            mod = importlib.import_module("warn_states." + st)
            rows = [r for r in mod.fetch() if r]
            rows.sort(key=lambda r: (r["notice_date"], r["site"]))
            if not rows:
                raise RuntimeError("no notices since %s parsed" % common.SINCE)
            json.dump({"state": st.upper(), "source": mod.SOURCE, "page": mod.PAGE, "fetched": dt.date.today().isoformat(),
                       "since": common.SINCE.isoformat(), "count": len(rows), "notices": rows},
                      open(os.path.join(OUT, st + ".json"), "w"), indent=0)
            status[st] = "ok %d" % len(rows)
        except common.Blocked as e:
            status[st] = "blocked: %s" % e
        except Exception as e:  # keep going; report it
            status[st] = "error: %s: %s" % (type(e).__name__, str(e)[:200])
            traceback.print_exc(limit=2)
        print("%s %s" % (st.upper(), status[st]), flush=True)
    return status


if __name__ == "__main__":
    main(sys.argv[1:])
