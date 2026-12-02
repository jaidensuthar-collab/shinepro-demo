"""Florida: FloridaCommerce (formerly DEO) publishes WARN notices in its own listing app, reactwarn.floridajobs.org,
one page of up to 100 notices per year per request (Company + street address + city, notice date, layoff date
range, employees affected, industry). The landing page on floridajobs.org has answered 403 to our agent; this
reader only reads the agency's listing app and stops (Blocked) if that answers 403 as well."""
import datetime as dt
import re

from .common import SINCE, get, row, text

SOURCE = "FloridaCommerce WARN notices (Reemployment and Emergency Assistance Coordination Team)"
PAGE = "https://reactwarn.floridajobs.org/WarnList/Records?year=%d" % dt.date.today().year
LIST = "https://reactwarn.floridajobs.org/WarnList/Records?year=%d&page=%d"


def _cells(tr):
    # the listing writes line breaks as </br>, which common.text() does not split on
    return [re.sub(r"(?i)</?br\s*/?>", "\n", c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]


def fetch():
    out = []
    for year in range(SINCE.year, dt.date.today().year + 1):
        page = 1
        while page <= 30:
            url = LIST % (year, page)
            html = get(url).decode("utf-8", "ignore")
            body = re.search(r"(?is)<tbody>(.*?)</tbody>", html)
            trs = re.findall(r"(?is)<tr.*?</tr>", body.group(1)) if body else []
            n = 0
            for tr in trs:
                c = _cells(tr)
                if len(c) < 5:
                    continue
                n += 1
                name = re.search(r"(?is)<b>(.*?)</b>", c[0])
                site = text(name.group(1)) if name else text(c[0]).split("\n")[0]
                rest = [l for l in text(re.sub(r"(?is)<b>.*?</b>", "", c[0])).split("\n") if l.strip()]
                city, address = "", ""
                if rest:
                    m = re.match(r"(.*?),\s*(?:FL|Florida)\b", rest[-1], re.I)
                    city = m.group(1).title() if m else ""
                    address = ", ".join(rest[:-1]) if m else ", ".join(rest)
                out.append(row(site, text(c[1]), city=city, address=address, jobs_=text(c[3]),
                               layoff_date=text(c[2]).split("\n")[0], industry=text(c[4]), url=url))
            if n == 0 or ("page=%d\"" % (page + 1)) not in html.replace("&amp;", "&"):
                break
            page += 1
    return out
