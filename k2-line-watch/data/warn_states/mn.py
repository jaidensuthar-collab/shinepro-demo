"""Minnesota: DEED lists the current year's WARN notices on its Layoff and Business Closure Resources page, one link
per notice (company name, date received, link to the notice PDF). Earlier years are on DEED's "WARN Notice Archive"
page, which answers K2-Line-Watch's requests with a bot-check page, so this reader reads only the current list
(notices before this year are kept in data/sources/warn/mn.json only from earlier runs). The list gives no city,
county or job count; those are inside each notice PDF. Revisions of a listed notice ("(Revision)") are skipped.
DEED's monthly "Plant Closings/Mass Layoffs/WARN" PDF reports were not used: their layouts change month to month and
their city column is the employer account's city (often a headquarters out of state), not the affected site."""
import re
import urllib.parse

from .common import get, row, text

SOURCE = "Minnesota DEED WARN notices"
PAGE = "https://mn.gov/deed/business/layoff-resources/"


def fetch():
    html = get(PAGE).decode("utf-8", "ignore")
    out = []
    for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", html):
        a = re.search(r'(?is)<a\s[^>]*href="([^"]*/deed/assets/[^"]*warn[^"]*\.pdf)"[^>]*>(.*?)</a>(.*)', li)
        if not a:
            continue
        name, rest = text(a.group(2)).strip(), text(a.group(3))
        d = re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", rest)
        if not d or re.search(r"(?i)\brevis", name + " " + rest):
            continue
        name = re.sub(r"(?i)\s+warn\s*$", "", name)
        out.append(row(name, d.group(), url=urllib.parse.urljoin(PAGE, a.group(1))))
    return out
