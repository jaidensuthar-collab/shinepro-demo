"""Read Line Watch's page data as one dict. Since Dec 2026 (lines down to 10 kV) the page data is split to keep each
file under the 16 MB publish limit: web/data/texas-lines.json holds the meta, the 115 kV+ lines and the queue stations,
"lines_files" lists the files with the rest of the lines, and "sites_file" the substations. Paths in those keys are
relative to web/, as the page fetches them."""
import json
import os


def load(path, sites=True):
    """The page data at path with every lines file merged into "lines" (and the substations in "sites")."""
    d = json.load(open(path))
    web = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    d["lines"] = list(d.get("lines", []))
    for f in d.get("lines_files", []):
        p = os.path.join(web, f)
        if os.path.exists(p):
            d["lines"] += json.load(open(p)).get("lines", [])
    if sites and not d.get("sites") and d.get("sites_file") and os.path.exists(os.path.join(web, d["sites_file"])):
        d["sites"] = json.load(open(os.path.join(web, d["sites_file"]))).get("sites", [])
    return d
