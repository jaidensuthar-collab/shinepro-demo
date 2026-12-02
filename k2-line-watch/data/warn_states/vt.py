"""Vermont: the Vermont Department of Labor's Vermont JobLink site has a public WARN search (same JobLink software as
Delaware; see de.joblink). Search results give Employer, City, ZIP, area, Notice Date and WARN Type; each notice's
detail page gives the address and Number of Employees Affected (one request per notice)."""
from .de import joblink

SOURCE = "Vermont Department of Labor WARN notices (Vermont JobLink)"
PAGE = "https://www.vermontjoblink.com/search/warn_lookups/new"


def fetch():
    return joblink("https://www.vermontjoblink.com/search/warn_lookups")
