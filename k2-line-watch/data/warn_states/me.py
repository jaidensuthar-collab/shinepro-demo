"""Maine: the Maine Department of Labor's Maine JobLink site has a public WARN search (same JobLink software as
Delaware; see de.joblink). Search results give Employer, City, ZIP, local workforce area, Notice Date and WARN Type;
each notice's detail page gives the address and Number of Employees Affected (one request per notice)."""
from .de import joblink

SOURCE = "Maine Department of Labor WARN notices (Maine JobLink)"
PAGE = "https://joblink.maine.gov/search/warn_lookups/new"


def fetch():
    return joblink("https://joblink.maine.gov/search/warn_lookups")
