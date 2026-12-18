# User guide: Python Migration Scanner for Civis Platform

This tool is independent and is not affiliated with, endorsed by, sponsored
by, or supported by Civis Analytics. "Civis" and "Civis Platform" are
trademarks of Civis Analytics, used here only to identify the platform this
tool works with.

This guide is for the people the app is shared with. It explains each page of
the app and how to work through the findings. To install, update, or remove
the tool, see the [README](../README.md), which is the admin guide. The
[disclaimer](../README.md) at the top of the README applies here too: the
tool scans for known patterns and is not a complete audit. It can miss
affected code and can flag code that is not affected, and it sees only what
the user the scan runs as can see. Test every job before February 2027.

## Open the app

Open the app through its report in Civis: click **Publish** on the top
toolbar, then **View All**, then **Python Migration Scanner: web app**, then
**View Report**. If the Service is stopped, click **Start Deployment** on that
page first. Nobody can open the report while the deployment is stopped. When
you are done, click **Stop Deployment**. The README section
[Open the app through a report](../README.md#open-the-app-through-a-report)
has the details.

The app has five pages, in the menu at the top:

- **Overview:** the newest scan's counts, the **Run scan** button, and
  checklist progress.
- **Inventory:** every Python object the scan found, with its image and how
  much of it was scanned.
- **Findings:** each finding, with its rule and location, and the fix
  checklist.
- **Scan history:** every scan, its progress while it runs, and its CSV
  report.
- **Setup:** read-only checks of the setup, and the support summary.

## Run a scan

On the Overview page, click **Run scan**. The button changes to "Scan
running" and stays off until the scan ends, so only one scan runs at a time.
Next to **Run scan**, the Overview says which `LOOKBACK_DAYS` window the scan
will use. The Scan history page shows progress: Inventory, Code and log scan,
and Save results. You can close the app; the scan runs as its own Civis job
and keeps going. For how long a scan takes, see README
[Run the first scan](../README.md#run-the-first-scan), step 3.

### Resuming a stopped scan

A scan can stop partway: it was canceled, it failed (for example on a Civis
error), or it hit the 5-day limit for container scripts. Nobody needs to edit
the scanner job to pick it up. Each time the scanner starts, it looks at the
newest scan in the results tables and resumes it when all of these are true:

- The newest scan did not finish (Scan history shows it as Canceled, Failed,
  or Did not finish). An older stopped scan is never resumed.
- Its last Civis run ended less than 24 hours ago.
- It was resumed fewer than 2 times before.
- The tool's version, and the scanner job's `LOOKBACK_DAYS` and `GITHUB`
  settings, are the same as when it started.
- It had not saved its results yet.
- None of its Civis runs is still queued or running.

Otherwise **Run scan** starts a new scan. A resumed scan keeps its run ID and
its label (the Civis run that started it), skips the objects it already
saved, and keeps the rows it already saved. It checks the same scripts as
before, because its `LOOKBACK_DAYS` window is measured from its first start.
The scanner saves its progress every 500 objects or every 10 minutes of the
code scan, and logs a `CHECKPOINT` line each time. A scan stopped before its
first save keeps its label and run ID when resumed, but scans every object
again, so its `objects_scanned` equals `objects_total`.
There is no button to start a new scan instead while a resume applies;
waiting until the 24 hours pass does that.

How to tell what happens:

- **Before you click.** While **Run scan** would resume the stopped scan, the
  Overview says so under **Run scan**, with the time (in your local time)
  after which **Run scan** starts a new scan instead. The app cannot see
  whether the scan already saved its results, so in rare cases the scanner
  starts a new scan although the Overview showed the line.
- **While it runs.** The progress card starts with "Resuming Civis run <ID>."
- **Afterward.** Scan history shows the scan once, with "Resumed 1 time" (or
  2 times) under its label. Near the top of the scanner's run log, one line
  says what the scanner decided: `RESUME decision=resume ...`, or
  `RESUME decision=new reason=<reason>` with a fixed reason such as
  `too_old` or `settings_changed`.

## Overview

The Overview shows the last scan:

- **Python objects found,** and three counts: **Affected in February**
  (objects with findings that follow Civis's default image), **Advisory**
  (objects with findings on a custom or pinned image), and **Not scanned.**
  See [Affected and Advisory](#affected-and-advisory).
- **By object type:** how many objects of each type were found, scanned,
  partly scanned, and not scanned. Under the table, the Overview says how
  many scripts were left out because they have not run or changed in the
  `LOOKBACK_DAYS` window, and how many templates with findings are used by
  how many custom scripts.
- **Checklist progress:** how many findings are Open, Fixed, and Ignored.
- **Most common issues:** the rules found on the most objects.

**Download CSV** saves the scan's full report (see [The CSV
report](#the-csv-report)).

## Inventory

Inventory lists every Python object the scan found, with its owner, image and
tag, whether it is on a Civis default image, its last run, its number of
findings, its scan status, and whether a workflow runs it. Filter by name or
owner, object type, image, scan status, or template ID.

The scan status says how much of each object the scan could read:

- **Scanned:** the scan read its code.
- **Partial:** the scan read only part of it, for example only its run log,
  or not its repository code because the scanner job has no GitHub token.
  The row says why. Review its code by hand.
- **Not scanned:** the scan could not read it. The row says why.

The README section [GitHub token
(optional)](../README.md#github-token-optional) lists what the scanner reads
with and without a token.

### Custom scripts and templates

A custom script runs its template's code: it has no code of its own and takes
every change made to the template's backing script. So a fix in the backing
script fixes every custom script made from that template. Inventory and
Findings show each custom script's template ID and backing script ID (the
backing script is linked when the scan also checked it), and both pages can be
filtered by template ID. The Overview says how many templates, used by how
many custom scripts, have findings. Civis also lists each custom script under
its backing script's type; the scan counts it once, as a custom script. If the
user the scan runs as cannot read a template's backing script (Civis answers
HTTP 404), the scan checks each custom script's code preview instead. The code
preview is the code the custom script runs, with its arguments filled in. If
the template is public, Civis maintains its code and image, which are not
available to customers, and Civis Support said in December 2026 that public
templates do not use `datascience-python` or `civis-jupyter-python3`. These
custom scripts are marked "partial" and Advisory, and the support summary
counts them as `public_template`. If the template is not public, the image is
set on the backing script, so these custom scripts are marked "partial" with
default image and impact unknown; if your organization owns the backing
script, share it with the Robot user and run a new scan.

## Findings

Each row is one finding: an object, a rule, and the file and line where the
rule matched. Code and log text are not shown, since they can contain
passwords. Filter by impact, rule set (civis-python v3 or Python 3.15),
confidence, status, owner, or template ID. The page's "How to read this page"
section explains impact, confidence, location, and status.

### Affected and Advisory

A finding is "Affected in February" when its object runs on a Civis default
image with a blank or `latest` tag. Every numbered tag, such as `9.2`, `9`, or
`9.2.0`, is Advisory. In December 2026, Civis Support confirmed that an object
created with no tag gets the newest tag available at that time and keeps it,
and that existing objects saved on `9.1`, `9.2`, `5.1`, or `5.2` keep running
their current image after February, with no change made by Civis. Civis's help
article "Public Civis Docker Images" says each image release creates or
updates three tags (major, minor, and patch), and the images' changelogs start
a new major version for a backwards-incompatible change, such as a new Python
version. So the tool expects the February images to be new major versions: `9`
and `5` stay on their current images, and `latest` moves. Civis has not said
which tags the February images will use. A blank tag counts as Affected
because Docker reads a blank tag as `latest`. Civis has not said what an
object saved with a blank tag runs after February. A Streamlit Service counts
the same way. An object whose image the scan could not tell (for example a
custom script whose template is not public and whose backing script the
scanning user cannot read) is "Image unknown": check it by hand.

### What to fix first

Start with Affected findings with high confidence. For a custom script, fix
its template's backing script: one fix there fixes every custom script made
from that template. The Template ID filter shows them together. Each row has
the rule's title and a short fix.

## Work through the findings

1. Fix the code in Civis or in its repository. Test the job.
2. On the Findings page, set the row's status to **Fixed**, or to **Ignored**
   if the finding does not apply. Change as many rows as you need, then click
   **Save changes**. Each change is saved with your Civis user name and the
   time.
3. Run a new scan. A finding the new scan no longer finds is gone from the
   newest scan's Findings, and Scan history counts it under "Fixed since last
   run".

Statuses are kept for each object and rule across scans. A new scan does not
overwrite a status your team has set, so a row marked Fixed stays Fixed even
if the next scan still finds it. The Status filter shows Open findings by
default; set it to All to see rows marked Fixed or Ignored.

Objects of different types can share an ID in Civis (a script and a notebook,
for example). Two such objects with the same finding share one checklist
status, and the Findings page says so on the row.

If you opened the app in the preview pane on the Service's page instead of
the report, read [If progress stops updating](#if-progress-stops-updating)
before you change statuses.

## Scan history

Scan history lists every scan, newest first, with its start time, duration,
status, Affected and Advisory counts, "Fixed since last run", and a link to
its CSV report. "Fixed since last run" counts findings (object and rule) in
the previous completed scan that this scan no longer found. The line at the
top, "Started ... as <user>", names the Civis user the scans ran as.

Each scan is labeled by the Civis run ID of the scanner run that started it
(for example "Civis run 12345"), so the label stays the same when older runs
are deleted. A resumed scan shows once, with "Resumed 1 time" (or 2 times)
under its label.

## The CSV report

To get the CSV report, click **Download CSV** in the app (on the Overview or
Findings page, or beside a scan on the Scan history page).

A scan that stopped before it finished may still have saved its report. Scan
history shows its CSV link once Civis shows the run as ended. If the scan
stopped before saving a report, the link opens a page that says so.

The CSV report starts with two notice lines: line 1 is the disclaimer and line
2 is the non-affiliation statement. The column names are on line 3. When you
load the file with code, skip the first two lines, for example
`pandas.read_csv(path, skiprows=2, encoding="utf-8-sig")`. The result tables
in your schema are the machine-readable copy of the same results.

**Download CSV** saves the full report to your computer, outside Civis. Your
admins decide whether to use it.


## Setup page and getting help

The Setup page runs read-only checks of the scanner job, the Service, and the
results storage, and shows each as pass, warning, fail, or review, with the
fix. Its sharing line (line 6) lists who has access, so confirm that only
Civis admins are there.

If you need help, click **Support summary** on the Setup page, copy the text,
and send it to whoever supports your setup. It holds counts, fixed labels,
and error types only. It counts partly scanned and not scanned objects by
type and fixed reason (for example, no GitHub token), worked out from each
object's note; the notes themselves are not in it. Do not send the Setup page
itself, which can list user and group names, and do not send screenshots that
show object names or Civis's header.

## If something goes wrong

**The app says "Unavailable."** The Service's deployment is stopped. Open the
Service's page (**Publish**, then **View All**) and click **Start
Deployment**.

### If progress stops updating

This applies to the preview pane on the Service's page. Through the Service's
report (see [Open the app through a
report](../README.md#open-the-app-through-a-report)), live progress keeps
updating. Live progress updates on its own for a few minutes after the Civis
page loads. Then Civis's session for the page expires: Civis's proxy in front
of the Service uses a cookie that lasts about 5 to 6 minutes from the
whole-page load, and only a reload of the whole Civis page renews it. Clicks
inside the app do not extend it (measured November 18, 2026). The app then
stops updating and says so. To see the latest progress, reload the whole Civis
page with the browser's reload button (F5 on Windows). Reloading only the
app's frame does not help. After the reload, the app opens on the page you
were on, if you were on it in the last 30 minutes. That includes the page you
clicked when "Cookie expired." showed. If the browser does not let the app
keep that note, the app opens on the Overview page. Civis's "Cookie expired."
message on the Service's page means the same thing: once the cookie has
expired, any click in the app shows "Cookie expired." in the frame until you
reload the whole Civis page. Press F5 before you change checklist statuses on
the Findings page: a save after the cookie expires shows "Cookie expired." and
the unsaved statuses are lost.

**If a list stops partway.** The scan first lists every object type from
Civis. If Civis stops returning one type's list partway (for example with an
HTTP 503), the scan keeps the rows it read, goes on with the other types, and
still ends as succeeded. The Overview then shows a warning under "By object
type" for that type, saying how many rows were read. Objects after that point
were not found or scanned, so run a new scan to check them. If every list
fails, the scan stops and Scan history shows it as failed.

**If a scan fails.** Open the scanner job's run log. It is designed to contain
only progress counts, object IDs, rule IDs, and error types. Read it before
you share it with whoever supports your setup.
