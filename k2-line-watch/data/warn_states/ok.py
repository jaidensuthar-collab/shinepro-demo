"""Oklahoma: the Office of Workforce Development / OESC links "Oklahoma's WARN database" from
oklahoma.gov/workforce/employers/layoffs.html to a Salesforce Experience page on employoklahoma.gov. That page answers
K2-Line-Watch's requests with a bot-check page (get() raises Blocked), and even when it loads it is a JavaScript app
whose data comes from Salesforce Aura calls that need the browser session's framework tokens, which this project
does not replay. The older OKJobMatch WARN lookup is retired (expired certificate). So Oklahoma is reported as blocked;
no other official listing exists."""
from .common import get

SOURCE = "Oklahoma OESC / Office of Workforce Development WARN database"
PAGE = "https://www.employoklahoma.gov/Participants/s/warnnotices"


def fetch():
    html = get(PAGE)          # raises Blocked on the bot-check page
    raise RuntimeError("employoklahoma.gov answered with the app shell only (%d bytes); WARN rows load through "
                       "Salesforce Aura calls this reader does not make" % len(html))
