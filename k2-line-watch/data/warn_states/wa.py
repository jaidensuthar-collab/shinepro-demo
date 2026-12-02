"""Washington: ESD's WARN database (fortress.wa.gov/esd/file/WARN, embedded on the ESD WARN page) is an ASP.NET grid,
newest received first, about a dozen notices per page. ESD links no file download, so this pages through the grid the
way its pager buttons do: an ordinary form post of the hidden page-state fields the page itself carries (no cookies,
no session, no login). It stops once a page is entirely older than 2023. Location is a city or a list of cities
("Seattle, Spokane, Renton", "Statewide"); notices with several cities stay one row with the list in city, since ESD
gives only one worker count per notice. No county, address or industry is published."""
import re

from .common import get, row, text, date, SINCE

SOURCE = "Washington Employment Security Department WARN database"
PAGE = "https://esd.wa.gov/employer-requirements/layoffs-and-employee-notifications/worker-adjustment-and-retraining-notification-warn-layoff-and-closure-database"
GRID = "https://fortress.wa.gov/esd/file/WARN/Public/SearchWARN.aspx"
MAX_PAGES = 150


def hidden(html):
    return {k: v for k, v in re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', html)}


def rows_of(html):
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", html):
        cells = [text(c).replace("\n", " ") for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) >= 7 and date(cells[6]):
            out.append(cells)
    return out


def fetch():
    html = get(GRID).decode("utf-8", "ignore")
    out, page = [], 1
    while True:
        rs = rows_of(html)
        for company, loc, start, n, cl, typ, received in (r[:7] for r in rs):
            kind = cl.strip().lower() if cl.strip().lower() in ("closure", "layoff") else ""
            out.append(row(company, received, city=loc, jobs_=n, layoff_date=start, kind=kind, url=GRID))
        page += 1
        if not rs or all(date(r[6]) < SINCE.isoformat() for r in rs) or page > MAX_PAGES:
            break
        if "Page$%d'" % page not in html.replace("&#39;", "'"):
            break
        form = hidden(html)
        form.update({"__EVENTTARGET": "ucPSW$gvMain", "__EVENTARGUMENT": "Page$%d" % page})
        html = get(GRID, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"}).decode("utf-8", "ignore")
    return out
