# K2 Line Watch

One project: the **line monitor** (this folder) finds new high-voltage lines early, and the
**landowner search** (`landowners/`, an n8n workflow) finds the landowners near each line's end
substations every Monday. Both feed one page, **K2 Line Watch**
(https://claude.ai/artifact/FCARNQ1KQBr5r5DX9V6XfG): the watch list, a Landowners tab, utility plans
and help. The lines list covers the continental U.S. (14 regions: Texas ERCOT, SPP and MISO, El Paso, Oklahoma, all of
SPP, MISO, PJM, CAISO, New York, New England, the West and the Southeast; see FIELDS.md). The monitor's early signals
are Texas and Oklahoma plus nationwide regional-plan news. The landowner search is on hold (Texas only so far).

## Line monitor

Finds new Texas transmission lines while they are still early, and lists them in the
**Monitor Feed** tab of the *K2 Transmission Intel Plan* Google Sheet.

It watches the public signals that come before a route is approved, earliest first
(see the FIRST TO KNOW section on the sheet's Signal Ladder tab):

| Step | Source | What a new item means |
|---|---|---|
| 2 | ERCOT Regional Planning Group (RPG) meeting pages | A utility submitted a project, or ERCOT posted its scope or recommendation. Names the end substations, often 1 to 2 years before a route filing. |
| 3 | Oncor, AEP Texas, LCRA and CPS Energy project-list pages | A new project page usually means open houses with preliminary route links are coming, 4 to 9 months before filing. |
| 2+ | Google News searches for regional plans and portfolios across the U.S. (SPP ITP, MISO MTEP and tranches, PJM, CAISO, NYISO, ISO-NE, RTO Insider, Utility Dive) | A grid operator's plan is moving: stakeholder or board votes that name many new lines at once. |
| 3+ | Google News searches (765 kV, open houses, routes, CenterPoint, ERCOT) | Local press and landowner news, often the first public word of an open house. Covers other states too. |
| 3+ | Trade press feeds: T&D World (overhead transmission, substations) and MYR Group's project feed | Construction starts, energizations and contract awards for named lines and substations anywhere in the U.S. |
| 4p | U.S. Army Corps of Engineers permit records (public ORM data, every district, last 60 days) | A permit, levee-crossing request or wetland determination for a named line or substation: its route or site is settled enough to permit. Gives a map point. |
| 4-5 | PUCT Interchange new electric cases | A utility opened a case to amend its CCN for a transmission line: a route filing is starting or has just been made. |
| 5-6 | New filings inside every route case already in the feed, plus Docket 59475 | Orders, approvals, settlements, rehearing motions and the utility's own route filings. Letters, protests and procedural paperwork are skipped. Works like PUCT's email alerts without an account. |

Every signal gets a **Priority**: High for 345 kV and above (or 765 kV in the title),
Low for rebuilds, small lines and routine ERCOT status updates, Medium otherwise.

## Run it

Python 3.9 or newer. Nothing to install.

```
python3 monitor.py                                   # everything found right now
python3 monitor.py --seen seen.txt                   # only what is not in seen.txt
python3 monitor.py --seen seen.txt --rows rows.json  # also write sheet rows for the new items
python3 -m unittest test_monitor.py                  # offline parser tests
```

Useful options: `--only puct|rpg|util|news|dockets` to check one source, `--puct-days 30` for
how far back to look for new PUCT cases, `--watch-days 4` and `--news-days 3` for the filing and
news windows, `--watch 59475` to follow another case, `--rpg-seed URL` to point at a recent RPG
meeting page.

## What counts as "K2 cares"

`k2filter.py` keeps a signal only if it points at a new high-voltage line whose land is still in
play, and rewrites it in plain English (what happened, where, why K2 cares, what to do next).
It drops:

* work on existing lines: rebuilds, reconductoring, relocations, pole or cable swaps
* anything under 10 kV (115 kV until Dec 8 2026, 138 kV before that), and generator hookup lines (wind, solar, POI, collector)
* ERCOT planning documents under 345 kV, scope documents and meeting admin
* utility project pages under 345 kV, or pages that say the line is already energized
* routine case paperwork (procedural orders, counsel changes, discovery); route maps,
  amended applications and errata stay
* news that doesn't name a specific line or route

`--all` turns the filter off. On the first full run it kept 51 of 175 signals.

## Where results go

* **K2 Watch tab** in the sheet: one plain-English row per signal (`--rows`). Column L is the ID.
* **K2 Line Watch webpage** (https://claude.ai/artifact/FCARNQ1KQBr5r5DX9V6XfG): reads its own
  database. `signals` holds every kept signal (`--db-dir` writes them ready for a batch
  write), `projects` holds one card per line (seeded from `data/projects.json`, built by
  `data/build_projects.py`), `meta/status` has the last check, and `research` holds questions
  people asked the page's assistant that need a web lookup.
* **Maps**: each project card draws its study-area counties and end substations, and links to
  geojson.io with the same shapes. Pins were researched from utility pages, PUC filings and
  OpenStreetMap; `data/merge_geo.py` checks each pin sits in the county it names and writes
  `data/geo.json`. County outlines are `web/counties.json` (built by `data/build_counties.py`).
* **GIS export**: `data/export_gis.py` writes `web/exports/` (substations, study areas, straight
  lines, project table, Google Earth file, IRP table) and zips them with a readme as
  `k2-gis-export.zip`, downloadable from the page's "Data for GIS" section.
* **IRP pilot**: the "Utility plans (IRPs)" tab. Research records (one schema, every number
  sourced, confidence per section) are in `data/irp_research/`; `data/build_irps.py` merges them
  into `data/irps.json`, which is loaded into the page database's `irps` collection.
* **Monitor Feed tab**: the old raw log from before the filter. Kept as an archive.

## Run it with any agent (Hermes, Claude Code, OpenClaw) or none

Every job is one command in `lw.py` (`watch`, `texas`, `export-page`, `status`, `import-sheet`) that keeps
its memory in `state/` and needs no AI model. The skills in `skills/` (open SKILL.md format) tell an agent
how to run each job and what to do with the result, and `AGENTS.md` holds the job list and the hard rules.
`HERMES.md` is a step-by-step move to Hermes Agent with OpenRouter and Composio. Outside Claude the page
reads `web/data/line-watch-state.json` (from `lw.py export-page`), so `web/` can be served as a plain website.

## How a scheduled run works

A scheduled task runs this every day at about 7am and 5pm Central. The same run checks ERCOT's planning
page for a new Transmission Project and Information Tracking report and, when there is one, rebuilds the
Texas lines list (`data/build_catalog.py`) and republishes the page. The list also joins ERCOT's monthly
interconnection queue (Generator Interconnection Status report, `data/sources/ercot-gis-report-YYYY-MM.xlsx`,
from https://www.ercot.com/misapp/GetReports.do?reportTypeId=15933) to each end substation, so every line shows
the developers already queued there; a new month's report is a reason to rebuild too.
`data/sources/catalog-first-seen.json` keeps the date each line first appeared, so lines added after the
first list are tagged new.

1. Read the IDs in `'K2 Watch'!L2:L` and `'Monitor Feed'!J2:J` into `seen.txt`, one per line.
2. Run `python3 monitor.py --seen seen.txt --rows rows.json --json report.json --db-dir db/`.
3. Append `rows.json` to `'K2 Watch'!A:M` (Status `New`).
4. Batch-write `db/writes.json` to the webpage database, update `meta/status`, and move a
   project card along the ladder when a new signal clearly belongs to it.
5. Answer any `research` documents with status `queued`, then mark them `answered`.

Since Nov 30, 2026 the monitor also watches for **capacity opening up** (John's ask on the Nov 30 call): Texas
closure news (plants, refineries, mills, data centers and power plants closing, idling or cancelled; ids `news:...`,
step `cap`) and new Texas Workforce Commission WARN notices at large sites (ids `warn:...`). The full list of large
sites with a WARN notice since 2023 is built by `data/build_load_loss.py` (weekly) and shown on the
"Capacity opening up" tab next to the power plants going offline (`data/build_retirements.py`).

Since Dec 2, 2026 "big users leaving" covers every region, not just Texas. `data/fetch_warn.py` downloads each
state's WARN notices from the state agency's own site into `data/sources/warn/<st>.json`, with one small reader
per state in `data/warn_states/<st>.py` (contract and rules in `data/warn_states/common.py`: User-Agent
`K2-Line-Watch/1.0`, official sources only, and a state that blocks automated downloads is skipped, never worked
around; a blocked or failed state keeps its last file). Texas is still read from the TWC xlsx files. Each site gets
the market of the nearest Line Watch substation within 30 miles (else its state's main market), so the page's
region menu and the per-region exports (`exports/k2-<region>-load-loss.*`) match the lines list.

### Morning alert email to John

After the 7am run, read `'K2 Watch'!A:M` into a JSON file and run
`python3 alert_email.py --rows sheet.json --state state/john-alert.json`. It prints `{}` when there is nothing new
worth sending, else a subject, a plain-text body (High lines and plans, big closures, WARN notices at large sites,
and a count of the smaller items) and the ids it covers. The recipient lives only in the scheduled task, never in
this public repo. While `approved` is false in `state/john-alert.json`, make a Gmail draft and tell Jaiden; once
Jaiden approves the format, set `approved` to true and send it. After sending (or drafting), run
`python3 alert_email.py --state state/john-alert.json --mark <ids>` and commit the state file so the same item is
never emailed twice.

Signals the filter drops are not saved, so they are checked again on the next run. That is
on purpose: a case that later gets a route map comes back in.

## When something breaks

* **"no project links matched"** for a utility: the utility redesigned its page. Fix the
  prefix for that utility in `UTILITY_PAGES` in `monitor.py`.
* **"no RPG meeting page could be read"**: set `RPG_SEED` to any recent meeting page
  (ERCOT calendar, "RPG Meeting"). ERCOT's committee index blocks scripts from cloud
  servers, but the meeting pages and PDFs load fine.
* **PUCT finds nothing for weeks**: check that the search still works by opening
  interchange.puc.texas.gov, Filing Search, with Item Number 1 and a recent date range.

## Faster channels that need your own sign-up

These can't be automated from here because they need an account in your name.

* **ERCOT planning email list** (regplangroup@lists.ercot.com). New project submissions are
  emailed to the list weeks before the monthly meeting page this monitor reads. The list
  archive needs a subscriber login, so the emails themselves are the alert.
* **PUCT Filing Notification System.** Emails you the same day anything is filed in a case you
  watch. The monitor already checks those cases twice a day; email alerts are faster still.

## Not covered yet

CenterPoint has no single project-list page (the news search covers it), utilities outside
Texas (the news search and the webpage assistant cover them), county commissioners court agendas for data-center deals, and county easement records.


## Publishing the page (size limit)

One Artifact publish carries at most 64 MB. With all regions the files total about 152 MB, so publish in three
calls to the same url: (1) the page, data/texas-lines.json, exports/README.txt, exports/k2-texas-developers.csv,
k2-all-layer.geojson, k2-all-layer.kml.xml and k2-all-new-only.geojson (about 53 MB); (2) the Texas-side regions:
k2-texas-*, k2-ercot-texas-*, k2-spp-texas-*, k2-el-paso-*, k2-oklahoma-*, k2-spp-* and k2-miso-texas-* (about 40 MB);
(3) k2-all-lines.geojson, k2-all-lines.csv, k2-all-substations.csv, k2-all-new-only.kml.xml and the other regions:
k2-miso-*, k2-pjm-*, k2-caiso-*, k2-nyiso-*, k2-iso-ne-*, k2-west-*, k2-southeast-* (about 58 MB). Check the sizes before publishing; when a call would pass 64 MB, move a region to the next call. Files left out of a publish are kept. Each file must also stay under 16 MB (data/texas-lines.json is about 16.3 MB and still goes through; if it is refused, write it without spaces).
