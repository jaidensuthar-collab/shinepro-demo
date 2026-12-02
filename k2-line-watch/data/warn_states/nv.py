"""Nevada: DETR's WARN page links each notice letter plus a yearly "WARN and Non-WARN Master" PDF table (Received Date,
Effective Date, Type (Layoff/Closure), Affected Total, Employer, City, County, Notification (WARN/Non-WARN)). This
reader takes the master PDFs for 2023 onward and reads them with pdftotext -layout.
Status: detr.nv.gov answered 403 to the project's User-Agent when this was written (2026-12-02), so the table parsing
below is untested against the live PDFs; rows are kept only when the whole line matches the expected pattern.
Non-WARN (voluntary) notices are kept; "Remote" city/county is left blank."""
import os
import re
import subprocess
import tempfile
import urllib.parse

from .common import get, row

SOURCE = "Nevada Department of Employment, Training and Rehabilitation WARN notices"
PAGE = "https://detr.nv.gov/Page/WARN"
D = r"\d{1,2}/\d{1,2}/\d{2,4}"
LINE = re.compile(r"^\s*(?P<rd>%s)\s+(?P<ed>%s|NR|TBD)?\s*(?P<type>Layoff|Closure)\w*\s+(?P<n>\d[\d,]*|NR)\s+"
                  r"(?P<emp>\S.*?)\s{2,}(?P<city>\S.*?)\s{2,}(?P<county>\S.*?)\s{2,}(?P<note>WARN|Non-WARN)\s*$" % (D, D), re.I)


def layout(pdf):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "nv.pdf")
        open(p, "wb").write(pdf)
        return subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, check=True).stdout.decode("utf-8", "ignore")


def fetch():
    page = get(PAGE).decode("utf-8", "ignore")
    out = []
    for href in dict.fromkeys(re.findall(r'href="([^"]*WARN_?and_?Non_?WARN_?Master[^"]*\.pdf)"', page, re.I)):
        url = urllib.parse.urljoin(PAGE, href)
        for line in layout(get(url)).splitlines():
            m = LINE.match(line)
            if not m:
                continue
            g = m.groupdict()
            blank = lambda s: "" if re.fullmatch(r"(?i)remote|nr|n/a|statewide|various", s.strip()) else s
            out.append(row(g["emp"], g["rd"], city=blank(g["city"]), county=blank(g["county"]),
                           jobs_=None if g["n"].upper() == "NR" else g["n"], layoff_date=g["ed"] or "",
                           kind=g["type"].lower(), url=url))
    return out
