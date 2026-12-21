# Build Plan: Python Migration Scanner for Civis Platform by Expedition Data

Status: **approved October 9, 2026.** Written the same day, after checking the build brief against current documentation. The decisions on every open question are recorded in section 9. Where this plan and the build brief differ, this plan wins.

This file records design decisions and intended behavior as they were made. It is not a statement of guarantees. [SECURITY.md](../SECURITY.md) describes how the tool behaves, and [LICENSE](../LICENSE) holds the warranty disclaimer.

Sources checked (all read October 9, 2026):

- civis-python v3 changelog (`v3-changelog` branch), `main` branch source, PyPI release history
- Python 3.15 "What's New", including "Porting to Python 3.15" and "Removed" (Python 3.15.0 was released October 9, 2026)
- civis-python docs on Read the Docs and the API spec bundled with civis-python (`src/civis/resources/civis_api_spec.json`)
- Civis support articles: API Basics, Civis Service Deployment, Service environment variables, Public Civis Docker Images, Hidden Objects, User Deactivation, Release Notes
- Civis public repos and Docker Hub images: `civis-services-flask`, `civis-services-streamlit`, `datascience-python`, `civis-jupyter-python3`

Facts marked "unverified" could not be confirmed from documentation and need a live test in Civis.

---

## 1. Where the docs differ from the brief

**Conclusion: the brief's architecture holds up. Twelve details need to change. None of them block the build.**

| # | Brief says | Docs say | Proposed fix |
|---|---|---|---|
| 1.1 | Deploy the Service with Civis's Flask Service image. | The image exists (`civisanalytics/civis-services-flask`), but it is stale. The newest tag, `0.1.0` (August 6, 2025), ships Python 3.12.11, Flask 3.1.1, gunicorn 22.0.0, and civis 2.7.1. The image does not install `requirements.txt` itself. Our repo must provide an executable `start_service.sh`, and the example script runs `pip install -r requirements.txt`, which downloads from PyPI on every start. | Use `civis-services-flask:0.1.0` with **no pip install at start**. The web app uses only what the image already has: Flask, gunicorn, and civis 2.7.1. This keeps the network rule intact (no PyPI calls). See section 8 and decision 1. |
| 1.2 | Network calls are limited to the Civis API, Civis file links, and GitHub. | The standard Flask Service pattern installs packages from PyPI at every start. | Same fix as 1.1. The scanner image already has every package we need, so the scanner makes no PyPI calls either. |
| 1.3 | Services are in scope as "affected." | Civis's February 2027 notice covers container scripts, Python scripts, Python notebooks, and **Streamlit**. It does not mention Flask, Shiny, or other Service images. Also, a new Service defaults to the Shiny image, not to a Python image. | Mark a Service as "affected" only when it uses `civis-services-streamlit` with a blank or `latest` tag. Mark all other Services "advisory." See decision 12. |
| 1.4 | The default-image rule is "blank or `latest` tag on a known Civis image." | Each object type stores its image differently. Python scripts have a `docker_image_tag` but **no image name field** (they always use `datascience-python`). Notebooks use `civis-jupyter-python3` and keep their tag until someone changes it. Custom scripts have no image fields; they use their template's backing script. | Known default images: `civisanalytics/datascience-python`, `civisanalytics/civis-jupyter-python3`, `civisanalytics/civis-services-streamlit`. For Python scripts, the image name is implied. For custom scripts, read the image from the backing script. If the backing script is unreadable, mark impact "unknown." **Changed in 17.8 (decided by Rob on November 11, 2026):** the image's current default tag and that tag's major part also count as the default image (`datascience-python` `9.1` or `9`, `civis-jupyter-python3` `5.1` or `5`, from `common/release.CURRENT_DEFAULT_TAGS`), because Civis saves the current tag on an object made with no tag. A patch tag or an older minor tag is still pinned. Streamlit has no known current tag. Changed again in 17.15: a list of tags per image, and a newer minor tag in the same major also counts. **Superseded by 17.20 (v0.1.2): only a blank or "latest" tag counts as the default image.** |
| 1.5 | The `feature_flags` fix is `client.users.list_me()["feature_flags"]` (from context.md). | `list_me` is itself removed in v3. The client's own warning says `client.users.get_me()["feature_flags"]`. | Use `get_me` in the fix guidance. |
| 1.6 | Seed rules with every removal in the changelog. | The changelog misses one breaking change. In v3, the default for `civis.utils.run_template(..., return_as=...)` changes from `"files"` to `"future"`. This is stated in the source (`utils/_jobs.py`), not in the changelog, and no warning is emitted for it. | Add rule `CV3-RUN-TEMPLATE-DEFAULT` at medium confidence. See decision 7. |
| 1.7 | The log scan is medium confidence because the changelog gives no exact warning text. | civis-python's source defines exact warning strings. All v3 deprecations raise `FutureWarning`, which Python shows by default. Since civis 2.9.3, every message contains "civis-python v3.0.0." | civis log matches can be **high** confidence evidence that the job used a removed feature on its last run. Python 3.15 log matches stay medium, because Python hides `DeprecationWarning` by default outside the main script. See decision 6. |
| 1.8 | The scanner job parameters include a schema name and a database credential. | Writing tables also needs a database. Civis has a "Database" parameter type that supplies the database name and credential together (`<NAME>_NAME`, `<NAME>_CREDENTIAL_ID`, and so on). | Replace "database credential" with one Database parameter, plus the schema name. |
| 1.9 | The `/` route must return quickly. | Confirmed. Platform checks for HTTP 200 on `/`, and the path can be changed with the `CIVIS_SERVICE_HEALTH_PATH` environment variable. | Add a `/healthz` route and set `CIVIS_SERVICE_HEALTH_PATH=/healthz`. `/` returns the page shell right away, and the scan summary loads in the browser afterward. |
| 1.10 | The Service sleeps after about one hour without traffic. | Confirmed for the "On Demand" plan. The idle time is not configurable. "Always On" Services are redeployed weekly with a new API key. A Service that does not start within one hour is terminated. | No change to the design. Never cache an API client for longer than one request cycle. The key changes on wake and on redeploy. |
| 1.11 | Workflows are scanned only to map which jobs they run. | Workflow YAML can define jobs inline (for example a `civis.scripts.python3` task with a `source` field). That code exists nowhere else. | Also scan inline code in workflow definitions. See decision 10. |
| 1.12 | No mention of hidden objects. | Workflow-created job copies and `read_civis` query jobs are "hidden" and only appear when listed with `hidden=True`. | Skip hidden objects, but count them in coverage. See decision 11. **Changed in 17.5:** hidden objects are skipped and not counted. |

Facts from the brief that the docs confirm:

- The Service's `CIVIS_API_KEY` belongs to the **Service owner**, not the viewer.
- Credentials attached to a Service or script appear as environment variables (`<NAME>_USERNAME`, `<NAME>_PASSWORD`, `<NAME>_ID`).
- Port 3838 is correct.
- civis-python 2.8.0 and later waits at least the `Retry-After` time on HTTP 429.
- Container scripts run with the API key of the user who runs them. The default `user_context` is `runner`.
- Deactivated users are included when listing with `account_status="all"`.

New facts the brief did not cover:

- **Viewer identity is available.** Civis adds `Civis-User-Id`, `Civis-Username`, and `Civis-User-Org-Id` headers to every request to a Service. We will use these to record who changed a checklist item.
- **Service environment variables are visible to anyone with read access to the Service.** Never put a token in them. The GitHub token stays a credential on the scanner job only.
- **Run outputs expire.** Files uploaded with `civis.io.file_to_civis` expire after 30 days by default. Pass `expires_at=None` for the CSV report.
- **Container scripts run for at most 5 days.**
- **No civis-python v3 prerelease exists yet.** The latest release is 2.10.1 (October 6, 2026), and v3.0.0 is scheduled for February 2027. "Test against v3" is blocked until a release candidate is published.

### Can a Service's API key create, update, and run a container script?

**Conclusion: probably yes, but it is unverified. Design so that the app only needs to *run* an existing job.**

- Civis documents no scope limit on the key injected into a Service. The key is the owner's, so it should have the owner's permissions.
- API key scopes do exist, but only for keys a user creates by hand.
- Proposed design: the admin creates the scanner container script once, following the README. The Service gets its job ID through a `SCANNER_JOB_ID` environment variable.
- The app then calls only `post_containers_runs` (start), `get_containers_runs` and `list_containers_runs` (status), log reads, and run output reads. It never creates or edits scripts. See decision 2.
- TESTING.md will include a one-time check that the deployed Service can start the scanner job.

---

## 2. Endpoints by object type

**Conclusion: every object type can be inventoried and its code retrieved with documented civis-python methods.**

Only 5 of the methods we need are renamed in v3:

| v2 name | v3 name |
|---|---|
| `users.list_me` | `users.get_me` |
| `scripts.list_python3_git` | `scripts.get_python3_git` |
| `notebooks.list_git` | `notebooks.get_git` |
| `notebooks.list_update_links` | `notebooks.get_update_links` |
| `workflows.list_git` | `workflows.get_git` |

The scanner uses the `get_*` names, which exist from civis 2.8.0. Every other method we use keeps its name in v3.

All list calls use `iterator=True`, `limit=50` (the maximum for most list endpoints), and `archived="false"`. Field names below are as civis-python returns them (snake_case).

| Object type | List | Detail | How we get the code | Image and git fields | Log scan |
|---|---|---|---|---|---|
| Python script | `scripts.list(type="python3")` | `scripts.get_python3(id)` | `source` field. If git-backed, `scripts.get_python3_git(id)` gives the repo, ref, and path, and we fetch from GitHub. | `docker_image_tag` only; the image name is always `datascience-python` | `scripts.list_python3_runs_logs(id, last_run.id)` |
| Container script | `scripts.list(type="containers")` | `scripts.get_containers(id)` | `docker_command` text. If `repo_http_uri` is set, fetch from GitHub at `repo_ref` and scan every `.py` file up to a file cap. | `docker_image_name`, `docker_image_tag`, `repo_http_uri`, `repo_ref`, `git_credential_id` | `scripts.list_containers_runs_logs(id, last_run.id)` |
| Custom script | `scripts.list_custom()` | `scripts.get_custom(id)` | `from_template_id`, then `templates.get_scripts(template_id)` to get the backing `script_id`, then fetch that script as above (cached per template). If the backing script is unreadable, use `code_preview`. | Taken from the backing script | `scripts.list_custom_runs_logs(id, last_run.id)` |
| Notebook | `notebooks.list()` | `notebooks.get(id)` | Download the `.ipynb` from `notebook_url` (a time-limited Civis file link) and scan the code cells. If git-backed, use `git_repo_url`, `git_ref`, and `git_path`. | `docker_image_name`, `docker_image_tag` | No log scan. Scan saved cell outputs for warning text instead (see decision 13). |
| Service (including Streamlit) | `services.list()` | `services.get(id)` | Services have no inline code. Fetch from GitHub with `git_repo_url`, `git_repo_ref`, and `git_path_dir`. | `docker_image_name`, `docker_image_tag`; `current_deployment` | `services.list_deployments_logs(id, current_deployment.deployment_id)` |
| Workflow | `workflows.list()` | `workflows.get(id)` | Parse the `definition` YAML. `civis.run_job` tasks reference `input.job_id`. `civis.workflows.execute` references `input.workflow_id`. Inline script tasks (`civis.scripts.python3`, `civis.scripts.container`, `civis.scripts.custom`) carry code in `input`. | None on the workflow itself | None. Referenced jobs are scanned as jobs. |
| Archived job in an active workflow | Found through workflow references | `jobs.get(id)`, then the type-specific `get_*` | Same as its type | Same as its type | Same as its type |
| Users | `users.list(account_status="all", limit=10000)` once per scan (the code pages with limit 1000; since 17.5, `account_status="active"` on HTTP 403 or 404) | `users.get_me()` for the scanning user | n/a | n/a | n/a |
| Cross-check | `jobs.list()` | n/a | n/a | n/a | n/a |

Notes:

- **Last run.** `last_run` (id, state, finished_at) comes back on the detail response, so finding the most recent run costs no extra call. Log endpoints return up to 10,000 lines per call and page with `last_id`.
- **Rows from scan context.** Owner name, deactivated flag, and Civis URL come from the users list and the object ID.
- **To confirm in phase 2:** which field marks a Python script as git-backed (so we can skip `get_python3_git` for inline scripts), and whether `hidden=True` returns hidden items only or all items.
- **Unparseable code.** The scanner parses code with Python 3.14's `ast` module. Files that do not parse fall back to regex rules and are recorded in coverage as "partial."
- **GitHub.** We use the REST API: one tarball or tree request per repo and ref, cached for the whole scan. Non-GitHub hosts are marked "not scanned, review manually" (see decision 14).
- **Fetched code stays in memory.** Code from GitHub and notebooks is held in memory, or in a temporary directory deleted when the run ends. It is never written to run outputs, tables, or logs.
- **Writing results.** We use `civis.io.dataframe_to_civis` for tables, and `civis.io.file_to_civis` plus `scripts.post_containers_runs_outputs(..., "File", file_id)` for the CSV.

---

## 3. Repo layout

**Conclusion: one repo with three Python packages (`scanner`, `app`, `common`). Both Civis objects clone the same repo to `/app` and run from there.**

```
python-migration-scanner-for-civis-by-ed/
  scanner/                  Container script entry point: python -m scanner
    __main__.py             Reads job parameters, runs a live scan or a dry run
    config.py               Job parameters from environment variables
    runner.py               One scan from start to finish
    process.py              Per object: code retrieval, rules, log scan
    inventory/              One module per object type (python3, containers, custom,
                            dbt, notebooks, services, workflows, users), plus base.py
                            for shared helpers and __init__.py for build_inventory()
    retrieval/              Inline code (code.py), notebook download, GitHub fetch,
                            http.py (SafeHttp and its host allow list), tempdir.py
    logs.py                 Log scan (most recent run only)
    engine.py               Runs AST and regex rules over code and log text
    checkpoint.py           Resume by run ID
    output.py               Table writes (Civis and SQLite), CSV run output
    ratelimit.py            Shared request budget across worker threads
    scan_log.py             The scanner's only log writer (structured lines)
    synthetic/              Made-up Civis instance, client, and HTTP for dry runs
                            and tests; preview.py seeds the local app preview
  app/                      Flask Service: gunicorn "app:create_app()"
    __init__.py             create_app()
    pages.py                Routes: Overview, Scan history, Inventory, Findings and
                            checklist, Setup, test summary, CSV download, the
                            "Set up results storage" POST, /healthz, /api/scan-status
    services.py             Connects pages to the Civis or local data layer
    views.py                Pure shaping of rows for templates
    settings.py             Service environment variables
    job_settings.py         Results database, credential, and schema from the scanner job
    setup.py                The Setup page's ten read-only checks
    summary.py              The test summary, built from an allow list
    security.py             Headers, CSP, CSRF, safe JSON and links
    local.py                Local preview on 127.0.0.1 (python -m app.local)
    backends/               base.py, civis_backend.py (civis 2.7.1 calls only),
                            local_backend.py (dry-run files), cache.py
    templates/
    static/                 Vendored CSS, JS, fonts, and the logo. No CDN links.
  common/                   Shared by both. Must stay compatible with Python 3.12
                            (Service image) and 3.14 (scanner image).
    rules/
      civis_v3.yaml
      python315.yaml
    rule_loader.py          Loads and validates the YAML rule files. (Not rules.py,
                            which would clash with the rules/ folder.)
    sql.py                  Validated, escaped SQL literals and identifiers
    models.py               Object, Finding, CoverageItem, ChecklistEntry
    schema.py               Table definitions and column names
    urls.py                 Civis URL builders
    release.py              What the README sets: pinned images (from the requirements
                            files), repository URL, command, resources, release tags
    redact.py               Redacting log filter
    retention.py            RETENTION_DAYS cleanup
    disclaimer.py           The one disclaimer string used everywhere
    version.py
  tools/
    build_civis_api_fixture.py  Builds the civis 2.7.1 API list from the civis wheel
  tests/
    fake_civis.py           Re-exports the synthetic client from scanner/synthetic/
    fixtures/               The civis 2.7.1 API list
    test_rules.py, test_engine.py, test_inventory.py, test_retrieval.py,
    test_output_and_runs.py, test_app.py, test_security.py, test_deploy.py, ...
    test_civis_271_compat.py  Fails if app/ or common/ calls a civis method missing from 2.7.1
  docker/
    scanner.Dockerfile      FROM the pinned scanner image by digest. Local testing only.
    service.Dockerfile      FROM the pinned Flask image by digest. Local testing only.
    check_image.py          Fails a build if image versions differ from the requirements
                            files, or if adding pytest changes a package
  docs/
    PLAN.md
  .githooks/pre-commit      Blocks Context/ files and likely secrets
  start_service.sh          Run by the Flask image's entrypoint. Execs gunicorn on port 3838.
  requirements-scanner.txt  Pins matching the scanner image (documentation and local tests)
  requirements-service.txt  Pins matching the Flask image
  requirements-dev.txt      Local Python 3.14 environment (scanner pins, Flask, pytest)
  requirements-dev-service.txt  Local Python 3.12 environment (Service pins, pytest)
  README.md  TESTING.md  SECURITY.md  CLAUDE.md  LICENSE  NOTICE
  .env.example  .gitignore  .gitattributes  .dockerignore
```

---

## 4. How the web app and the scanner job connect

**Conclusion: the app and the scanner never talk to each other directly. They share two things: the scanner job in Civis, which the app starts and watches through the API, and the result tables in the client's schema, which the scanner writes and the app reads.**

| Action | How it works |
|---|---|
| **Find the scanner job** | The admin creates the scanner container script once, then sets these Service environment variables: `SCANNER_JOB_ID`, `RESULTS_DATABASE`, `RESULTS_SCHEMA`. None of them are secret. **Changed November 4, 2026 (17.2, Part B):** only `SCANNER_JOB_ID` remains; the app reads the results database, credential, and schema from the scanner job's parameters. |
| **Launch a scan** | "Run scan" calls `scripts.post_containers_runs(SCANNER_JOB_ID)`. The scan uses the parameters saved on the job. Before starting, the app checks `list_containers_runs` and refuses to start a second scan while one is queued or running. The run executes as the Service owner (the Robot user), because the app's key belongs to that user. |
| **Show progress** | The scanner writes a short structured log line about every 30 seconds, for example `PROGRESS phase=code objects_done=420 objects_total=2000`. The browser polls `/api/scan-status` every 15 seconds. The app reads the run state (`get_containers_runs`) and the newest log lines (`list_containers_runs_logs`) and caches the answer for 10 seconds. These are cheap read calls, and they create no query runs. |
| **Read results** | After a run succeeds, the app loads that run's rows from `scan_runs`, `objects`, `findings`, and `coverage` with `civis.io.read_civis_sql(..., return_as="list")`. It caches them in memory by run ID; a finished run never changes. Filtering and search happen in Python, not in SQL. |
| **Download CSV** | Links to the CSV run output file (`list_containers_runs_outputs`, then `files.get` for a download URL). This needs no query. |
| **Write checklist status** | `checklist_status` is **append-only**. Each change inserts a row: object ID, rule ID, status, changed by (from the `Civis-Username` header), and changed at. The current status is the newest row per object and rule. Users change several items, then click "Save"; one save runs one `civis.io.query_civis` insert. The scanner only inserts "open" rows for object and rule pairs that have no row yet. Neither side ever updates or deletes. **Every value in an insert is validated and escaped, including values from Civis request headers** (see section 9, additional requirements). |
| **Health and sleep** | `/healthz` returns 200 without calling Civis. If the Service sleeps during a long scan, nothing is lost, because all state lives in the run and the tables. |
| **Who can see what** | Every viewer sees what the Robot user can see. That includes the names, owners, and links of private objects. Access to the app is controlled by Civis sharing on the Service. **Share it with Civis admins only.** The README and a short note on the landing page say so. See decision 4. |

Each `read_civis_sql` and `query_civis` call starts a query run, and Civis limits those separately (see section 5). That is why reads are cached per run ID and checklist writes are batched.

---

## 5. Estimated scan runtime and default concurrency

**Conclusion:** at a safe share of the rate limit, expect about **20 minutes for 500 objects, 70 minutes for 2,000, and 5.5 hours for 10,000**.

**Updated November 6, 2026 (17.6):** the count of active scripts sets the time, not the count of scripts. Inventory lists every script (a few minutes on its own: in the first live test the custom script list took 327 seconds for 112 pages, and the other lists about 1 second per page or less), then reads only the Python, container, custom, and dbt scripts that ran or changed in the `LOOKBACK_DAYS` window, plus every notebook, Service, and workflow. The estimates below now apply to those objects. For example, the live test's organization listed about 11,000 script rows (4,763 of them template copies of custom scripts), of which 291 (30 days), 376 (200 days), or 422 (365 days) ran or changed in the window, not counting template copies. The check script estimated a whole scan at about 17, 19, and 20 minutes for those windows at the default budget, against over 2 hours of inventory alone before this change.

- **Default max concurrency: 4 worker threads**, plus a shared request budget of **500 requests per 5 minutes** (half the published limit).
- **The rate limit, not concurrency, sets the speed.** More threads do not make a scan faster once the budget is in use.

**Published limit** (Civis support, "API Basics"): "API requests are limited to 1000 general requests or 100 Run-creating requests per 300 seconds." Civis returns HTTP 429 when the limit is exceeded and reports the current limit in the `X-RateLimit-Limit` and `X-RateLimit-Remaining` headers. The article says the limit is subject to change. Separate limits per endpoint are not published.

**Why a budget below the limit:**

- The scanner, the web app, and any production jobs that run as the Robot user all share one budget.
- A scan that uses the whole limit could cause 429 errors in those other jobs.
- The scanner also reads `X-RateLimit-Remaining` (`response.calls_remaining`) and slows down further if it drops below 20 percent.

**Calls per object (estimate, to be measured in phase 7):**

| Step | General API calls |
|---|---|
| Listing (50 per page) | about 0.02 |
| Detail (`get_*`) | 1 |
| Extra lookups (git settings, template, workflow references) | about 0.5 on average |
| Log read for objects that ran in the lookback window | about 1 (most logs fit in one call) |
| Checkpoint and output writes, amortized | about 0.2 |
| **Total** | **about 3 per object** |

**Added November 2, 2026 (17.1):** one more call for each active workflow (`workflows.get_git`), and up to two more for each git-backed Python script or workflow whose own file is read through Civis (the commits list, skipped for a commit SHA ref, and the file). Without a GitHub token, the normal setup, every git-backed Python script is read this way. In an organization with few git-backed objects the totals below barely change; one where most Python scripts are git-backed should expect about 2 more calls for each of them.

Notebook file downloads and GitHub requests do not count against the Civis API limit. GitHub allows 5,000 requests per hour with a token, and we make one request per repo and ref.

| Objects | Calls (about) | At the 500 per 5 min budget (default) | At the full 1,000 per 5 min limit |
|---|---|---|---|
| 500 | 1,500 | about 20 minutes | about 10 minutes |
| 2,000 | 6,000 | about 70 minutes | about 35 minutes |
| 10,000 | 30,000 | about 5.5 hours | about 2.75 hours |

These times include about 5 to 20 minutes of fixed overhead: listing, the user list, and table writes.

**Run-creating limit (100 per 5 minutes):**

- The scanner creates runs only when it writes tables.
- It checkpoints every 500 objects or every 10 minutes, whichever comes first. That uses fewer than 10 runs per checkpoint.
- A 10,000-object scan uses about 150 run-creating calls in total.

---

## 6. Python 3.15 rules (approved)

**Conclusion:**

- **Ship 25 rules: 24 source rules plus one log rule.** The original 23 source rules are high or medium confidence, with low false-positive risk. `PY315-PINNED-PACKAGE-INSTALL` was added at approval as a low-confidence advisory.
- **Leave out 7 changes.** They are too noisy, test-only, or warnings rather than breakage.
- **Do not flag two things that look deprecated but are not:** `locale.getdefaultlocale` (no longer deprecated in 3.15) and `re.match` (soft-deprecated only, with no removal planned).

The three most likely to appear in data and ETL code are `strptime` without a year, `load_module()`, and positional arguments to `sqlite3.connect`.

Most of these changes have warned since 3.13 or 3.14. But Python hides `DeprecationWarning` by default unless the call is in the main script or a notebook cell. So logs miss most of them, and source rules matter most.

| Rule ID | Change in 3.15 | Detection method | Confidence | False-positive risk | Ship? |
|---|---|---|---|---|---|
| PY315-STRPTIME-NO-YEAR | `strptime` raises `ValueError` when the format has `%d` but no `%Y`, `%y`, or `%G`. Applies to `datetime`, `date`, and `time.strptime`. | AST: a `strptime` call whose format argument is a string literal (or a module-level string constant) with `%d` and no year directive | High | Low | Yes |
| PY315-LOAD-MODULE | `Loader.load_module()` removed; the import system no longer calls it | AST: a `.load_module(` call, or a class that subclasses an importlib Loader and defines only `load_module` | High | Low | Yes |
| PY315-ZIPIMPORT-LOAD-MODULE | `zipimporter.load_module()` removed | AST: `zipimporter(...).load_module(` | High | Low | Yes |
| PY315-SQLITE-CONNECT-POSITIONAL | `sqlite3.connect` accepts only `database` positionally | AST: `sqlite3.connect` called with more than one positional argument | High | Low | Yes |
| PY315-SQLITE-METHOD-KEYWORDS | `create_function`, `create_aggregate`, `set_authorizer`, `set_progress_handler`, `set_trace_callback`: leading parameters are now positional-only | AST: those methods called with the old keyword names (`name`, `narg`, `func`, `n_arg`, `aggregate_class`, `authorizer_callback`, `progress_handler`, `trace_callback`) | Medium | Low | Yes |
| PY315-ARGPARSE-DEST | `add_argument('-f', '-foo')` now sets `dest` to `foo` instead of `f`. This breaks silently. | AST: `add_argument` with a one-dash short option and a one-dash long option, no `--` option, and no `dest=` | High | Low | Yes |
| PY315-SRE-MODULES | `sre_compile`, `sre_constants`, `sre_parse` removed | AST: import | High | Low | Yes |
| PY315-GLOB-GLOB0-GLOB1 | `glob.glob0` and `glob.glob1` removed | AST: attribute or import | High | Low | Yes |
| PY315-CGI-HANDLER | `http.server.CGIHTTPRequestHandler` and `--cgi` removed | AST: name or import. Regex: `http.server --cgi` in commands | High | Low | Yes |
| PY315-RESOURCES-FILES-PACKAGE | `importlib.resources.files(package=...)` keyword removed | AST: `files(` called with `package=` | High | Low | Yes |
| PY315-PATH-IS-RESERVED | `PurePath.is_reserved()` removed | AST: an `.is_reserved()` call. The `ipaddress` attribute is a property and is never called, so it does not match. | High | Low | Yes |
| PY315-PLATFORM-JAVA-VER | `platform.java_ver()` removed | AST | High | Low | Yes |
| PY315-CTYPES-SETPOINTERTYPE | `ctypes.SetPointerType` removed | AST | High | Low | Yes |
| PY315-SYSCONFIG-CHECK-HOME | `sysconfig.is_python_build(check_home=...)` removed | AST | High | Low | Yes |
| PY315-RLOCK-ARGS | `threading.RLock()` no longer accepts arguments | AST: `RLock(` called with any argument | High | Low | Yes |
| PY315-CO-LNOTAB | `codeobject.co_lnotab` removed | AST: `.co_lnotab` | High | Low | Yes |
| PY315-MODULE-CACHED | Module `__cached__` is no longer set | AST: the name `__cached__` | High | Low | Yes |
| PY315-TYPING-NAMEDTUPLE-KWARGS | `NamedTuple("P", x=int)` keyword syntax removed | AST | High | Low | Yes |
| PY315-TYPING-TYPEDDICT-NO-FIELDS | `TypedDict("TD")` and `TypedDict("TD", None)` removed | AST | High | Low | Yes |
| PY315-TYPING-NO-TYPE-CHECK-DECORATOR | `typing.no_type_check_decorator` removed | AST | High | Low | Yes |
| PY315-BYTESTRING-STAR-IMPORT | `ByteString` dropped from `__all__` of `collections.abc` and `typing` | AST: `from collections.abc import *` or `from typing import *`, together with use of `ByteString` | High | Low | Yes |
| PY315-WAVE-MARKERS | `getmark`, `setmark`, `getmarkers` removed from `wave` | AST: those method calls in a file that imports `wave` | Medium | Low | Yes |
| PY315-RLIMIT-NEGATIVE | `resource.RLIM_INFINITY` is always positive. Passing a negative limit is deprecated. | AST: `setrlimit` or `prlimit` with a negative literal, or `RLIM_INFINITY` compared to a negative number | Medium | Low | Yes (low severity) |
| PY315-PINNED-PACKAGE-INSTALL | Runtime installs with exact pins (`==`) or upper bounds often have no Python 3.15 wheel and fail to install. Added at approval. | Regex on container commands, notebook `!pip` and `%pip` cells, and `requirements.txt`, `pyproject.toml`, and `Dockerfile` in git repos. Fires only on objects that run on a Civis default image. Always advisory, low severity. Fix: confirm each pinned version supports Python 3.15, or loosen the pin. | Low | Medium | Yes |
| PY315-LOG-DEPRECATION | Any of the above, seen as a warning in a run log | Regex on log text for warnings that say "removed in Python 3.15", "slated for removal in Python 3.15", "will become an error in Python 3.15", "keyword-only ... in Python 3.15", or the `strptime` leap-day message. `locale.getdefaultlocale` is excluded. | Medium | Low | Yes |
| (none) | AST node constructors reject missing or unknown arguments | AST: compare `ast.<Node>(...)` arguments with `_fields` | Medium | Medium | No. Rare in data code; the log rule covers it. |
| (none) | `mmap.resize` removed on some platforms | AST: `.resize(` (receiver type unknown) | Low | Medium | No |
| (none) | Unclosed `ElementTree.iterparse` emits `ResourceWarning` | AST | Medium | Medium | No. A hidden warning, not breakage. |
| (none) | `base64.urlsafe_b64decode` no longer requires padding | AST: only calls inside `try` blocks that catch `binascii.Error` | Low | High | No |
| (none) | `assertWarns` no longer swallows unmatched warnings | AST | High | Low | No. Test code only. |
| (none) | UTF-8 is the default encoding for `open()` (PEP 686) | AST: `open` without `encoding=` | Low | High | No. Civis containers already run Linux with a UTF-8 locale, so nothing changes. |
| (none) | `ContextDecorator` on generator or async functions stays open across iteration | AST | Low | High | No |

---

## 7. civis-python v3 rules (approved)

**Conclusion: ship 33 rules.** (34 since 17.16.)

- **11 for removals:** the 8 non-rename changelog items, with the four removed classes getting one rule each.
- **1 for the undocumented `run_template` default change.**
- **19 renames:** one rule per `list_*` to `get_*` rename, generated from one table in `civis_v3.yaml`.
- **1 for unpinned civis installs.**
- **1 log rule.**

The 19 renames match the changelog exactly. I also rebuilt the list from the client's own code and the bundled API spec, and the two agree.

### Removals and behavior changes

| Rule ID | What breaks in v3 | Detection method | Confidence | Fix guidance |
|---|---|---|---|---|
| CV3-USE-PANDAS | `use_pandas` keyword removed from `civis.io.read_civis` and `read_civis_sql` | AST: those calls with `use_pandas=` | High | Use `return_as="pandas"`. |
| CV3-DEFAULT-CREDENTIAL | `APIClient.default_credential` removed | AST: `.default_credential` attribute | High | Use `client.default_database_credential_id`. |
| CV3-GET-DATABASE-CREDENTIAL-ID | `APIClient.get_database_credential_id` removed, with no replacement | AST: `.get_database_credential_id(` | High | Use `default_database_credential_id`, or look up the credential ID once and pass it explicitly. |
| CV3-FEATURE-FLAGS | `APIClient.feature_flags` removed | AST: `.feature_flags` attribute (the dictionary key `["feature_flags"]` does not match) | Medium | Use `client.users.get_me()["feature_flags"]`. |
| CV3-PARALLEL | `civis.parallel` removed | AST: imports of or attribute access on `civis.parallel` | High | Migrate to `CivisFuture`. |
| CV3-ML | `civis.ml` removed (CivisML templates in Platform are unaffected) | AST: imports of or attribute access on `civis.ml` | High | Pin `civis<3`, or move to CivisML templates. |
| CV3-CONTAINERFUTURE | `ContainerFuture` removed | AST: name or import | High | Use `CivisFuture`, which now supports `.cancel()` and `max_retries`. |
| CV3-SERVICECLIENT | `ServiceClient` removed, with no replacement | AST: name or import | High | Call the Service over HTTP directly. |
| CV3-POLLABLERESULT | `PollableResult` becomes private (`_PollableResult`) | AST: name or import | High | Use `CivisFuture`. |
| CV3-CIVISASYNCRESULTBASE | `CivisAsyncResultBase` becomes private | AST: name or import | High | Use `CivisFuture`. |
| CV3-RUN-TEMPLATE-JSONVALUE | `JSONValue` parameter of `civis.utils.run_template` removed | AST: `run_template` with `JSONValue=` or a third positional argument | High (AST and log), Medium (regex fallback) | Use `return_as="JSONValue"`. |
| CV3-RUN-TEMPLATE-DEFAULT | Default `return_as` of `run_template` changes from `"files"` to `"future"`. Not in the changelog; stated in the civis-python source. | AST: `run_template` with neither `return_as=` nor `JSONValue` | Medium | Pass `return_as="files"` to keep current behavior. |
| CV3-CIVIS-TO-CSV-UNQUOTED | `unquoted` argument of `civis.io.civis_to_csv` removed; deprecated in civis-python 2.11.0 | AST: `civis_to_csv` with `unquoted=` or an 11th positional argument; regex names `civis_to_csv`; log: the 2.11 FutureWarning | High (AST and log), Medium (regex fallback) | Remove the argument; it has no effect. (added in 17.16) |
| CV3-UNPINNED-INSTALL | Code that installs civis at run time without an upper bound gets v3 in February, **even on a custom or pinned image** | Regex on container commands, notebook `!pip`/`%pip` cells, and `requirements.txt` and `pyproject.toml` in git repos: `civis` with no version or with no `<3` bound | Medium | Pin `civis>=2.8,<3` until the code is updated. |
| CV3-LOG-FUTUREWARNING | Any removed feature used on the last run | Regex on log text: `FutureWarning: .*civis-python v3\.0\.0`. The method name is parsed from ``The method name ``<client>.X.Y`` is deprecated``. The unrelated `tables/:id/refresh` warning is excluded. | High (see decision 6) | Shown per matched feature |

### Full `list_*` to `get_*` rename list (one rule each, ID `CV3-RENAME-<ENDPOINT>-<METHOD>`)

Detection is AST: a call to `<anything>.<endpoint>.<old_name>(`. All are high confidence, except `endpoints.list` and `notifications.list`, which are medium because `.list(` is a common name. Fix guidance is "rename to the v3 name; the arguments are unchanged."

| # | v2 name (removed in v3) | v3 name |
|---|---|---|
| 1 | `client.clusters.list_kubernetes_instance_configs_historical_graphs` | `client.clusters.get_kubernetes_instance_configs_historical_graphs` |
| 2 | `client.clusters.list_kubernetes_instance_configs_historical_metrics` | `client.clusters.get_kubernetes_instance_configs_historical_metrics` |
| 3 | `client.databases.list_advanced_settings` | `client.databases.get_advanced_settings` |
| 4 | `client.endpoints.list` | `client.endpoints.get` |
| 5 | `client.git_repos.list_refs` | `client.git_repos.get_refs` |
| 6 | `client.groups.list_child_groups` | `client.groups.get_child_groups` |
| 7 | `client.models.list_schedules` | `client.models.get_schedules` |
| 8 | `client.notebooks.list_update_links` | `client.notebooks.get_update_links` |
| 9 | `client.notebooks.list_git` | `client.notebooks.get_git` |
| 10 | `client.notifications.list` | `client.notifications.get` |
| 11 | `client.predictions.list_schedules` | `client.predictions.get_schedules` |
| 12 | `client.reports.list_git` | `client.reports.get_git` |
| 13 | `client.scripts.list_sql_git` | `client.scripts.get_sql_git` |
| 14 | `client.scripts.list_javascript_git` | `client.scripts.get_javascript_git` |
| 15 | `client.scripts.list_python3_git` | `client.scripts.get_python3_git` |
| 16 | `client.scripts.list_r_git` | `client.scripts.get_r_git` |
| 17 | `client.usage.list_llm_organization_summary` | `client.usage.get_llm_organization_summary` |
| 18 | `client.users.list_me` | `client.users.get_me` |
| 19 | `client.workflows.list_git` | `client.workflows.get_git` |

### Pending renames (not active yet)

civis-python already contains code to rename 37 more methods, all `list_*_shares` methods plus `search.list`. The renames only switch on when Civis changes its API so those endpoints return a single object instead of a list. They are not in the v3 changelog, and calling them today raises no warning.

**Decision: left out for now (decision 9). Revisit when a civis 3.0 release candidate is published.** At the same time, re-check `CV3-RUN-TEMPLATE-DEFAULT` against that release candidate (decision 7).

---

## 8. Docker images and versions to pin

**Conclusion: pin Civis's own public images by exact tag. We build and publish no image of our own.**

| Use | Image and tag | What is inside | Why |
|---|---|---|---|
| Scanner job | `civisanalytics/datascience-python:9.2.0` (November 9, 2026) | Python 3.14.10, civis 2.11.0, pandas 3.1.1, PyYAML 6.0.3, requests 2.34.2 | Includes every package the scanner needs, so the scanner installs nothing at run time. The exact tag never changes, so the February update does not affect it. (changed in 17.16) |
| Web app Service | `civisanalytics/civis-services-flask:0.1.0` (August 6, 2025) | Python 3.12.11, Flask 3.1.1, gunicorn 22.0.0, civis 2.7.1 | Civis's supported Flask image. With no pip install at start, the app is limited to these packages, which is enough. The app calls no renamed v2 or v3 methods. |
| v3 compatibility test | Local image: `datascience-python:9.2.0` plus `civis==3.0.0rcN` once a release candidate is on PyPI. Later, the first Civis image that ships Python 3.15 and civis v3. | n/a | Lets us confirm the scanner runs unchanged after the update, before clients need to rescan. (changed in 17.16) |

How each object runs:

- **Scanner job.** Docker command: `cd /app && python -m scanner`. Repo ref: a release tag of this repo, for example `v1.0.0`, never `main`.
- **Service.** Repo ref: the same release tag. Path left blank. `start_service.sh` runs `exec gunicorn --bind "0.0.0.0:${CIVIS_SERVICE_PORT:-3838}" --worker-class gthread --workers 2 --threads 4 --timeout 120 "app:create_app()"`. **Changed October 22, 2026 (16.21):** it was two sync workers with gunicorn's 30-second default timeout. Each of the two worker processes keeps its own result cache; the four threads in a worker share it.
- **Local testing.** The two Dockerfiles in `docker/` are `FROM` these exact images by digest (tag in a comment) and are used only for local tests (section 16).
- **Requirements files.** They record the versions inside each image, so tests run against the same versions.
- **Image digests.** Recorded in the README (linux/amd64): `civis-services-flask:0.1.0` is `sha256:e8d7a631ab46598caa6735e2dd657763c95eb5c76af7a57510f3d2370f02a20f` (October 13, 2026), and `datascience-python:9.2.0` is `sha256:8a5a9fb50b93cdcd5280acf170ca9d7b1bcfdd9c9d50e13decdd1a18ef5b2956` (November 19, 2026). (changed in 17.16)

**How the Flask image starts (checked October 22, 2026, from the image pulled by digest).**

- `docker image inspect` shows no `ENTRYPOINT`, `CMD ["/bin/sh", "-c", "./entrypoint.sh"]`, no working directory (so `/`), and the root user.
- The image's `/entrypoint.sh` (fixed in the image) is a bash script that runs `set -e`, then `cd "${APP_DIR}/${REPO_PATH_DIR}"`, exits with an error if `start_service.sh` is missing there, and otherwise runs `./start_service.sh`. Civis sets `APP_DIR` to the clone folder and `REPO_PATH_DIR` to the Service's path, which we leave blank.
- So `start_service.sh` sits at the repo root, is run directly (not through `sh`), and needs a shebang, the executable bit, and LF line endings. `tests/test_deploy.py` checks all three.
- The image also has a `/requirements.txt` (`flask~=3.0`, `gunicorn~=22.0`, `civis~=2.2`) that it does not install itself. Our start script installs nothing.
- Installed versions: Python 3.12.11, pip 25.2, Flask 3.1.1, gunicorn 22.0.0, civis 2.7.1, PyYAML 6.0.2, requests 2.32.4, on Debian 12. PyYAML 6.0.2 was unconfirmed before and is now pinned in `requirements-service.txt`.
- The scanner image (`datascience-python:9.2.0`, checked November 19, 2026, from the image pulled by digest) has `CMD ["python3"]`, runs as root, and has Python 3.14.10, civis 2.11.0, pandas 3.1.1, PyYAML 6.0.3, and requests 2.34.2. It has no Flask, so the web app tests skip inside it and run in the Service image instead. (changed in 17.16)

---

## 9. Decisions and additional requirements

**Conclusion: all 16 open questions were answered on October 9, 2026. The plan is approved with the choices below, one added rule, and four added requirements.**

| # | Question | Decision |
|---|---|---|
| 1 | Service image | `civis-services-flask:0.1.0` as is. No package installs at start. |
| 2 | App permissions | The app only runs the scanner job the admin creates. It never creates or edits container scripts. |
| 3 | Scan settings in the app | "Run scan" uses the parameters saved on the scanner job. |
| 4 | App audience | Civis admins only. The README and a short note on the landing page say so. |
| 5 | Request budget | Scanner parameter, default 500 requests per 5 minutes. Default max concurrency 4. |
| 6 | civis log confidence | civis-python log matches are high confidence. Python 3.15 log matches stay medium. |
| 7 | Undocumented v3 change | Ship `CV3-RUN-TEMPLATE-DEFAULT` at medium confidence. Re-check it against the first civis 3.0 release candidate. |
| 8 | Unpinned installs | Ship `CV3-UNPINNED-INSTALL`. Read `requirements.txt`, `pyproject.toml`, and `Dockerfile` from git repos. |
| 9 | Pending renames | Leave the 37 pending renames out. Revisit when a civis 3.0 release candidate is published. |
| 10 | Workflow inline code | Scan it. |
| 11 | Hidden objects | Skip them, but count them in coverage. **Changed on November 5, 2026 (17.5):** skip them, and do not count them. |
| 12 | Service impact | Only Streamlit Services on a blank or `latest` tag are "affected." All other Services are "advisory." |
| 13 | Notebook logs | No deployment log scan. Check saved cell outputs in the `.ipynb` file instead. |
| 14 | Non-GitHub repos | Mark them "not scanned, review manually." |
| 15 | Active workflow | Any workflow that is not archived. |
| 16 | Python 3.15 rules | Section 6 ship list approved, plus the new rule `PY315-PINNED-PACKAGE-INSTALL`. |

### Additional requirements

1. **civis 2.7.1 compatibility.** The app runs on civis 2.7.1, and the `get_*` method names exist only from civis 2.8.0. Code in `app/` and `common/` may only call civis methods and arguments that exist in 2.7.1. A unit test fails if `app/` or `common/` calls a civis method missing from 2.7.1. The scanner runs on civis 2.10.0 and uses the `get_*` names, so it can run on v3 later.
2. **No CDN links.** Every front-end library (JavaScript, CSS, fonts) is vendored into `app/static/`. Viewers on locked-down networks must still get a working app.
3. **Safe checklist inserts.** Every value in a checklist insert is validated and escaped, including values from Civis request headers. `civis.io.query_civis` sends plain SQL text and does not support bound parameters, so values are validated against strict patterns (numeric IDs, known rule IDs, the three status values) and string values are escaped as SQL literals.
4. **Code never leaves memory.** Code fetched from GitHub or from notebooks stays in memory, or in a temporary directory that is deleted when the run ends. It is never written to run outputs, tables, or logs.

### To revisit when a civis 3.0 release candidate is published

- Re-check `CV3-RUN-TEMPLATE-DEFAULT`.
- Decide whether to add the 37 pending `list_*_shares` and `search.list` renames.
- Run the scanner's unit tests and a live scan against the release candidate.

---

## 10. Implementation notes (Phase 2)

**Conclusion: Phase 2 needed these choices that the approved plan did not cover. All were approved on October 13, 2026, with the changes to 10.4, 10.5, and 10.6 shown below.**

| # | Choice | Why |
|---|---|---|
| 10.1 | The rule loader is `common/rule_loader.py`, not `common/rules.py`. | A module and a folder named `rules` in the same package clash on import. |
| 10.2 | The civis 2.7.1 check is static. `tools/build_civis_api_fixture.py` reads the civis 2.7.1 wheel's typed stub (`client.pyi`) and the `civis.io` and `civis.utils` source, without running them, into `tests/fixtures/civis_2_7_1_api.json`. | Keeps one local environment. The test checks endpoint methods, `civis.io` and `civis.utils` functions, and keyword arguments. |
| 10.3 | SQL string values reject backslashes and control characters instead of escaping them. Single quotes are doubled. | Redshift treats a backslash in a literal as an escape character and PostgreSQL does not, so no single escape is safe on both. Civis user names do not normally contain backslashes. |
| 10.4 | `scripts.get_python3_git` is called for every Python script. Approved: completeness matters more than the extra call. | The Python script detail response has no field that says whether it is git-backed. A git-backed script with old saved source would otherwise give wrong results. This adds about one call per Python script to the section 5 estimate. |
| 10.5 | Objects that cannot run Python are left out of the inventory and counted in coverage rows of kind `not_python`, broken down by object type and language: R notebooks; custom scripts backed by SQL, R, or JavaScript templates; and Services on Civis's Shiny image, including Services with no image set (Shiny is Civis's default for Services). **dbt exception:** Civis runs dbt inside a Python container, so a custom script on a dbt template is inventoried like a container script when the backing dbt script runs on a Civis default Python image. Otherwise it is counted as not Python with language `dbt`. The dbt script API returns only an image tag, so a blank or `latest` tag is treated as the default image. | Keeps the inventory to Python-based objects while an admin can see exactly what was left out and why. |
| 10.6 | Only workflows with inline Python or container tasks appear as objects. Workflows that only run other jobs are counted and parsed, not listed. Every job that an active workflow runs carries that workflow's ID and name in a `workflows` JSON column on its `objects` row and on each of its `findings` rows. A workflow's own impact comes from its inline tasks' images. | A workflow that only runs other jobs has no code of its own. An admin still sees which workflows break when a job breaks. |
| 10.7 | For the archived-job exception, the job type from `jobs.get` is matched by keyword ("python", "container", "custom", or a template ID). | Civis does not document the `JobTypes::` values. To confirm in Phase 7. |
| 10.8 | civis-python log warnings map to the specific rule they describe (for example the `list_me` warning reports `CV3-RENAME-USERS-LIST-ME`). The catch-all log rules fire only for lines no specific rule in the same family explains. Each rule is reported once per log, at its first line. | Gives the specific fix instead of "see the log," and avoids one finding per repeated warning line. |
| 10.9 | Notebook findings use the label `<notebook> [cell N]` with the line inside the cell, and `<notebook> [cell N output]` for saved outputs. Imports are shared across cells. `!` and `%` lines and `%%bash`-style cells are checked as shell. | Notebooks have no single line numbering, and imports usually sit in the first cell. |
| 10.10 | Files that do not parse as Python, or are larger than 2 million characters, use regex fallback at one lower confidence. The object is marked "partial." | Bounded memory and a visible coverage gap instead of a silent skip. |
| 10.11 | `CV3-UNPINNED-INSTALL` does not flag `civis==3.x` or `civis>=3`, because those ask for v3 on purpose. `civis!=2.9.0` alone is flagged. | Only unbounded installs pick up v3 by surprise. |
| 10.12 | `PY315-PINNED-PACKAGE-INSTALL` treats `==`, `===`, `<`, `<=`, `~=`, and Poetry `^`, `~`, and exact versions as pins or upper bounds. | Each of these can block a Python 3.15-compatible release. |
| 10.13 | Severity per rule: removed civis features and Python removals that raise errors are high; `run_template` default, unpinned civis, `argparse` dest, and the `ByteString` star import are medium; negative rlimits and pinned packages are low. | The plan gave confidence but not severity. |
| 10.14 | Civis object URLs use `/spa/#/scripts/python3/<id>`, `/scripts/containers/<id>`, `/scripts/custom/<id>`, `/notebooks/<id>`, `/services/<id>`, and `/workflows/<id>`, on a base URL that `CIVIS_PLATFORM_URL` can change. | Civis does not document these paths. **Container scripts confirmed October 13, 2026:** `https://platform.civisanalytics.com/spa/#/scripts/containers/<id>`. The other paths still need a check in Phase 7. |
| 10.15 | Inline custom-script tasks in workflows (`civis.scripts.custom`) are recorded, but their template code is not read. | The template's backing script is scanned through the custom scripts that use it. Revisit in Phase 3 if needed. |
| 10.16 | A `.gitattributes` file forces LF line endings for `.sh` files and Dockerfiles. | `start_service.sh` must run in Linux even when committed from Windows. |

---

## 11. Security and privacy requirements (added October 13, 2026)

**Conclusion: the 18 security and privacy requirements are in [SECURITY.md](../SECURITY.md), which is written for clients. They apply to all code. The design choices below came from applying them.**

| # | Choice | Why |
|---|---|---|
| 11.1 | The scanner logs only through `scanner/scan_log.py`. Its functions accept progress counts, object types and IDs, rule IDs, and exception type names, and validate each one. A redacting log filter (`common/redact.py`) is a second layer. | Requirements 1, 2, and 5. No function takes free text, so Civis content cannot reach the log by accident. |
| 11.2 | New scanner job parameter `RETENTION_DAYS`. Blank or 0 keeps every run (the default). The most recent run is never deleted. Old checklist rows are deleted only when a newer row exists for the same object and rule. The `DELETE ... USING` form must be confirmed on Redshift in Phase 7. | Requirement 9. |
| 11.3 | The Service frame rule is `frame-ancestors 'self' https://platform.civisanalytics.com`, changeable with `CIVIS_FRAME_ANCESTORS` (https origins only). No `X-Frame-Options` header. | Requirement 12. Civis shows Services in a cross-site iframe on platform.civisanalytics.com (Civis help articles "Civis Service Deployment", "Advanced Services", and "Third-Party Cookies in Services and Notebooks"). The exact parent pages must be confirmed in Phase 7 with a report-only policy first. |
| 11.4 | The app sets no cookies. CSRF tokens are stateless: an HMAC over the viewer's `Civis-User-Id` header and a timestamp, valid for 8 hours, sent in a form field or the `X-CSRF-Token` header. Requests with a cross-site `Origin` are refused. | Requirement 11. Cookies inside a cross-site iframe are third-party cookies and are often blocked. Civis's proxy sets and overwrites the user headers, so another site cannot forge a viewer's token. |
| 11.5 | The app's Flask secret is `FLASK_SECRET_KEY` if set (local runs), otherwise derived one-way from the Service's `CIVIS_API_KEY`. | No extra secret to store; every gunicorn worker gets the same key; it rotates when Civis rotates the API key. |
| 11.6 | The app refuses to start if `FLASK_DEBUG` is set, and forces debug off whatever its configuration says. `CIVIS_API_KEY` was removed from `.env.example`. | Requirements 11 and 16. |
| 11.7 | JSON responses escape `<`, `>`, `&`, and `'`. Templates rely on Jinja autoescaping. Links pass through a filter that allows only http and https. | Requirement 10. |
| 11.8 | Secret scanning runs in `.githooks/pre-commit`: gitleaks when installed, plus detect-secrets 1.5.0 from `.venv`. The baseline is empty; fake secrets in tests carry inline allow comments. | Requirement 13. |
| 11.9 | The full test suite runs on Python 3.14 (`.venv`, scanner packages) and Python 3.12 (`.venv312`, the Service image's packages, including civis 2.7.1). | Phase 2 answer 1. |

---

## 12. Implementation notes (Phases 3 and 4, October 13, 2026)

**Conclusion: Phases 3 and 4 are built and tested on synthetic data only. These choices were not covered by the plan.**

### Scanner job parameters

| Parameter | Civis type | Environment variables read | Default and limits |
|---|---|---|---|
| RESULTS_DB | Database | `RESULTS_DB_NAME` (or `RESULTS_DB_ID`), `RESULTS_DB_CREDENTIAL_ID` | Required |
| RESULTS_SCHEMA | String | `RESULTS_SCHEMA` | Required. Must be a plain SQL identifier. |
| GITHUB | Custom credential, optional | `GITHUB_PASSWORD` (the token) | None |
| LOOKBACK_DAYS | Integer | `LOOKBACK_DAYS` | 400 (1 to 3,650; 200 before 17.6) |
| MAX_CONCURRENCY | Integer | `MAX_CONCURRENCY` | 4 (1 to 16) |
| REQUEST_BUDGET | Integer, requests per 5 minutes | `REQUEST_BUDGET` | 500 (10 to 1,000) |
| RETENTION_DAYS | Integer | `RETENTION_DAYS` | Blank or 0 keeps every run |
| RUN_ID | String, optional | `RUN_ID` | Blank starts a new run; a value resumes that run. **Removed in 17.13:** the scanner no longer reads it and resumes a stopped scan by itself. |

`DATABASE` is a reserved name in Civis, so the Database parameter is `RESULTS_DB`.

### Choices

| # | Choice | Why |
|---|---|---|
| 12.1 | Inventory runs in one thread. `MAX_CONCURRENCY` applies to the code and log phase, where most time goes. A resumed run repeats the inventory (about one call per object), then skips finished objects. | The request budget, not thread count, sets the speed (section 5). Inventory must be complete to know what is left. |
| 12.2 | Git-backed Python scripts are scanned from the repository only, never from their saved source. Notebooks are scanned from the Civis notebook file, not from git. | Phase 2 answer 2: saved source can be out of date. The notebook file is what Civis runs. |
| 12.3 | A Service with no git repository is "not scanned, review manually." | Its code is inside its Docker image, which the scanner cannot read. |
| 12.4 | Notebook links are downloaded only over https from Civis hosts (`*.civisanalytics.com`, `*.civis.io`) and Amazon S3 hostnames: `s3.amazonaws.com`, `s3.<region>.amazonaws.com`, `<bucket>.s3.amazonaws.com`, and `<bucket>.s3.<region>.amazonaws.com`. Other `amazonaws.com` hosts and look-alike domains are refused and reported. **Tightened October 14, 2026. The exact host Civis uses is confirmed in Phase 7.** | Requirement 18. The host Civis uses for file links is not documented. **Changed in 17.8:** the S3 FIPS forms `s3-fips.<region>.amazonaws.com` and `<bucket>.s3-fips.<region>.amazonaws.com` are also accepted, with the region required. The live test found that Civis's notebook page loads the file from the bucket FIPS form. |
| 12.5 | GitHub tarballs (up to 200 MB) are streamed into the private temp folder, the needed files (up to 2 MB each, 100 MB per repo) are read into memory without extracting, and the tarball is deleted at once. Links and special files are skipped. After a rate limit, no GitHub requests are sent until GitHub's reset time. Dependency files are read from the object's folder and the repo root. | Requirement 3 and safe archive handling. |
| 12.6 | Job logs are read in pages of 10,000 lines with `last_id`, up to 200,000 lines. Service deployment logs are read in one call of up to 10,000 lines. Longer logs make the object "partial." | Bounded memory and API calls. |
| 12.7 | `scan_runs` gets two rows per run (start and end) and a new `recorded_at` column. The current status is the newest row, preferring a final status over "running" on a tie. Statuses: `running`, `succeeded`, `tables_failed`, `failed`. | Append-only by run ID. |
| 12.8 | If the tables cannot be written, the scan continues, saves the CSV report, records `tables_failed` where it can, and exits with code 3, so the Civis run shows as failed with the CSV attached. Exit codes: 0 succeeded, 3 tables failed, 2 configuration problem, 1 other failure. | "Record the failure in the run status." |
| 12.9 | The results schema is never created. A missing schema means the table writes fail (see 12.8). **Replaced by 17.2 (Part A) on November 4, 2026:** the web app creates the schema when an admin clicks "Set up results storage"; the scanner still does not. | Creating schemas is the admin's decision, like granting access. |
| 12.10 | If a run stops between writing an object's findings and its object row, the rerun writes those findings again. The CSV report and readers drop exact duplicate finding rows. | Losing findings would be worse than a duplicate. |
| 12.11 | The CSV report has one row per finding, plus one row for every object with no findings, so every inventoried object appears. Cells starting with `=`, `+`, `-`, `@`, tab, or carriage return get a leading `'`. UTF-8 with a byte order mark, so Excel reads accents correctly. Since October 26, 2026, the file starts with two notice lines (the disclaimer, then the non-affiliation statement, each one quoted cell); the column names are on line 3 (16.24). | Object names and paths are user-controlled (spreadsheet formula injection). |
| 12.12 | New "open" checklist rows use `changed_by = scanner`. | Shows they came from a scan, not a person. |
| 12.13 | Table writes and the CSV upload use civis-python's own helpers with the unwrapped client, so they are not charged to the request budget. They are a few calls per checkpoint. | civis.io helpers make their own internal calls. |
| 12.14 | `python -m scanner` refuses a live scan unless Civis has set `CIVIS_JOB_ID` and `CIVIS_RUN_ID`. `--dry-run` uses the synthetic instance, a local SQLite file, and a local CSV. | Requirement 16. |
| 12.15 | The synthetic client, synthetic HTTP session, and synthetic instance moved to `scanner/synthetic/`, so dry runs work from the scanner package. They contain made-up data only. | Dry runs need them outside the test folder. |
| 12.16 | The SQLite sink runs the retention cleanup with an `EXISTS` subquery, because SQLite has no `DELETE ... USING`. The Redshift form is still to be confirmed in Phase 7 (11.2). | Same behavior on both. |

---

## 13. Phase 4 questions (approved October 14, 2026)

**Conclusion: each question from the Phase 4 report has its recommended option applied, and Rob approved all six on October 14, 2026. None of them loosens a rule in SECURITY.md or CLAUDE.md. Rob turns on private vulnerability reporting (13.6) before the public release.**

| # | Question | Recommended option | Status |
|---|---|---|---|
| 13.1 | Should a run whose table writes failed show as failed in Civis, even though the CSV report was saved? | Yes. Keep exit code 3, so the Civis run shows failed with the CSV attached and the problem is not missed. | Approved |
| 13.2 | Should the scanner create the results schema if it is missing? | No. Creating schemas stays the admin's decision, like granting access. A missing schema ends the run as `tables_failed` with the CSV saved. **Replaced by 17.2 (Part A) on November 4, 2026:** an admin creates it from the web app with one click, or a database admin runs the statement the app shows. | Approved |
| 13.3 | May gitleaks be installed? | Yes. Installed for the current user with `winget install Gitleaks.Gitleaks` (8.30.1). The pre-commit hook now runs gitleaks and detect-secrets. One fake test value already in history is listed in `.gitleaksignore`. | Approved |
| 13.4 | Is a blank or `latest` tag on a dbt script the Civis default Python image? | Treat it as the default image, as now. The dbt script API returns only a tag. Confirm in Phase 7. | Approved Since 17.8, the current datascience-python tag and its major tag count too. |
| 13.5 | Should dbt scripts that are not created from a template follow the same image rule as dbt templates? | Yes. New object type `dbt_script`: inventoried and scanned (repo and most recent run log) on a Civis default image, otherwise counted as not Python with language `dbt`. Its Civis link path (`/spa/#/scripts/dbt/<id>`) is checked in Phase 7. | Approved |
| 13.6 | What contact should SECURITY.md give for reporting security issues? | GitHub private vulnerability reporting on the public repository, so no email address is published. Rob must turn it on in the repository settings (Security, "Private vulnerability reporting") before the public release. | Approved |

---

## 14. Implementation notes (Phase 5, October 14, 2026)

**Conclusion: the web app is built to the mockups and tested on made-up data only. These choices were not covered by the plan. Rob approved them on October 14, 2026, with the change to 14.7 below.**

### Service settings

| Variable | Meaning |
|---|---|
| `SCANNER_JOB_ID` | ID of the scanner container script. Without it, Run scan is off and a banner says so. |
| `RESULTS_DATABASE` | Database that holds the results schema. **Removed November 4, 2026 (17.2, Part B).** |
| `RESULTS_SCHEMA` | The results schema. Must be a plain SQL identifier. **Removed November 4, 2026 (17.2, Part B).** |
| `RESULTS_CREDENTIAL_ID` | Optional database credential ID. Blank uses the Service owner's default credential. **Removed November 4, 2026 (17.2, Part B).** |
| `CIVIS_PLATFORM_URL`, `CIVIS_FRAME_ANCESTORS` | Optional, as before (sections 10.14 and 11.3). |
| `CIVIS_FRAME_ANCESTORS_REPORT_ONLY` | Optional, `true` or `false` (default). Added in Phase 6 as a setup aid (section 16). |

### Choices

| # | Choice | Why |
|---|---|---|
| 14.1 | The findings page shows one row per object and rule, the unit the checklist tracks, with every location listed (up to five, then "and N more"). | One status dropdown per checklist item. Two findings for the same object and rule would otherwise show two dropdowns for one status. |
| 14.2 | The scan progress card shows three steps (Inventory, Code and log scan, Save results), not the mockup's four. | The scanner reads each object's code and most recent log together, so a separate "Log scan" step would never show real progress. |
| 14.3 | "Affected" counts objects with at least one affected finding; "Advisory" counts objects with findings, none affected. "Not scanned" counts not-scanned objects, with partly scanned objects as a note under it. | Matches the mockup's tile wording. |
| 14.4 | Scans are numbered Run 1, Run 2, and so on, by start time in the `scan_runs` table. The history table shows counts for the 10 most recent completed scans. | Each table read in Civis starts a query run, so older scans are listed without counts. |
| 14.5 | Finished scans' tables are cached in memory (12 tables). The scan list, checklist, and schema check are cached for 20 seconds; a checklist save clears the checklist cache at once. A new civis client is made for each request. | Section 4 and 1.10. |
| 14.6 | Every page shows the full disclaimer from `common/disclaimer.py` plus the admin-only note, not the mockup's shorter sentence. | The same disclaimer must appear in the README, every report, and the app. |
| 14.7 | Times are shown in each viewer's local time, month first, with the time zone abbreviation ("October 12, 2026 at 10:14 AM EDT"). The server writes each time as a `<time>` element with UTC text, and `app/static/js/local-time.js` (vendored, no inline script, CSP unchanged) converts it in the browser. Without JavaScript, the page shows UTC. Dates without a time (last run, checklist changes) are converted too. **Changed October 14, 2026 at Rob's request (was UTC only).** | Civis stores UTC; only the browser knows the viewer's time zone. |
| 14.8 | Filters and search are forms that submit to the server (50 rows per page), with an Apply filters button. The mockup's type-to-filter search needs JavaScript; this works without it and with a keyboard. | Accessibility and very large inventories. |
| 14.9 | Download CSV sends the browser to the Civis file link for the scanner run's CSV output. The app never streams client data through itself. Local preview serves the file from the dry-run folder. **Confirmed by Rob October 14, 2026.** | The file stays in Civis file storage; downloading is the viewer's choice (SECURITY.md). |
| 14.10 | Saving checklist changes needs the `Civis-Username` header. Without it, the dropdowns are disabled and a note explains why. The Civis save is one validated and escaped INSERT (query_civis has no bound parameters); local preview uses bound parameters. | Requirement 4 and the "recorded with the Civis-Username header" rule. |
| 14.11 | The results schema check uses `information_schema.schemata` and `information_schema.tables`. To confirm on Redshift in Phase 7. **Changed November 4, 2026 (17.2.21):** every existence check reads `pg_catalog.pg_namespace` and `pg_catalog.pg_tables` instead, because Redshift is based on PostgreSQL 8.0, and before PostgreSQL 9.3 `information_schema.schemata` lists only schemas owned by a currently enabled role. | Distinguishes "schema missing" from "no scan yet." |
| 14.12 | A failed Civis run shows as "Failed" only. The run's error text is never shown. | Error text can hold job output. |
| 14.13 | The time left estimate uses the timestamps on the scanner's PROGRESS log lines. | No extra API calls. |
| 14.14 | Local preview: `python -m scanner --dry-run --preview` seeds made-up data, including one object with a hostile name; `python -m app.local` serves it on 127.0.0.1 only, refuses to start if `CIVIS_API_KEY` is set, and `--state` shows each empty and error state. | Lets Rob click through every page on this machine without Civis. |
| 14.15 | The civis 2.7.1 compatibility test now also checks calls through an injected `civis.io` module (`self.io.read_civis_sql(...)`). | The app passes civis.io in, so the plain `civis.io.` check would miss those calls. |

---

## 15. Rebrand to Expedition Data's style (October 14, 2026)

**Conclusion: the web app now uses Expedition Data's palette, type, and logo. Behavior, routes, and data are unchanged.**

| # | Choice | Why |
|---|---|---|
| 15.1 | Navy primary, cream background, tan borders, and orange used only for decoration. Semantic colors are unchanged. Info banners (a scan is running) use navy text on a pale blue-gray (`#EEF0F6`, border `#C5CBDB`), since the teal they used is gone and orange would read as a warning. | Rob's palette; orange on white is 2.7 to 1. |
| 15.2 | Font stack `Calibri, Carlito, system-ui, sans-serif`. Carlito 5.3.0 (regular, bold, italic; latin woff2) is vendored from `@fontsource/carlito` with its OFL license. Calibri is never vendored. Weights 500 and 600 became 400 and 700. IBM Plex Sans was removed; IBM Plex Mono stays for rule IDs and file locations. | Carlito is metric-compatible with Calibri and free to redistribute. |
| 15.3 | The header logo and the footer "Expedition Data LLC" link to https://www.expedition-data.com/ in a new tab with `rel="noopener noreferrer"`. | The app runs inside a Civis iframe; a same-tab link would replace it, and noreferrer keeps the Service URL private. |
| 15.4 | Links to objects in Civis Platform (Inventory and Findings) stay. They are built from scan data, not written into the templates. The test allows only the two Expedition Data links and Civis Platform object links as external hrefs, and no external `src` at all. **Confirmed by Rob October 14, 2026:** the external-link rule covers our own site and external sources, not links to the client's own Civis. | Removing them would change behavior. |
| 15.5 | Table header cells inside the body (row headers such as object types on the Overview) keep the body style; only column headers get the navy fill. | The mockup's navy fill is for column headers. |
| 15.6 | The logo SVG is a clean copy of Expedition Data's logo: no metadata element and no namespace other than SVG. A content-credentials record that was added when the file was saved locally was removed at Rob's direction on October 14, 2026. A test fails if the logo has a script, foreignObject, image, href, event handler, metadata element, or any non-SVG namespace. | The logo must be inert and carry nothing but the artwork. |


---

## 16. Phase 6: deployment files, setup, and test plan (October 22, 2026)

**Conclusion: the deployment files, local image tests, setup steps, and live test checklist are built. Rob's four Phase 6 decisions are applied, and the choices below were not covered by the plan. Nothing here has run in Civis yet; Phase 7 does that, following TESTING.md.**

### Decisions from Rob (October 22, 2026)

| # | Decision | How it is applied |
|---|---|---|
| 16.1 | The repository is made public before live testing. Rob changes the visibility himself after this phase. | Both objects clone the public repo with no git credential, and the README says to leave the scanner job's git credential blank. The client's optional GitHub token (the `GITHUB` parameter) is attached to the scanner job only. From the civis-python 2.10.1 API spec: container scripts accept `gitCredentialId`; Services accept no git credential, and a credential attached to a Service through its credentials list becomes an environment variable in the app. So the README never tells admins to attach the token to the Service, and step 6 of "Create the Service" says to attach no credentials at all. |
| 16.2 | Both objects run a release tag, never `main`. The first live test uses `v0.1.0-rc1`, which Rob creates after approving this phase. | The README uses a `<release tag>` placeholder and says to use the same tag on both objects. TESTING.md names `v0.1.0-rc1`. |
| 16.3 | Setup instructions are text only, with no screenshots. Field names come from the Civis help articles or the API spec. Unconfirmed labels carry "(label to confirm)" and go on the TESTING.md checklist. | Five labels are marked: the container script git credential field, Disk Space, the Parameter Name and Type labels in Set Parameters, sharing a Custom Credential with the Robot user, and archiving a Service. TESTING.md item 1.3 checks each. Sources are listed below. |
| 16.4 | Docker is approved. Pull both pinned images by digest (Docker Hub only). | Both images were pulled by digest on October 22, 2026, and their start commands and package versions were read inside them (section 8). |

### Choices made in Phase 6

| # | Choice | Why |
|---|---|---|
| 16.5 | `start_service.sh` runs `cd "$(dirname "$0")"` before `exec gunicorn ...`. Otherwise it is exactly the section 8 command. | The image's entrypoint already changes to the repo root; the `cd` makes the script work from any directory and costs nothing. |
| 16.6 | The Flask image's PID 1 is `/bin/sh -c ./entrypoint.sh`, and `entrypoint.sh` runs `./start_service.sh` without `exec`. So a stop signal never reaches gunicorn: in the local smoke test, `docker stop` waited the full grace period and then killed the container (exit 137). Left as is. | It is fixed inside Civis's image, and changing it would mean building our own image. The app is read-only and keeps no state in the process, so a hard stop loses nothing. |
| 16.7 | The test images may add only pytest and the packages it pulls in (`pytest`, `pluggy`, `iniconfig`, `pygments`, `packaging`). `docker/check_image.py` fails the build if any package that came with the image is removed or changes version, or if anything else is added. pytest is downloaded from PyPI during the local build only. | "The test images may add pytest, but nothing else may change." |
| 16.8 | The Python version for each image is read from the "(Python X.Y.Z)" in its requirements file's header, and every `name==version` pin is compared with the installed package. The check runs during the build and again as a test inside each image (`PMSC_TEST_IMAGE`). | One source of truth for versions. |
| 16.9 | The scanner image has no Flask, so the web app tests skip there (module skips in `test_app.py` and `test_local_time.py`, and a `needs_flask` mark in `test_security.py`) and run in the Service image. The Service image has no pandas or Node, so those few tests skip there. | Installing Flask into the scanner image would break 16.7. |
| 16.10 | PyYAML 6.0.2 (read inside the Service image) is pinned in `requirements-service.txt`, and `.venv312` was updated to match. | It was marked unconfirmed in Phase 5. |
| 16.11 | `.dockerignore` also leaves out `*.sqlite`, `*.db`, `*.log`, `*.png`, `.claude`, and editor folders. A test inside each image fails if `Context`, `.env` files, `.venv*`, `dry_run_output`, `Claude outputs`, `.git`, or `.pytest_cache` exist under `/app`. | Defense in depth for files that must never reach an image layer. |
| 16.12 | The scanner's final log line is now `RUN run_id=... status=... objects_total=N objects_scanned=N api_calls=N`. `api_calls` is the request budget's count, so it includes every page of a list call and every call made through `BudgetedClient`. Table writes and the CSV upload use civis-python's helpers and are not counted (12.13). On a resumed run, the counts cover that run only, including its repeated inventory. | TESTING.md item 3.5 measures calls per object against section 5. A test checks the count equals the calls the synthetic client received. |
| 16.13 | Scanner job resources: CPU `1000` (one core), Memory `4096` MB, Disk Space `4` GB. **Approved by Rob October 22, 2026.** The memory estimate was redone with the GitHub cache cap (16.20); see "Scanner memory estimate" below. | The request budget, not CPU, sets the speed (section 5), and the four threads mostly wait on the API. With the cap, memory is about 2 GB in a typical large scan and about 3.4 GB in the worst case, both under 4 GB. Disk: up to four GitHub tarballs of up to 200 MB each in the temp folder at once. |
| 16.14 | The README says to share the scanner job with Civis admins only. | Each scan saves the full report as a CSV run output on the job (no expiration), so anyone who can read the job can download it. SECURITY.md says the same. |
| 16.15 | The README tells admins to remove the default group from the new Service's sharing. | Civis shares a new Service with the creator's default group automatically ("Civis Service Deployment"). |
| 16.16 | The README asks admins to create both objects as the Robot user, or to transfer the scanner job to it ("Transfer Ownership" is documented for scripts, not Services). | The Service's API key belongs to its owner, and scans started from the app run as that user. |
| 16.17 | The README says to clear `RUN_ID` after a resume. **No longer applies (17.13):** `RUN_ID` is not used, and nobody edits the job to resume. | The app starts the job with its saved parameters, so a leftover `RUN_ID` would make every later scan try to resume a finished run. |
| 16.18 | The Service keeps Civis's default resources with one replica and the "On Demand" plan. | Nothing in the app needs more, and On Demand matches section 1.10. TESTING.md item 3.7 times the first page loads. |
| 16.19 | "Remove the tool" archives both objects and drops the schema, and notes that the CSV run outputs stay with the archived job. | Run outputs are saved with no expiration (section 1), and Civis documents no way to delete a file. |
| 16.20 | The GitHub file cache keeps at most `CACHE_MAX_BYTES` (1 GB, a constant in `scanner/retrieval/github.py`, not a job parameter) of kept file text across all repositories. When a new repository and ref would push it over, the least recently used ones are evicted; an object that needs an evicted repository again downloads it again. Bytes are counted as the in-memory size of the decoded strings (`sys.getsizeof`), which is at least the raw size. Eviction drops only the cache's reference: `process.process_item` holds the repository it got from the cache, and the file texts it selected, until the object is finished, and threads waiting for a download receive the result directly, not through the cache. The final `RUN` log line adds `github_tarball_requests`, `github_cache_peak_bytes`, and `github_cache_evictions`. **Requested by Rob October 22, 2026.** | Other organizations will scan more repositories than the test organization, so one measurement cannot bound their runs, and an out-of-memory kill ends a scan with no clear error (a resume would hit the same limit). One repository is capped at 100 MB of raw text (at most about 400 MB as Python strings), so any single repository always fits. Tests cover eviction order, a download again after eviction, an object keeping its files after eviction, the total never going over the cap, and four threads using the cache at once. The count covers the file strings, not the small dictionary overhead per file, so 1 GB is a close bound rather than an exact one. |
| 16.21 | The Service runs gunicorn with `--worker-class gthread --workers 2 --threads 4 --timeout 120`. Before the change, every piece of per-process state was checked for thread safety: (1) `CachedResults` already locked its dictionaries, but two threads missing the same key both ran the Civis query, a checklist read that started before a save could store the older list after the save cleared it, and its read counter was not locked; now one thread loads each key while the others wait for its result, a generation number keeps older reads from being stored after a save, and the counter is locked. (2) `Services.progress` was locked, but two polls could apply the same log lines twice or apply older lines after newer ones; `Progress.feed` now skips lines it has already seen. (3) The "no scan running" check and the start were not atomic; a `start_lock` per worker now covers both. (4) Everything else at module level in `app/` is a constant, a compiled pattern, or the rule set loaded once and only read. Flask's `g` (the per-request civis client) is per request. Cached row lists are shared and never changed in place (the views build new lists). **Each worker process keeps its own cache**, so a page can be loaded once per worker. The "one scan at a time" guard still cannot see a start in the other worker, so two clicks in the same second on different workers could still start two scans; each would get its own run ID. **Requested by Rob October 22, 2026.** | With two sync workers, two slow first page loads tie up both workers and `/healthz` waits behind them. With gthread, a slow request holds one of eight threads. Note: under gthread, `--timeout` does not limit how long a request runs (the worker keeps checking in while its threads wait); it restarts a worker only if the whole worker stops responding. In the local smoke test, two requests held open for more than 125 seconds caused no worker timeout, and `/healthz` answered in 0.02 seconds the whole time. Tests cover concurrent first loads, a read from before a save, out-of-order progress lines, and four concurrent Run scan posts in one worker (one starts; the test fails without the lock). |
| 16.22 | The README does not state who the scanner job runs as as a fact. It says Civis's help describes it two ways (the user who runs the script, and the user who last updated it) and tells admins to create and edit the job as the Robot user, to start every scan with Run scan in the app, to set and clear `RUN_ID` as the Robot user and start the resume from the app, and to change the release tag as the Robot user. **After Phase 7 confirms the behavior (TESTING items 3.2 and 5.4), these README lines are rewritten to state the confirmed rule.** **Requested by Rob October 22, 2026.** **Outcome (November 2026, 17.10):** the live test did not separate the two rules, because Civis does not show who started a job run and item 5.4 (resume) was cut; every scan was started with Run scan, the job was last updated as the Robot user, and Scan history's "Started ... as <user>" line named the Robot user, so the README adds that result and keeps its advice. | Until Phase 7, either rule gives the same result if the Robot user both edits and starts the job. The earlier text stated one rule as fact and told admins to resume from the job's own page, which runs it as whoever clicks. |

### Scanner memory estimate (with the cache cap, October 22, 2026)

Measured inside the scanner image: Python with civis, pandas, and PyYAML loaded peaks at 93 MB, and a full dry run at 97 MB. A live run also loads civis's API spec and keeps result rows for the CSV, so 0.3 GB is allowed for the base. "Per thread" means each of the `MAX_CONCURRENCY` worker threads (default 4), which each work on one object at a time.

| Part | Typical large scan | Worst case |
|---|---|---|
| Python, civis, pandas, scanner code, result rows | 0.3 GB | 0.3 GB |
| GitHub file cache (the cap) | up to 1.0 GB | 1.0 GB |
| One repository per thread held outside the cache (being read, or evicted while still in use) | 4 x 0.1 GB = 0.4 GB | 4 x 0.4 GB = 1.6 GB, only if every file has characters outside Latin-1 |
| Run log lines per thread (up to 200,000) | 4 x 0.05 GB = 0.2 GB | 4 x 0.1 GB = 0.4 GB |
| Notebooks (50 MB file cap) | within the per-thread repository share, since a notebook object has no repository | same |
| CSV report and checkpoint frames | under 0.1 GB for 10,000 objects | 0.1 GB |
| **Total** | **about 2 GB** | **about 3.4 GB** |

Both fit in the approved 4,096 MB. Each worker thread above 4 can add up to about 0.5 GB in the worst case, so the README tells admins to add 512 MB of Memory for each thread above 4. Run log lines are not capped by length; a log of very long lines could use more, and TESTING item 1.4 records peak memory and the cache counts.

### Report-only frame rule (11.3)

New Service setting `CIVIS_FRAME_ANCESTORS_REPORT_ONLY`, `true` or `false` (case is ignored; blank or unset means `false`). Any other value stops the app at start, like a bad `CIVIS_FRAME_ANCESTORS`: the Service start log shows "ValueError: CIVIS_FRAME_ANCESTORS_REPORT_ONLY must be true or false" and gunicorn stops with "Worker failed to boot" (checked in the Service image October 22, 2026). **Rob confirmed October 22, 2026: keep stopping the app**, because a failed start shows the typo during setup and a silent fallback would hide it. A test checks the whole message. When it is `true`, the enforced `Content-Security-Policy` keeps every directive except `frame-ancestors`, and the frame rule is sent alone in `Content-Security-Policy-Report-Only`. There is no `report-uri` or `report-to`, so nothing is sent anywhere; the browser shows the warning in its console. It is a setup aid for the first live test and is turned off once the frame rule is confirmed, because while it is on, other sites could frame the app.

Browser support, checked October 22, 2026:

- MDN, "Content-Security-Policy-Report-Only" (last modified March 22, 2026): the header "supports all Content-Security-Policy directives except `sandbox`, which is ignored."
- W3C, Content Security Policy Level 3 (Working Draft, September 16, 2026): section 4.2.5 checks every policy on a navigation response, reports each violation, and blocks only when the policy's disposition is "enforce". Section 6.3.2 excludes `sandbox` from report-only policies; `frame-ancestors` (6.4.2) has no such exclusion.
- Firefox: Mozilla bug 1380755, "Support frame-ancestors in Content-Security-Policy-Report-Only," fixed in Firefox 58 (examines and reports, does not block).
- Chrome and Edge (Chromium): honor it and report violations, as stated in Mozilla bug 1380755 and WebKit bug 271377 and checked by web-platform-tests.
- **Safari does not.** WebKit bug 271377 (open since March 21, 2024): Safari logs "The Content Security Policy directive 'frame-ancestors' is ignored when delivered in a report-only policy." So the report-only check in TESTING.md uses Chrome, Edge, or Firefox.

### Sources for the setup steps (read October 22, 2026)

Field labels come from these public Civis help articles at support.civisanalytics.com, read through the help center's public article feed. No Civis instance or Civis API was contacted.

- "Container Scripts" (article 218200643): **Code** menu, **Scripts**, **New Script**, **Container**; Docker Image Name, Docker Image Tag, GitHub Repository URL, GitHub Repository Reference, Command, CPU, Memory.
- "Script Parameters" (article 37891904188301): **Set Parameters**, **Add**, Input Display Name, Input Helper Text, Required, Default Value; types String, Integer, Database, Custom Credential; the environment variables each type sets; reserved names, including `DATABASE`.
- "Welcome To Scripts" (article 360050939391): canceling a run (the "x" next to the spinner in the Run Log) and run outputs in Run History.
- "Civis Service Deployment" (article 360001335031): **Publish** menu, **Service Deployment**; the Docker section (Image Name, Tag); the Git Connection section (Repository, Branch, Path); **Start Deployment**, **Update Deployment**, **View Report**; **Multischedule** with On Demand; sleep after an hour without viewers; automatic sharing with the default group.
- "Advanced Services" (article 360004026012): **Environment Variables**, visible to anyone with read access; `CIVIS_SERVICE_HEALTH_PATH`; `CIVIS_SERVICE_PORT` 3838; credentials under **Security and Access**, **Credentials**, set as environment variables.
- "Archive" (article 8273655115917) and "Transfer Ownership" (article 8300594652813): the file box icon; transfer documented for scripts but not Services.
- Release notes 2018: the container script "Disk Space" field (named only there, so marked "label to confirm").
- civis-python 2.10.0 API spec (bundled with the package in `.venv`): `requiredResources` units (CPU shares, 1,000 per core; memory in MB; disk in GB), `gitCredentialId` on container scripts only, and no git credential on Services.

### Legal texts and rename (October 26, 2026)

**Conclusion: on October 26, 2026, Rob applied new legal texts and a rename: a new product and repository name, a new disclaimer, a non-affiliation statement, a new NOTICE, and behavior statements written as design rather than promises. Behavior, routes, and data are unchanged, except that the CSV report gains two notice lines.**

| # | Change | Why |
|---|---|---|
| 16.23 | **Rename.** The product, formerly "Civis Python Version Search", is now "Python Migration Scanner for Civis Platform by Expedition Data". The repository is `ExpeditionData/python-migration-scanner-for-civis-by-ed` (renamed on GitHub by Rob; the local folder keeps its name). The full name opens the README title, the first line of NOTICE, and the first mention in SECURITY.md; later mentions say "Python Migration Scanner" or "the tool". The app header shows "Python Migration Scanner" as the brand with a smaller "for Civis Platform" under it, beside the Expedition Data logo, and each browser tab reads "<Page> \| Python Migration Scanner for Civis Platform". The internal short prefix from the old name is now `pmsc` (Docker test image and container names, build temp folder, `PMSC_TEST_IMAGE`, the scanner's temp folder prefix, the Flask extension key, and a TESTING.md example). The CSV report is named `python-migration-scanner-<run_id>.csv`. The HMAC labels for the Flask secret and the CSRF key use the new repository name, which only invalidates outstanding CSRF tokens. `tests/test_names.py` fails if the old product name appears in any tracked file other than this one, or if the old repository name or prefix appears anywhere. | Our name leads; "Civis" appears only as a descriptor. The repo holds no Civis logo, icon, or color values: the only image is the Expedition Data logo, and the only icon is an inline warning triangle drawn in `base.html`. |
| 16.24 | **Disclaimer and non-affiliation statement.** `DISCLAIMER` and the new `NON_AFFILIATION` in `common/disclaimer.py` hold the texts below. The disclaimer appears in the README, the banner on every page, the `scan_runs` table, and line 1 of the CSV report. The non-affiliation statement appears right under the README title, on its own line in every page footer (including error pages), and as line 2 of the CSV report. Each CSV notice line is one quoted cell written as is (the formula guard applies to data cells only), the UTF-8 byte order mark stays first, and the column names are on line 3 (`REPORT_NOTICE_LINES` in `scanner/output.py`). The README's "The CSV report" section says to skip the first two lines when loading the file with code, and that the result tables are the machine-readable copy. Tests check the exact texts in the README, every footer, and the first two CSV lines, and that the disclaimer fits its 2,048-byte column. | One change from the suggested text is Rob's: "the Civis user the scan runs as" replaces "the user who runs it", because Phase 7 is still testing which user Civis runs a job as (16.22). |
| 16.25 | **NOTICE and trademarks.** NOTICE opens with the text below, followed by the unchanged fonts paragraph. The README License section carries the same trademark sentences. Tests check both. | Our name and logo are not Apache-licensed, and Civis's trademarks are named as Civis Analytics'. |
| 16.26 | **Behavior statements as design.** SECURITY.md opens with the "By design" section below (the notebook storage and scanner-run lines are Rob's additions to the suggested example). Each bullet links to the code and tests that implement it. The rest of SECURITY.md, the README "Security and privacy" section, and app text describe design ("is designed to", "does not") instead of promising behavior; "How we build and test it" describes our practice; "Not a complete audit" became a pointer to the disclaimer; and "Expedition Data LLC reviews every report" became "Reports go privately to Expedition Data LLC." "Never" stays where it instructs admins (for example, "Never attach it to the Service") and in contributor rules. New tests back two bullets: `test_civis_writes_are_limited_to_the_scanner_job_and_the_results_schema` and `test_only_safe_http_sends_http_requests_and_only_to_the_allowed_hosts`. Another checks the fixed text, and another fails if SECURITY.md names a test that does not exist. | A "never" about the tool's behavior reads as a promise, and a bug would make it false. Describing design and pointing to the code and tests is accurate. "Reports go privately" does not conflict with "no obligation to provide support". |

**Disclaimer (`DISCLAIMER`):**

> This tool is provided free and "as is," without warranty of any kind, under the Apache License 2.0. It scans for known patterns associated with the February 2027 Civis Platform update (Python 3.15 and civis-python v3). It is not a complete audit. It can miss affected code and can flag code that is not affected. Results depend on the permissions of the Civis user the scan runs as; objects that user cannot see are not scanned. Test every job before February 2027. Expedition Data LLC is not liable for any damages arising from use of this tool and has no obligation to provide support or updates. This is not professional advice.

**Non-affiliation statement (`NON_AFFILIATION`):**

> This tool is independent and is not affiliated with, endorsed by, sponsored by, or supported by Civis Analytics. "Civis" and "Civis Platform" are trademarks of Civis Analytics, used here only to identify the platform this tool works with.

**NOTICE, before the fonts paragraph:**

```text
Python Migration Scanner for Civis Platform by Expedition Data
Copyright 2026 Expedition Data LLC.

This product includes software developed by Expedition Data LLC.

Licensed under the Apache License, Version 2.0. See the LICENSE file for the full license text.

The Expedition Data name and logo are trademarks of Expedition Data LLC and are not licensed under the Apache License 2.0. Civis and Civis Platform are trademarks of Civis Analytics; Expedition Data LLC is not affiliated with Civis Analytics.
```

**SECURITY.md, "By design":**

> By design, this tool:
>
> - Reads Civis objects and does not modify them. The web app starts runs of the scanner job you created.
> - Writes only to the schema you specify and to its own job run outputs
> - Makes network calls only to the Civis API, to Civis file storage through the time-limited links the Civis API provides (to download notebook files), and, if you provide a token, to GitHub
> - Sends no telemetry and no data to Expedition Data LLC
> - Reports object IDs, rule IDs, file names, and line numbers, not code contents
>
> These statements describe intended behavior. The full source code is available for your review. See LICENSE for the warranty disclaimer.

### Public-release readiness (October 22, 2026)

- **gitleaks 8.30.1 over the full git history:** 33 commits scanned, no leaks found. Rerun before this checklist was committed: 40 commits, no leaks found. One fake test value from Phase 3 stays allowlisted in `.gitleaksignore` (13.3). History was not changed.
- **detect-secrets 1.5.0 over the working tree:** all 117 tracked files scanned, 0 findings (the same on the rerun). Fake secrets in tests carry inline allow comments.

### Release checklist (Rob, in this order)

On the organization's GitHub Free plan, private vulnerability reporting and rulesets work only on public repositories. Checked October 22, 2026 with read-only GitHub API calls while the repository was private: the private vulnerability reporting endpoint returned 404, and the rulesets endpoint returned "Upgrade to GitHub Pro or make this repository public to enable this feature." So steps 2 and 3 come right after the visibility change, before the repository is shared or announced and before any tag exists.

1. **Make the repository public** (Settings, General, Danger Zone, Change visibility).
2. **Turn on private vulnerability reporting** (13.6): Settings, then Advanced Security under "Security and quality", then **Enable** next to "Private vulnerability reporting". SECURITY.md already points reporters to it.
3. **Add a tag ruleset so release tags cannot be moved or deleted:** Settings, Rules, Rulesets, **New ruleset**, **New tag ruleset**.
   - Ruleset name: `release tags`. Enforcement status: **Active**.
   - Target tags: include the pattern `v*`.
   - Tag protections: **Restrict updates** (no one can move a tag), **Restrict deletions**, and **Block force pushes**.
   - Leave **Restrict creations** off, so new release tags can still be created.
   - Leave the bypass list empty, so not even an admin can move or delete a release tag without first changing the ruleset.
4. **Create `v0.1.0-rc1`** from the newest commit on `main` after the October 26, 2026 naming and notice changes, and push it. Then confirm the ruleset: `git push origin :refs/tags/v0.1.0-rc1` must be rejected. If the delete goes through, recreate the tag on the same commit, push it again, and fix the ruleset before going further.

---

## 17. Phase 7 changes

**Conclusion: changes made during Phase 7, after the first release candidate and before the first scan. Each one is retested in the live test.**

### 17.1 Git-backed files read through Civis (November 2, 2026)

**Why.** Most organizations will not give the scanner a GitHub token, so the setup without a token is the normal path, and the scanner should read as much as it can through Civis alone. Before this change, every git-backed object was "not scanned" without a token. The civis-python 2.10 API spec has two read endpoints for an item stored in git: `GET .../git/commits` (the commits on the item's current branch) and `GET .../git/commits/{commit_hash}` ("Get file contents at git ref", which the spec describes as one object with `content`, `type`, `size`, and `fileHash`; **correction, 17.7:** Civis returns a JSON array with one such object, and the scanner accepts both shapes). They exist for Python scripts, workflows, notebooks, R, SQL, and JavaScript scripts, and reports, but not for container scripts, Services, or dbt scripts. Civis fetches the file itself, so the scanner reads it from the Civis API with no GitHub token and no call to GitHub. Requested by Rob, November 2, 2026.

| # | Choice | Why |
|---|---|---|
| 17.1.1 | **Python scripts.** Today's order stays: with a GitHub token, the repository is read from GitHub. With no token, or if GitHub fails for any reason (`RepoUnavailable`), the script's own file is read through Civis (`scanner/retrieval/civis_git.py`) and scanned as a Python file named by its `git_path`. Such a script is "partial", with a note that other files in its repository (other modules, `requirements.txt`, `pyproject.toml`, `Dockerfile`) were not checked. | One file is not the whole repository, and the note says what a token would add. A non-GitHub host also falls back to Civis, since Civis reads the file. |
| 17.1.2 | **Commit.** If the `git_ref` equals the item's `git_branch`, or its `git_ref_type` is a tag, it is resolved with the commits endpoint. Otherwise, a `git_ref` of 7 to 40 hex characters is used as the commit as is. Any other ref is resolved with the commits endpoint. The newest commit by `date` is used (the first one if a date is missing). If the endpoint returns no commit, the reason says so, and for a tag it says the ref is a tag. `git_branch` is kept on the item for this check. **Rule set by Rob on November 2, 2026** (it was: any 7 to 40 hex characters is a commit). | The file endpoint takes a commit SHA, not a branch or tag name. The spec says `gitRef` can be a branch, a tag, or a SHA, and `gitRefType` says only "branch or tag", so the ref type alone cannot mark a SHA, and a branch can be named with hex characters (for example `2024101`). |
| 17.1.3 | **Response shape.** The spec says the commits endpoint returns one object (`GitFileGitCommit`), but civis-python lists `scripts/python3/{id}/git/commits` and `workflows/{id}/git/commits` in `GET_PATHS_WITH_ARRAY_RESPONSE` ("Civis API says these paths ... should return an object, but they actually return an array"). Both shapes are accepted. | Either one may come back in the live test. |
| 17.1.4 | **One-file rules.** The file gets the GitHub path's rules for one file: at most 2 MB (`MAX_FILE_BYTES`, checked against both `size` and the content), decoded as UTF-8 with bad bytes replaced. If the content is base64 (only base64 characters, no spaces or tabs, and it decodes to valid UTF-8), it is decoded first. Code and YAML always have spaces or punctuation outside the base64 alphabet. | Civis may pass GitHub's contents encoding through; the spec does not say. Decoding costs nothing if it does not. |
| 17.1.5 | **Failures.** Any API error, an empty file, a file over 2 MB, or no commit becomes a short reason in the note, and the object falls back to its behavior before this change. Each failure is logged as `CIVIS_GIT_FAILED object_type=... object_id=... error=<type> [status=<HTTP status>]` through `scanner/scan_log.py`. The non-API error types are `GitCommitNotFound`, `GitFileEmpty`, and `GitFileTooLarge`, plus `GitFileAmbiguous` from 17.7. | Error type and status only, like `OBJECT_ERROR`. A separate line type lets TESTING item 4.8 count these failures apart from objects that could not be read at all. |
| 17.1.6 | **Method names.** `scripts.list_python3_git_commits` and `scripts.get_python3_git_commits`; `workflows.list_git_commits` and `workflows.get_git_commits`. They are the same in civis 2.10 and v3, so no fallback helper is needed. civis-python names a GET `list_` when its path is on the array list, and v3 removes only the legacy-name list (`LEGACY_PATHS_WITH_LIST_NAME`), not the array list. A `get_` name for the commits list would also clash with the file method. None of the four is in section 7's 19 renames or its 37 pending renames. `tests/test_retrieval.py` runs civis-python's own `parse_method_name` with and without legacy names to check all four. The v3 changelog was not read again for this change (no GitHub calls from this session); section 7 records its renames. | The scanner uses names that work on 2.10 and v3. |
| 17.1.7 | **Workflows.** The workflow detail response has no git field, so `workflows.get_git` is called for every active workflow. A git-backed workflow's saved definition can be out of date, like a git-backed Python script's saved source: the git metadata has `pull_from_git`, so Civis copies from git only when set to. A git-backed workflow's definition is read through Civis during inventory and parsed instead of the saved one, for both its inline tasks and the jobs it runs. **The extra `get_git` call for every active workflow was approved by Rob on November 2, 2026.** | The git file is what the workflow should run. |
| 17.1.8 | **Workflow status.** A workflow read through Civis is "scanned", not "partial": its git file is the whole workflow, and a token would add nothing (workflows are never read from GitHub). The exception is a tag read at the branch's newest commit (17.1.13), which is "partial". If the read fails, the saved definition is parsed, with a note that it may not match git: on the object row ("partial") when the workflow has inline code, or as a coverage row when it only runs other jobs. **Approved by Rob on November 2, 2026.** | The Python script note ("other files were not checked") would be wrong for a workflow. |
| 17.1.9 | **Log only (part C).** If an object's code could not be read but its most recent run log or deployment log was read, it is "partial", and its note adds "Only its <log> was checked." after the reason the code was not read. If neither was read, it stays "not scanned". The missing-token reason now says no token is the normal setup. | A log was checked, so "not scanned" hid work the scan did. Without a token this is the usual case for git-backed container scripts, Services, and dbt scripts. |
| 17.1.10 | **Overview.** The "By object type" table gains a "Partly scanned" column, and the Not scanned tile links to both the not scanned and the partly scanned objects. | Partial objects were in no column, so rows did not add up to Found; more objects are partial now. |
| 17.1.11 | **Counts.** The final `RUN` line adds `civis_git_reads` and `civis_git_failures`. | TESTING item 4.8 measures the change with counts only. |
| 17.1.12 | **Preview.** The local preview seeds every scan without a GitHub token. | The normal setup is what most admins will see. |
| 17.1.13 | **Tag read at the branch head.** When the ref type is a tag and the file was read through the newest commit on the current branch, the read is kept, and a note says: the git reference is a tag, and Civis lists commits on the branch, so the file was read at the branch's newest commit and may not match the tag. A Python script read this way stays "partial" with both notes. A workflow read this way is "partial" with this note, not "scanned". The note does not contain "could not be read through Civis", so the TESTING item 4.8 query counts these as reads. **Requested by Rob on November 2, 2026.** | The commits endpoint takes no ref, so the scanner cannot tell whether the branch head is the tagged commit. A read that may be a different version must not look complete. |

**Call cost** (added to section 5):

| Object | Extra Civis API calls |
|---|---|
| Every active workflow | 1 (`workflows.get_git`), including workflows that only run other jobs and so are not objects |
| Git-backed workflow | 2 more (commits list and file; 1 for a commit SHA ref), so 3 in all |
| Git-backed Python script, no token or GitHub fails | 2 (commits list and file; 1 for a commit SHA ref) |
| Git-backed Python script read from GitHub | 0 |
| Every other object | 0 |

**Open questions, confirmed by TESTING item 4.8:**

- Which GitHub connection Civis uses to read these files, and whether the Robot user can call these endpoints. If every read fails with the same error, the error type and status show which.
- Whether the commits endpoint returns an array or one object, and whether its newest commit for a tag is the tagged commit or the newest on the branch. Until then, a file read for a tag carries the 17.1.13 note.
- Whether `content` is plain text or base64.

Answered in the live test on November 10, 2026 (17.7): the file call returns a JSON array with one object, and `content` is plain text.

### 17.2 Results storage from the app, job settings, Setup page, and test summary (November 4, 2026)

**Why.** Setup asked the admin to copy the database and schema into the Service, and to find a database admin to create the schema before the first scan. Both were extra steps, and the first test had no way to report its setup state without someone reading client data. These changes shorten the path, check the setup from inside the app, and give a summary of counts that can be shared. Approved by Rob on November 4, 2026, before release candidate `v0.1.0-rc3`.

**Standing rule (Rob, November 4, 2026).** The tool treats everything in Civis as read-only. The only things it writes are: the results schema and the five tables it creates in it, rows in those tables, runs of the scanner job (started from the app), and the CSV run output attached to each scanner run. It never creates, edits, shares, archives, or deletes any other Civis object, including the scanner job's settings and the Service. Decision 2 (section 9) stands. The "By design" section of SECURITY.md stays exactly as written.

**Robot user note.** Without a Robot user, admins use a dedicated service account, not a personal account: if a person's account is deactivated, the Service stops working and the schema belongs to that person's database user, which a database admin then has to reassign. The Setup page checks that one account owns the scanner job, the Service, and the database credential (README "Before you start").

#### Part A: set up results storage from the app (replaces 12.9 and 13.2)

| # | Choice | Status |
|---|---|---|
| 17.2.1 | When the results state is "schema missing" or "no tables", every page shows a **Set up results storage** button: a POST form with the existing CSRF check. Nothing runs on page load or on a GET. | Approved by Rob on November 4, 2026 |
| 17.2.2 | The POST reads the job's settings fresh, then runs `CREATE SCHEMA IF NOT EXISTS <schema>` and the five `CREATE TABLE IF NOT EXISTS` statements from `common/schema.py` (the scanner's own DDL), through `civis.io.query_civis` with the job's database and credential. No `GRANT`, `DROP`, or `ALTER`. **Implementation choice:** the schema is first looked up (in `pg_catalog.pg_namespace` since 17.2.21), and `CREATE SCHEMA` runs only if it is missing. PostgreSQL checks the CREATE privilege on the database before it applies `IF NOT EXISTS`, so without the lookup a user who cannot create schemas would fail again after a database admin created the schema for them, and the button could never create the tables. | Approved by Rob on November 4, 2026 |
| 17.2.3 | If the schema step fails, the app says the database user cannot create schemas and shows one statement for a database admin: `CREATE SCHEMA <schema> AUTHORIZATION <database user>;`. The user is the `username` from `credentials.get` on the `RESULTS_DB` credential: used as is when it is a plain identifier, double-quoted with inner quotes doubled otherwise, and `<database user>` with one sentence on where to find it when it is empty, too long, or has a backslash or control character (`sql.quoted_identifier`). After the admin runs it, the same button creates the tables. If the existence lookup itself fails, no statement is shown. | Approved by Rob on November 4, 2026 |
| 17.2.4 | Failures show the step (schema or tables) and the error type (class name and HTTP status) only, never the SQL error text. | Approved by Rob on November 4, 2026 |
| 17.2.5 | **Run scan** stays off while the schema is missing, with one line pointing to the button. With the schema but no tables, Run scan stays on. The scanner still creates its tables at the start of each run. | Approved by Rob on November 4, 2026 |
| 17.2.6 | The results cache is cleared after setup. | Approved by Rob on November 4, 2026 |

#### Part B: the app reads its database settings from the scanner job

| # | Choice | Status |
|---|---|---|
| 17.2.7 | The app reads the job with `scripts.get_containers(SCANNER_JOB_ID)` and takes the database and credential from the `RESULTS_DB` argument (or a fixed value set on the parameter) and the schema from `RESULTS_SCHEMA`. The database ID is passed to `civis.io`. civis 2.7.1 keeps the case of keys inside `arguments`, so `RESULTS_DB` is read as is (checked in the 2.7.1 wheel's `response.py`). | Approved by Rob on November 4, 2026 |
| 17.2.8 | **Accepted Database parameter shapes** (`app/job_settings.py`), recorded as a label, never the values: `object` (`{"database": <id>, "credential": <id>}`, the shape Civis's "Script Parameters" help describes for a Database argument); `object_without_credential` (`{"database": <id>}`, default credential); `json_text` (the same object as JSON text, as in that help article's API example); `object_id_keys` (`database_id` and `credential_id`, or camelCase, plausible); `database_id_only` (a bare ID, plausible). Anything else is `not_recognized`, and an empty value is `missing`. The civis 2.10 API spec types `arguments` only as an object. **The live test confirms the real shape** (TESTING item 1.10 records the label). | Approved by Rob on November 4, 2026 |
| 17.2.9 | `RESULTS_DATABASE`, `RESULTS_SCHEMA`, and `RESULTS_CREDENTIAL_ID` are removed from the app, README, TESTING.md, `.env.example`, and the local preview, with no fallback, since no release used them outside testing. | Approved by Rob on November 4, 2026 |
| 17.2.10 | Each worker keeps the job settings for 5 minutes (a failed read for 20 seconds). The Setup page, the test summary, and the setup POST read them fresh. A change clears the results cache. A missing SCANNER_JOB_ID keeps the "no job ID" state; an unreadable job turns Run scan off with a clear message, and unusable settings show a configuration message and send no SQL. | Approved by Rob on November 4, 2026 |
| 17.2.11 | The schema from the job goes through `sql.identifier`, as before. | Approved by Rob on November 4, 2026 |

#### Part C: Setup page

| # | Choice | Status |
|---|---|---|
| 17.2.12 | A **Setup** page in the navigation runs ten read-only checks (`app/setup.py`), each with pass, warning, fail, or review, a one-line reason, and the fix: (1) job found and readable; (2) job settings match the README: image and tag, repository, a release tag (fail on `main` or a branch; warning for a `v` name that is not a release tag), command, CPU, memory (plus 512 MB per `MAX_CONCURRENCY` thread above 4), and disk, with larger resources a warning; (3) job git credential blank; (4) parameters; (5) one owner; (6) sharing counts (review); (7) this app's Service; (8) frame rule; (9) results storage; (10) latest scan. Users are compared by ID where the response has one, otherwise by user name. | Approved by Rob on November 4, 2026 |
| 17.2.13 | The pinned image names and tags come from the header of each requirements file (`common/release.py`), the same files `docker/check_image.py` reads, so there is one source of truth. A test checks that the README shows the same values. | Approved by Rob on November 4, 2026 |
| 17.2.14 | **Service lookup.** Neither the civis 2.10 API spec nor Civis's public help names an environment variable that holds a Service's own ID (read November 4, 2026: "Advanced Deployments" names `CIVIS_SERVICE_PORT`, `CIVIS_SERVICE_HEALTH_PATH`, `CIVIS_SERVICE_VERSION`, `CIVIS_PERMISSION_SET_ID`, and `REPO_PATH_DIR`; "Civis Service Deployment" names `REPO_HTTP_TOKEN`, a GitHub token Civis inserts when the deploying user's profile has GitHub credentials, which the app never reads). So the app lists the Services its user can see (`services.list`, at most 1,000) and keeps those whose git repository is this one. Exactly one match is checked: same git reference as the job, the README image, and no credentials attached. Otherwise the line is review with the count. Methods: `environment_variable` (unused), `single_match`, `several_matches`, `none`, `list_failed`. Variables in the app's own process that end in `_PASSWORD` are counted, never named. | Chosen in Prompt 23, approved by Rob on November 4, 2026 after review |
| 17.2.15 | **Implementation choices.** Line 5 also compares the job's `running_as` user (the spec's "the user this job will run as") when the response has it, as the role "job runs as". The app's user is read with `users.get_me` where it exists and `users.list_me` otherwise: the Service image's civis 2.7.1 has only `list_me`, and the tool's own v3 rules flag a direct `list_me` call. Line 9 reads all five tables with one `SELECT ... UNION ALL` statement. The page names the `GITHUB` parameter only to check its type; the token test now bans the token's variable names (`GITHUB_PASSWORD`, `GITHUB_USERNAME`, `GITHUB_ID`, `GH_TOKEN`, `REPO_HTTP_TOKEN`) instead of the word. Civis calls: `scripts.get_containers`, `scripts.list_containers_shares`, `users.list_me`, `credentials.get`, `services.list`, `services.get`, and `services.list_shares`, all in civis 2.7.1. The page logs nothing; errors show as an error type. | Chosen in Prompt 23, approved by Rob on November 4, 2026 after review |

#### Part D: test summary

| # | Choice | Status |
|---|---|---|
| 17.2.16 | **Build test summary** on the Setup page (a GET) opens a text box with a Copy button (`app/static/js/copy-summary.js`; without JavaScript the text is copied by hand). It holds the tool version (the job's reference if it is `v` plus numbers and dots with an optional `-rcN`, otherwise "other"), the ten Setup lines by number, short ID, and result, the Database shape label, the Service lookup method, sharing counts, and for one scan (newest by default, with a select list of run IDs): status, minutes, the `RUN` line counts, scanned, partly scanned, and not scanned per object type, affected and advisory objects and total findings, error lines counted by error type and status, the number of other log lines, and the TESTING 4.8 counts; then checklist rows saved by people and the number of runs in `scan_runs`. | Approved by Rob on November 4, 2026 |
| 17.2.17 | Built from an allow list (`app/summary.py`): every value is an integer, a run ID that matches the scanner's generated pattern (`run-<UTC time>-<6 hex>`), a fixed label, or an error token (a class name starting with a capital letter, with an optional `status=NNN`). Anything else becomes "other". The log is read with the existing paging, at most 50 pages of 1,000 lines; past that it says "log partly read" with the line count. **Implementation choice:** `TABLE_WRITE_FAILED`, `OUTPUT_FAILED`, and `FATAL` lines are counted too, the same way. | Approved by Rob on November 4, 2026 |
| 17.2.18 | Tests seed made-up names, log lines, and error messages with a marker string and check that no marker reaches the summary, and check that the 4.8 counts equal the TESTING.md query run in SQLite on the same dry-run data. | Approved by Rob on November 4, 2026 |

#### Part E: SQL scope test and SECURITY.md

| # | Choice | Status |
|---|---|---|
| 17.2.19 | `tests/test_sql_scope.py` drives every code path that sends SQL with a recording fake `civis.io` and checks each statement: it starts with `CREATE SCHEMA IF NOT EXISTS`, `CREATE TABLE IF NOT EXISTS`, `SELECT`, `INSERT`, or `DELETE`; names only the results schema's five tables or reads `pg_catalog.pg_namespace` or `pg_catalog.pg_tables` (no other catalog object, and no `information_schema`, since 17.2.21); contains no `GRANT`, `REVOKE`, `DROP`, `ALTER`, `TRUNCATE`, `UPDATE`, `COPY`, or `UNLOAD`; and holds one statement. Another test fails if a new module starts sending SQL. The write-call test in `tests/test_security.py` stays. | Approved by Rob on November 4, 2026 |
| 17.2.20 | SECURITY.md, outside "By design": what the tool writes (the standing rule above); a new section, "What Civis records when the tool runs" (hidden query records, hidden import records and files, and a run plus its CSV per scan, all new records); and who owns the schema (the database user behind `RESULTS_DB`; others have no access by default, apart from superusers). The README says the same, which closes its gap about default privileges. | Approved by Rob on November 4, 2026 |

#### Local preview

New `--state` values: `job-unreadable`, `database-unrecognized`, `schema-refused` (shows the admin statement), `tables-missing`, and `setup-failures` (several Setup lines fail). `schema-missing` now looks like a new install, and the button succeeds there. The preview's made-up scanner job and Service match the README, except in `setup-failures`.

#### Approved for after the live test, before v0.1.0

- **Resume a stopped scan from the app.** This removes the `RUN_ID` parameter, so the app starts a resume without anyone editing the job. **Built in 17.13 (November 17, 2026):** the scanner decides by itself whether to resume, and Run scan starts it as before.
- **Frame rule enforced by default** once TESTING item 2.1 confirms the parent address, so `CIVIS_FRAME_ANCESTORS_REPORT_ONLY` is no longer a setup step. Done in 17.7.14 (November 10, 2026).

#### Considered and rejected

- **The app creating the scanner job.** Rejected under the standing read-only rule: the app would create and edit a Civis object other than the results schema, its tables, scanner runs, and their CSV outputs. **Note (November 17, 2026, 17.14):** the app still does not create the scanner job. The install script (`install/civis_install.py`) is a separate script that an admin reads, sets, and runs by hand as a Civis Python script; it is the one stated exception to the read-only rule (decided by Rob on November 13, 2026).

#### Changes after review (November 4, 2026)

Rob reviewed this section on November 4, 2026, approved the implementation choices above, and asked for these changes before `v0.1.0-rc3`.

| # | Change | Why |
|---|---|---|
| 17.2.21 | Every existence check (the results state check, the "Set up results storage" button, and Setup line 9) reads `pg_catalog.pg_namespace` for the schema and `pg_catalog.pg_tables` for the five tables, never `information_schema`, which the app no longer uses anywhere. The catalogs are searched for the lower-case schema name, because every name in the app's SQL is an unquoted identifier and the database stores those in lower case. The SQL scope test allows reads of those two catalog views only. **Requested by Rob on November 4, 2026; the lower-case search was chosen in Prompt 24.** | Redshift is based on PostgreSQL 8.0. Before PostgreSQL 9.3, `information_schema.schemata` lists only schemas owned by a currently enabled role, so a schema a database admin created and then granted to the `RESULTS_DB` user would look missing: the app would say the schema does not exist, the button would try `CREATE SCHEMA` and fail, and it would show an `AUTHORIZATION` statement the admin cannot run. The two catalog views list objects whatever the user's privileges. |
| 17.2.22 | If the schema existed before the click and a table statement fails, the app shows a statement for a database admin, `ALTER SCHEMA <schema> OWNER TO <database user>;`, built like the `AUTHORIZATION` statement (`sql.quoted_identifier`, or the `<database user>` placeholder). The message says this makes the `RESULTS_DB` user the owner, which matches the README's ownership model, and that the button then creates the tables. If the click itself created the schema, the message keeps the error type only. **Requested by Rob on November 4, 2026.** | The database user most likely has no CREATE privilege on a schema someone else created. |
| 17.2.23 | A failed `CREATE SCHEMA` now says the schema could not be created and that the most common reason is that the database user cannot create schemas, with the error type and the `AUTHORIZATION` statement. **Requested by Rob on November 4, 2026.** | The failure can have other causes, so the message no longer states one as fact. |
| 17.2.24 | After the setup POST, the app redirects to the Overview (`/?storage=<result>&error=<token>`). The query string carries only a result key from a fixed list (`created`, `created_existing`, `schema_failed`, `schema_check_failed`, `tables_failed`, `tables_owner`, `not_ready`) and an error token that matches the summary's strict pattern (now `ERROR_TOKEN` in `app/backends/base.py`, shared by both). Anything else is ignored. The GET rebuilds the statement for a database admin from the scanner job's settings and the `RESULTS_DB` credential, never from the URL. No cookie or session is used, since the app runs in Civis's frame. A GET to `/setup/storage` returns 405. **Requested by Rob on November 4, 2026.** | The response to the POST rendered at `/setup/storage`, so a reload re-sent the POST and the browser asked to resubmit, inside the Civis frame too. |
| 17.2.25 | The test summary defaults to the newest scan whose `scan_runs` status is final (`succeeded`, `tables_failed`, or `failed`). The select list still offers every run, including a running one. With no finished scan, it defaults to the newest scan. **Requested by Rob on November 4, 2026; the fallback was chosen in Prompt 24.** | During the test, the newest scan is often still running and has no `RUN` line counts yet ("run_line: not_found"). |
| 17.2.26 | **Decision by Rob on November 4, 2026:** flag `REPO_HTTP_TOKEN`. Civis puts the deploying user's GitHub token into a Service under that name when the user's Civis profile has GitHub credentials. Setup line 7 checks only whether the variable is set and not empty, and never reads, keeps, shows, or logs its value. If it is set, the line is "review" (not fail, since the Robot user may need its GitHub connection for other work), with the reason "Civis added the deploying user's GitHub token to this Service; the app does not read it or contact GitHub." and the fix "To keep it out, deploy the Service as a user with no GitHub credentials on their Civis profile." A failing line stays a failure and gets both texts. The test summary adds `repo_http_token_present: yes` or `no`, and README "Create the Service" step 6 says the same in one sentence. The token test allows the name only in the one constant in `app/setup.py` and the summary's label, and a test checks a fake value never reaches the page, the summary, or a log. | The Service's own environment can hold a GitHub token even though the README says to attach no credentials. |
| 17.2.27 | The preview states now show what the Civis backend would show. `job-unreadable`: the job's runs, logs, run start, and CSV output fail like the job itself (a made-up error with status 404), so no run, progress, or results show, and Setup line 10 is the new result "unknown" ("The newest scan is not known, because the scanner job or its runs could not be read."), which `no-job-id` also uses. `first-scan-running`: the scanner creates its tables when it starts, so the tables exist and hold only the running scan's rows, with no setup button. The other new states were checked the same way and already matched: `database-unrecognized` (runs read, results not), `schema-missing`, `schema-refused`, and `tables-missing` (a new install with no runs), and `setup-failures`. **Requested by Rob on November 4, 2026.** | The preview is how Rob reviews the app's states, so a state Civis cannot produce would mislead the review. |

### 17.3 Safety guards before the live test (November 4, 2026)

**Why.** Nothing the tool does may change any data or object in the test organization's Civis, other than the objects and tables the tool itself creates. A review of every write path at `v0.1.0-rc3` found the scanner's Civis calls are reads, except attaching its CSV to its own run, and all SQL stays in the results schema. Two gaps remained, both configuration mistakes, not normal use. These guards close them, and the live test moves to `v0.1.0-rc4`.

#### Part A: Run scan starts only this tool's scanner job

| # | Choice | Status |
|---|---|---|
| 17.3.1 | `POST /scan/start` started whatever job `SCANNER_JOB_ID` named. If the ID were mistyped as one of the organization's own container scripts, Run scan would run that job, and that job could change their data. Now, inside the POST and under the existing start lock, the app reads the job fresh and starts it only if its git repository URL is this repository (compared like the Setup page: scheme, `.git`, a trailing slash, and case do not matter), its command is exactly the README command apart from leading and trailing spaces, and its Docker image name is the pinned scanner image's name. A read failure starts nothing. The image tag, resources, and parameters stay Setup page checks and do not block a start. | Requested by Rob on November 4, 2026 |
| 17.3.2 | The check is one function, `common/release.scanner_job_mismatches`, used by the start path, the job settings, and Setup lines 1 and 2, so they cannot disagree. Line 1 fails and names which identity fields differ; line 2's command check is now exact, as above (it used to ignore extra spaces inside the command). The Overview button is off, with one line pointing to Setup lines 1 and 2. | Requested by Rob on November 4, 2026 |
| 17.3.3 | **Chosen in Prompt 26:** a job that fails the check also gives no usable job settings (problem `not_scanner_job`). The app then reads no results with that job's `RESULTS_DB` and `RESULTS_SCHEMA`, the setup button creates nothing with them, the job's runs, logs, and run outputs are never read or downloaded, and Setup line 10 says the newest scan is not known. Otherwise the app would still use another job's parameters, and the setup button could create a schema or tables in a database that job names. Local preview gets a `not-scanner-job` state. | Requested by Rob on November 4, 2026 (the guard); the wider use was chosen in Prompt 26 |

#### Part B: the results schema holds only this tool's tables

| # | Choice | Status |
|---|---|---|
| 17.3.4 | The setup button, the scanner, and `RETENTION_DAYS` assume `RESULTS_SCHEMA` is a dedicated schema. If it named an existing schema that holds the organization's own tables, `CREATE TABLE IF NOT EXISTS` would add our tables there, and if one of their tables had one of our five names, inserts and retention deletes would run against it. One check in `common/schema.py`, shared by the app and the scanner, lists the schema's tables and views: `SELECT 'table' AS kind, tablename AS name FROM pg_catalog.pg_tables WHERE schemaname = '<schema>' UNION ALL SELECT 'view' AS kind, viewname AS name FROM pg_catalog.pg_views WHERE schemaname = '<schema>'` (lower-cased name, escaped with `common/sql.py`). The schema is dedicated when it holds nothing but our five table names; a view with one of our names counts as another object. Only the count is kept, shown, or logged, never the names. | Requested by Rob on November 4, 2026 |
| 17.3.5 | Setup button: if the schema exists and is not dedicated, it creates nothing and says the schema holds N other tables or views, so the tool will not use it, and to choose a new schema name in the scanner job's `RESULTS_SCHEMA` parameter. The redirect carries the count as digits only. Setup line 9 fails with the same reason and count (its title now says "a dedicated schema"). The test summary adds `results_schema_dedicated: yes`, `no`, or `unknown` (unknown when the schema does not exist yet or was not checked). Local preview gets a `schema-shared` state. | Requested by Rob on November 4, 2026 |
| 17.3.6 | Scanner: at the start of every run, before it creates or writes anything (tables, rows, retention deletes, the CSV), it runs the check. If the schema holds other tables or views, it logs one line, `FATAL error=SchemaNotDedicated reason=results_schema_holds_other_tables_or_views other_objects=N`, writes nothing, and exits with the configuration exit code 2. A missing schema works as before. **Chosen in Prompt 26:** if the check itself cannot run (a database error), the scan writes no tables, the same as when a table write fails (`TABLE_WRITE_FAILED`), still saves its CSV to its own run, and exits 3. | Requested by Rob on November 4, 2026 (the guard); the failed-check behavior was chosen in Prompt 26 |
| 17.3.7 | The SQL scope test allows reads of `pg_catalog.pg_views` alongside `pg_namespace` and `pg_tables`, and nothing else from `pg_catalog`. | Requested by Rob on November 4, 2026 |

### 17.4 Live test fixes (November 5, 2026)

**Why.** Setup of `v0.1.0-rc4` in the test organization's Civis found two bugs that block the live test. Both come from response shapes the test fakes did not match. Found in the first live test on November 5, 2026; fix approved by Rob on November 5, 2026. The live test moves to `v0.1.0-rc5`.

#### Finding 1: reads that return no rows

The results schema did not exist yet. The Overview said "Results could not be read" with Run scan on, instead of "The results schema does not exist yet" with the **Set up results storage** button, and Setup line 9 failed: "The check failed at step schema (error type: EmptyResultError)." A read-only diagnostic script run in Civis (civis 2.10, the same database and credential as `RESULTS_DB`) showed that `civis.io.read_civis_sql` returns the rows of a query that has at least one, and raises `civis.base.EmptyResultError` ("no output") for every query with zero rows, including `SELECT 1 AS x WHERE 1 = 0`. It runs the query as an export to a file, and Civis writes no file for an empty result. civis 2.7.1's `read_civis_sql` has the same check. `query_civis` was not affected. The fakes returned an empty list, so no test saw it.

So every existence check (the schema, the tables, the dedicated-schema check) and every read of an empty table failed. In the scanner, a first scan into a missing or new empty schema would have failed the dedicated-schema check, written no tables (`TABLE_WRITE_FAILED`), and exited 3.

| # | Fix | Status |
|---|---|---|
| 17.4.1 | `CivisResults._read` (app) and `CivisSink._read` (scanner), the only callers of `read_civis_sql`, treat `EmptyResultError` as zero rows and return an empty list (`common/civis_errors.is_empty_result`, which checks for civis.base's class). Every other error is raised as before. | Fix approved by Rob on November 5, 2026 |
| 17.4.2 | The fakes raise `EmptyResultError` by default whenever a read has no data rows: `RecordingIO` in `tests/civis_fakes.py` (which also records each such read in `empty_reads`) and the fakes in `tests/test_app.py` and `tests/test_output_and_runs.py`. With these fakes, 22 existing tests fail on the `v0.1.0-rc4` code. | Fix approved by Rob on November 5, 2026 |
| 17.4.3 | `tests/test_zero_rows.py` checks each path that can read zero rows: the app's results state check (a missing schema shows "The results schema does not exist yet", Run scan off, and the setup button), the existing-tables check, the dedicated-schema check on a new empty schema (dedicated, so setup continues), the setup button on a missing schema, reads of empty result tables, Setup line 9, and the test summary; in the scanner, the dedicated-schema check on a missing or new empty schema, `finished_object_ids`, `run_rows`, `latest_status`, `checklist_pairs`, and `run_starts`, a resume with no saved rows, and a first scan into a new empty schema that writes all five tables with no `TABLE_WRITE_FAILED` line and no retention `DELETE`. | Fix approved by Rob on November 5, 2026 |

#### Finding 2: the shape of the sharing lists

Setup line 6 said "Scanner job: not checked, because the scanner job could not be read. Service: not checked, because the app could not tell which Service it is (line 7)", although line 1 read the job and line 7 found the Service (`single_match`). The diagnostic showed that `scripts.list_containers_shares` and `services.list_shares` each return one civis Response object with `readers`, `writers`, and `owners`, not a list. `share_members` accepted only a list, and line 6 gave the "not checked" reasons for any response it could not use.

| # | Fix | Status |
|---|---|---|
| 17.4.4 | `share_members`, `sharing_counts`, and the test summary accept one object with `readers`, `writers`, and `owners` (the shape Civis returns) and a list of such objects. | Fix approved by Rob on November 5, 2026 |
| 17.4.5 | If a shares response was read but its shape is not recognized, line 6 says "the sharing list was read but its shape was not recognized", and the summary says `sharing_job: shape_not_recognized` (or `sharing_service`). "Not checked, because the scanner job could not be read" appears only when the job could not be read, and "because the app could not tell which Service it is (line 7)" only when line 7 found no single Service. **Implementation choice:** with no `SCANNER_JOB_ID`, line 6 says "not checked, because SCANNER_JOB_ID is not set". | Fix approved by Rob on November 5, 2026 |
| 17.4.6 | The fake shares in `tests/civis_fakes.py` and the local preview return the single-object shape. Tests keep one case with the list shape and several with unrecognized shapes. | Fix approved by Rob on November 5, 2026 |

### 17.5 Live test fixes, inventory (November 5, 2026)

**Why.** Setup of `v0.1.0-rc5` in the test organization's Civis passed. The first scan failed at the start of its inventory. Found in the first live test on November 5, 2026; fix approved by Rob on November 5, 2026. Scans in the live test move to `v0.1.0-rc6`.

#### What the live test showed

Counts, HTTP statuses, and error types only.

- Run scan started the scanner job. The run failed after about 1 minute with exit code 1. The scanner's own log lines were `RUN status=running`, `PHASE name=inventory state=start`, and `FATAL error=CivisAPIError`, with no `OBJECT_ERROR`, `CIVIS_GIT_FAILED`, or `TABLE_WRITE_FAILED` lines. The dedicated-schema check, table setup, `users.get_me`, and the "running" `scan_runs` row all worked. Scan history showed the run as Failed.
- A read-only check script, run in Civis as the same user (civis 2.10.0), repeated the inventory's list calls, first page only:
  - `users.list(account_status="all")` gives HTTP 404 at limit 1000 and at limit 50, in about 0.1 seconds, and `account_status="inactive"` also gives 404. `users.list` with no `account_status` (50 rows on page 1) and with `account_status="active"` (limit 1000: 65 rows, 4 seconds) work. So a user who is not a Civis admin cannot list inactive users, and `load_users`, the first call in `build_inventory`, was the FATAL.
  - `hidden=True` sent as a Python `True` works. Hidden lists, first page: Python scripts 0 rows, container scripts 50 rows (a full page), dbt 0, notebooks 0, Services 0, workflows 0.
  - `scripts.list_custom(hidden=True, archived="false")` gives HTTP 503 at limit 50 and at limit 10. Each request takes more than a minute before the 503, and with civis-python's default retries (429, 502, 503, 504 on GET, up to 10 tries or 600 seconds) one call took about 10 minutes. In the scanner, this call (`count_hidden` for custom scripts) would have stopped the scan the same way.
  - Visible lists (`archived="false"`, limit 50) all work: Python scripts, container scripts, custom scripts, dbt, notebooks, Services, and workflows.
  - civis 2.10's `Endpoint._make_request` holds one class-level lock (`civis.base`, shared by every endpoint) for the whole request, retries included. So one slow or retried call blocks every other API call in the process, including the scanner's worker threads. In the check, every call queued behind the hidden custom list waited for it.

#### Part A: the users list

| # | Fix | Status |
|---|---|---|
| 17.5.1 | `load_users` asks for `account_status="all"` first. If that fails with HTTP 403 or 404, it lists `account_status="active"` instead (limit 1000; the API's maximum is 10000). If that also fails, the scan continues with no user lookup. **Implementation choice:** a failure of the "all" list with any other status (or none) is raised as before, so the scan stops with a FATAL line (17.5.9), now after the shorter retries of 17.5.7. The whole list is read before it is used, so a page that fails partway leaves nothing half read. | Fix approved by Rob on November 5, 2026 |
| 17.5.2 | Owner active status: from the "all" list as before. From the active list, an owner found in it is active, and an owner not found is unknown (empty), never False, because the list does not show deactivated users. With no user list, every owner's active status is unknown. Owner names still come from each object's own owner field. | Fix approved by Rob on November 5, 2026 |
| 17.5.3 | **Implementation choice:** when the scan used the active list or had no user list, it writes one coverage row with `row_kind` `users` (empty `object_type` and `object_id`) and a fixed note with the HTTP status only: "Owner active status is only partly known. The scanning user could not list deactivated users (HTTP 404), so owners in the list of active users are marked active and all other owners are unknown." or "Owner active status is not known. The scanning user could not list users (HTTP 503), so every owner's active status is unknown." The status is left out when the error had none. The Overview shows the note under the "By object type" table, where the "Left out" coverage note already shows. A log line through `scan_log` records the case: `USERS source=all`, `USERS source=active status=404`, or `USERS source=none status=503`. **Implementation choice:** the test summary reports that line as `users_list: active status=404` (or `not_found`), from an allow list, so it no longer counts as an "other" log line. | Fix approved by Rob on November 5, 2026 |
| 17.5.4 | The synthetic client's `users.list` can refuse an `account_status` with a 404-shaped error (`users_list_errors` in the instance file), raised when the first page is read, as civis-python's paginated iterator does. The default synthetic instance refuses "all" and "inactive", so the dry run and the local preview follow the live behavior. Tests cover the "all" list, the active list (403 and 404), no list, a failure with no status, and another status that is raised. | Fix approved by Rob on November 5, 2026 |

#### Part B: hidden counts (changes decision 11)

Decision 11 said to skip hidden objects and count them in coverage. The count is unsafe: the hidden custom script list cannot be read (HTTP 503 after more than a minute per request), the hidden container list is at least a full page (counting it means many more calls from the 500-call budget), and the other hidden lists are empty. A capped count does not help, because one request to the hidden custom list is the problem, and the civis lock means that request blocks the whole scan. **Decision 11 is now: skip hidden objects, and do not count them.**

| # | Fix | Status |
|---|---|---|
| 17.5.5 | `count_hidden`, `listed_rows`, and `CoverageCounts.hidden_skipped` are removed. Each inventory module lists visible rows with `InventoryContext.list_all` as before, so hidden objects are still skipped (they are not in the visible lists) and nothing else changes in what is scanned. No list call sends `hidden` (a test checks). The final `RUN` line's `api_calls` drops by the hidden list pages, at least 7 per scan. | Fix approved by Rob on November 5, 2026 |
| 17.5.6 | The `hidden_skipped_count` column stays, because the tables already exist in the test organization's schema and every SQL statement must stay `CREATE ... IF NOT EXISTS`, `SELECT`, `INSERT`, or `DELETE`. The scanner writes NULL to it. The Overview line "Hidden objects skipped" shows only when the value is above 0, so it does not show for new scans. The Overview adds one fixed sentence under the "By object type" table: "Hidden objects (workflow-created copies and Civis's own query and import jobs) are not scanned or counted." The test summary never reported hidden counts, so it is unchanged. | Fix approved by Rob on November 5, 2026 |

#### Part C: retries

| # | Fix | Status |
|---|---|---|
| 17.5.7 | `live_run` creates `civis.APIClient(retries=civis_retrying())` (`scanner/ratelimit.py`): a `tenacity.Retrying` that stops after 4 tries or once 120 seconds have passed, with `wait_random_exponential(multiplier=2, max=30)`, a `retry_error_callback` that returns the last result, and `reraise=True`. tenacity checks the time after each try, so a request that takes more than a minute gets 2 tries. civis-python keeps its own rules for which status codes and verbs are retried (429, 502, 503, 504 on GET; 429 and 503 on POST) and still waits at least the `Retry-After` header. Tests drive the policy through civis-python's own `retry_request` with a made-up session. | Fix approved by Rob on November 5, 2026 |
| 17.5.8 | **Known limit, no change in this build:** a request that gets no response holds civis's lock with no time limit, because civis sets no request timeout. The code (`scanner/ratelimit.py` and `live_run`) notes this. The app (civis 2.7.1) is unchanged. **Changed by 17.12, Part C:** every scanner request to the Civis API has a 15-second connect and 120-second read timeout. | Fix approved by Rob on November 5, 2026 |

**tenacity.** tenacity 9.1.4 is in the scanner image as a civis dependency (checked in the pinned image by digest, with no network). Importing it and building the policy changes no installed package (`pip freeze --all` before and after is the same). `requirements-scanner.txt` now pins `tenacity==9.1.4`, like the image's other packages the scanner imports, so the test image build checks it (`docker/check_image.py versions`). The local `.venv` had tenacity 9.2.1 and now matches the image.

#### Part D: the FATAL line and the scan_runs row

| # | Fix | Status |
|---|---|---|
| 17.5.9 | The FATAL line adds the HTTP status when the exception has an integer `status_code`, and the step from a fixed allow list (`scan_log.FATAL_STEPS`): `setup`, `schema_check`, `tables`, `scanning_user`, `inventory_users`, `inventory_list_<object type>` (Python, container, custom, and dbt scripts, notebooks, Services), `inventory_workflows`, `inventory_archived_jobs`, `code_and_logs`, `save_results`, `output`, and `retention`. For example, `FATAL error=CivisAPIError status=404 step=inventory_users`. (**Changed by 17.12, Part B:** a failed list no longer stops the scan; an `inventory_list_<type>` or `inventory_workflows` FATAL for a list now means all seven lists failed.) `scan_log.fatal` rejects an unknown step. **Implementation choice:** `run_scan` tracks the step in a small object that `build_inventory` also updates through a callback, logs the FATAL line itself, and raises `ScanFailed`. `main` logs `step=setup` only for a failure before `run_scan` starts (creating the client or the sink). The test summary reports the step as `fatal_step`, from the same allow list. | Fix approved by Rob on November 5, 2026 |
| 17.5.10 | When a scan stops with FATAL after its "running" `scan_runs` row was written, and the tables are usable, it appends a final row with status "failed" and `finished_at`, the same way a normal finish appends its row. Best effort: if that write fails, it logs `TABLE_WRITE_FAILED` and still exits 1. `SchemaNotDedicated` still writes nothing and keeps its own FATAL line, and a finished run ID (`AlreadyFinished`) is unchanged. | Fix approved by Rob on November 5, 2026 |
| 17.5.11 | Tests (`tests/test_fatal.py`): the FATAL line with and without a status, unknown steps rejected, the failed row after a FATAL in the users list, a list call, and the code scan, a failed row that cannot be written, no failed row when the running row was not written, and no row when the schema check fails. | Fix approved by Rob on November 5, 2026 |

### 17.6 Speed build (November 6, 2026)

**Why.** Setup of `v0.1.0-rc5` passed, and scans moved to `v0.1.0-rc6`. Scan A got past the `v0.1.0-rc5` failure, but it was still in Inventory after about 1.5 hours and was canceled. Found in the first live test on November 5 and 6, 2026; approved by Rob on November 6, 2026. Scans in the live test move to `v0.1.0-rc7`, with `LOOKBACK_DAYS` set to 30.

#### What the live test showed

Counts, timings, and HTTP statuses only.

- A read-only check script, run in Civis as the scanning user (civis 2.10.0), read every row of the visible, non-archived lists the scanner reads, 50 per page, sorted by `updated_at` newest first, with no detail calls. Rows: Python scripts 426, container scripts 4,768, custom scripts 5,553, dbt scripts 9, notebooks 68, Services 24, workflows 165.
- **Template copies.** 4,690 of the 4,768 container script rows and 73 of the 426 Python script rows have `from_template_id` set, and every one of those IDs is also in the custom script list. Rows with `is_template` true: 5 Python, 2 container. So each of those 4,763 custom scripts was inventoried twice, under two object types with the same object ID, and cost two detail calls.
- Custom scripts by `backing_script_type`: container 5,425, python 73, sql 54, javascript 1.
- **Scripts that ran or were updated in the window** (last run finished, started, or created time, or `updated_at`), not counting template copies: 30 days: Python 58, container 12, dbt 0, custom 221 (all Python-capable). 200 days: Python 83, container 18, dbt 1, custom 274 Python-capable. 365 days: Python 92, container 24, dbt 1, custom 305 Python-capable.
- **`updated_at` does not change when a script runs.** Of the 220 custom scripts that ran in the last 30 days, 208 were last updated before that; of the 96 Python scripts that ran, 85. Every list came back in `updated_at` order.
- **Timing.** The custom list took 327 seconds for 112 pages (slowest page 60.6 seconds). The other lists took about 1 second per page or less. Detail calls take 0.2 to 0.4 seconds. Inventory made about 11,800 calls at the default budget of 500 per 5 minutes (100 per minute), one at a time behind civis's lock: over 2 hours before the code and log scan started.
- The check's own estimate with the changes below: about 17 minutes for a whole scan with a 30-day window, about 19 minutes with 200 days, and about 20 minutes with 365 days.
- Civis's help says custom scripts have no code or configuration of their own and "automatically inherit all changes from the backing script", and each custom script has its own parameter values. So a fix in a template's backing script fixes every custom script made from that template.
- Civis's start-run call (`POST /scripts/containers/{id}/runs`) takes only the job ID, so the app cannot pass a lookback window with Run scan.
- In the live test, `civis.io.read_civis_sql` took 4 to 6 seconds per read (15 seconds for the first one) and `civis.io.query_civis` about 2 seconds.

#### Part A: template copies

| # | Change | Status |
|---|---|---|
| 17.6.1 | Inventory lists every type first, then chooses the rows to read. In the Python, container, and dbt script lists, a row with `from_template_id` set is a custom script: it is skipped there when the custom list returned the same ID, and counted as a template copy for that type (`CoverageCounts.template_copies`). A copy the custom list did not return is read under its own type, as before, so nothing is lost. | Approved by Rob on November 6, 2026 |
| 17.6.2 | **One inventory item per object ID.** Places that assume it: `Inventory.by_id`, the checkpoints and resume (`finished_object_ids`), `objects` and `findings` rows and `_dedupe_findings`, checklist pairs (object ID and rule ID), workflow references (`references` by job ID), archived jobs run by workflows (`known`), and the web app (every page keys objects by ID). Tests check that the synthetic instance, which now has template copies, gives one item and one `objects` row per ID. | Approved by Rob on November 6, 2026 |
| 17.6.3 | Every ID seen in a script list (read, outside the window, template copy, or not Python) is known, so a workflow reference to it never calls `jobs.get`. Archived jobs run by active workflows are found and read as before. **Implementation choice:** "known" is the four script lists' IDs plus every inventoried item's ID (as before), not the notebook, Service, and workflow list IDs, because `jobs.get` takes job IDs. | Approved by Rob on November 6, 2026; the implementation choice is for review |
| 17.6.4 | Templates are read once per scan (one `TemplateCache`), shared with archived custom scripts run by workflows. | Implementation choice |
| 17.6.5 | The synthetic instance has template copies in the Python, container, and dbt lists, one copy the custom list does not return (208), and one listed template backing script (108, `is_template` true, with a made-up `list_me` call), so the dry run and the preview show copies, a backing script link, and a template with findings. The preview's generated custom scripts are listed under their backing type too. | Implementation choice |

#### Part B: `LOOKBACK_DAYS` in inventory

| # | Change | Status |
|---|---|---|
| 17.6.6 | Order: list every type (all pages, as before), then choose rows (template copies, rows that cannot run Python on the list row, then the window), then make the detail calls. | Approved by Rob on November 6, 2026 |
| 17.6.7 | A Python, container, custom, or dbt script is kept when its last run time (`last_run` `finished_at`, else `started_at`, else `created_at`, the order of `last_run_fields`) or its `updated_at` is at or after the cutoff: the scan's start minus `LOOKBACK_DAYS`. A row with neither time is outside the window. Others are counted as outside the window (`CoverageCounts.outside_window`) and get no detail call. The existing row checks still apply (custom scripts on SQL, R, or JavaScript templates, notebooks in other languages). | Approved by Rob on November 6, 2026 |
| 17.6.8 | **Notebooks, Services, and workflows are always kept:** their list rows have no reliable last-use time, and they are few. | Approved by Rob on November 6, 2026 |
| 17.6.9 | **No early stop on the sorted lists.** The lists come back newest `updated_at` first, but `updated_at` does not change when a script runs, so stopping at the window's edge would miss scripts that ran but were not edited (208 of the 220 custom scripts that ran in the last 30 days in the live test). Every page is read and every row checked. | Approved by Rob on November 6, 2026 |
| 17.6.10 | The cutoff uses the scan's start; a resumed run uses its first start, as the runner already does for `scan_runs`. `LOOKBACK_DAYS` still also decides whose run log is read (measured from the scan's time, as before). | Approved by Rob on November 6, 2026 |
| 17.6.11 | **Default changes from 200 to 400 days (decided by Rob),** so jobs that run once a year are kept even when a yearly run is a few weeks late. The range stays 1 to 3650. One source: `common/release.DEFAULT_LOOKBACK_DAYS` and `LOOKBACK_DAYS_RANGE`, used by `scanner/config.py` and the app. Changed in the scanner config, the app's fallback (Scan history's "Lookback window"), the local preview's made-up job, the README, this plan, and tests. The live test uses 30. | Decided by Rob on November 6, 2026 |
| 17.6.12 | **Coverage, no column change.** Per object type, `outside_window` and `template_copies` rows (`row_kind` of 14 and 15 characters; the column is `VARCHAR(16)`) with the count in `found_count`, written only when above 0. The Overview's "By object type" table counts the objects in the window as Found, and one fixed sentence under it gives the number left out: "1,234 scripts that have not run or changed in the last 400 days were left out. To include them, raise LOOKBACK_DAYS on the scanner job." (the days from the scan's `scan_runs.parameters`). Template copies get no Overview text: they are counted once, as custom scripts. | Approved by Rob on November 6, 2026 |
| 17.6.13 | **Next to Run scan,** the Overview says which window a scan will use: "A scan checks scripts that ran or changed in the last 400 days (LOOKBACK_DAYS on the scanner job)." The value is the job's `LOOKBACK_DAYS`: the saved argument, the parameter's fixed value, or the parameter's default (changed in review, 17.6.34), else 400, read with the job settings the app already reads (`JobSettings.lookback_days`). A saved value that is not a whole number from 1 to 3650 says the scan would stop before it starts. Nothing is said when the job could not be read or is not this tool's scanner job. | Approved by Rob on November 6, 2026 |
| 17.6.14 | **Setup line 4** accepts `LOOKBACK_DAYS` as an optional Integer parameter: another type is a warning, and a value outside 1 to 3650 is a fail. | Approved by Rob on November 6, 2026 |
| 17.6.15 | **Run scan cannot pass a window:** Civis's start-run call takes only the job ID. To change the window, change the job's `LOOKBACK_DAYS`. | Approved by Rob on November 6, 2026 |

#### Part C: inventory counts and progress

| # | Change | Status |
|---|---|---|
| 17.6.16 | One `INVENTORY` line per listed type through `scan_log`, counts only, after every list is read and before any detail call: `INVENTORY type=container_script listed=4768 kept=12 outside_window=66 template_copies=4690 not_python=0`. `listed` is every row the list returned, and the other four add up to it. `not_python` counts only rows the list row shows cannot run Python; detail calls can find more (dbt off the default image, Shiny Services), which stay in the coverage table's `not_python` rows. Workflows get a line too (all kept). | Approved by Rob on November 6, 2026 |
| 17.6.17 | During the detail calls, `PROGRESS phase=inventory objects_done=N objects_total=M` every 50 objects or 30 seconds, at the start, and once at the end, where M is the number of kept rows, workflows included. The runner's one inventory PROGRESS line after the fact is removed. | Approved by Rob on November 6, 2026 |
| 17.6.18 | The app keeps inventory progress (`Progress.inventory_done` and `inventory_total`). Scan history and the scan status API show "1. Inventory" with "N of M objects" while it runs, and the headline "Inventory: N of M objects read". When inventory is done, the step says how many objects were listed (the code scan's total). **Words changed by 17.12, Part D:** "Inventory: checking N of M listed objects", then "N Python objects found". | Approved by Rob on November 6, 2026 |
| 17.6.19 | New FATAL step `inventory_details` (the detail calls of the kept scripts, notebooks, and Services) in `scan_log.FATAL_STEPS` and the summary's allow list. `inventory_list_<type>` still names the list calls, and `inventory_workflows` the workflow list and the workflows' detail calls, as before. | Approved by Rob on November 6, 2026 |
| 17.6.20 | The test summary reports, per type, the `INVENTORY` counts (`inventory:` lines, from an allow list; a line that does not match is `other: not_recognized`) and the scan's `lookback_days` from `scan_runs.parameters` (`not_recorded` when absent). `INVENTORY` lines no longer count as other log lines. | Approved by Rob on November 6, 2026 |

The dry run of the synthetic instance logs:

```
INVENTORY type=python_script listed=11 kept=9 outside_window=1 template_copies=1 not_python=0
INVENTORY type=container_script listed=10 kept=7 outside_window=1 template_copies=2 not_python=0
INVENTORY type=custom_script listed=7 kept=5 outside_window=1 template_copies=0 not_python=1
INVENTORY type=dbt_script listed=3 kept=2 outside_window=0 template_copies=1 not_python=0
INVENTORY type=notebook listed=3 kept=2 outside_window=0 template_copies=0 not_python=1
INVENTORY type=service listed=5 kept=5 outside_window=0 template_copies=0 not_python=0
INVENTORY type=workflow listed=5 kept=5 outside_window=0 template_copies=0 not_python=0
PROGRESS phase=inventory objects_done=0 objects_total=35
PROGRESS phase=inventory objects_done=35 objects_total=35
RUN run_id=run-... status=succeeded objects_total=31 objects_scanned=31 api_calls=87 github_tarball_requests=8 github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4
```

#### Part D: app page speed

Reads per page, measured with the recording fakes (two completed scans), as `read_civis_sql` + `query_civis`, with a cold cache and then the same page again with a warm cache. `tests/test_read_counts.py` checks the "after" counts. The counts are the same with 100 preview rows as with 1,000 (17.6.33): two scans are four `scan_runs` rows, well under either limit.

| Page | Before: cold | Before: warm | After: cold | After: warm |
|---|---|---|---|---|
| Overview | 7 + 0 | 0 | 4 + 2 | 0 |
| Inventory | 7 + 0 | 0 | 2 + 2 | 0 |
| Findings | 7 + 0 | 0 | 3 + 2 | 0 |
| Scan history | 7 + 0 | 0 | 4 + 2 | 0 |
| Setup | 6 + 0 | 3 + 0 | 0 + 3 | 0 + 2 |
| Test summary | 9 + 0 | 3 + 0 | 3 + 3 | 0 + 2 |
| Scan status API | 3 + 0 | 0 | 0 + 2 | 0 |

| # | Change | Status |
|---|---|---|
| 17.6.21 | Reads whose result is small by design use `civis.io.query_civis` with `preview_rows=100` (changed from 1,000 in review, 17.6.33) and take the rows from the query's own response (`result_columns`, `result_rows`): the catalog check, the dedicated-schema check, Setup line 9's row counts, and the `scan_runs` rows. A result with 100 preview rows or more may be cut, so it is read again with `read_civis_sql`. `scan_runs` holds two rows per scan, so its read falls back to `read_civis_sql` after 50 scans, which is expected. The API returns preview values as text (or None), so values are converted by column type where it matters (`normalize_row`); a zero-row result is normal there. The objects, findings, coverage, and checklist rows, which can be large, keep `read_civis_sql`. The scanner's reads are unchanged. | Approved by Rob on November 6, 2026 |
| 17.6.22 | **Repeated reads in one request.** The existence and dedicated-schema checks are one catalog read: the schema's own row from `pg_catalog.pg_namespace`, then `common/schema.schema_objects_sql` (the scanner's own tables-and-views check). A small read with the same SQL is sent once per request (a memo on Flask's `g`, cleared by any write), so the Overview's check and Setup line 9 share it. Inventory reads only objects and findings, and Findings also the checklist. The 5-minute job settings cache and the results cache are unchanged. | Approved by Rob on November 6, 2026 |
| 17.6.23 | The SQL scope test and the civis 2.7.1 compatibility test pass with no new statement kinds (`preview_rows` is a `query_civis` argument in 2.7.1). The recording fake answers `query_civis` like civis 2.7.1 and keeps writes (`queries`) apart from reads (`reads`, `full_reads`, `small_reads`). | Approved by Rob on November 6, 2026 |
| 17.6.24 | **Known limit, not changed:** Scan history reads objects and findings for each completed scan it lists (up to 10), cold once per worker. The results cache keeps 12 run tables, so with more than about 6 completed scans those reads repeat on later page loads. | For review |

#### Part E: progress messages and the Run scan button

| # | Change | Status |
|---|---|---|
| 17.6.25 | `app/static/js/busy.js` shows "Working. This can take up to a minute." in a status region at the top of every page as soon as a slow action starts: the "Set up results storage" form, the Setup link, Build test summary, the summary's Build summary form, and Back to Setup. Plain clicks only; it hides when the page comes back from the browser's history. | Approved by Rob on November 6, 2026 |
| 17.6.26 | `app/static/js/run-scan.js` (the Overview only) sends Run scan with `fetch`. The button changes to "Scan running" without a reload; the page asks `/api/scan-status` every 15 seconds only while a run is starting or active, and changes the button back when it ends (off if the app says Run scan is off), with "The scan has ended. Reload this page to see its results." A run Civis does not list yet gets about 2 minutes. `POST /scan/start` answers JSON (notice key, fixed message, run ID) when the request asks for JSON, and redirects a form post as before; the CSRF and job checks are unchanged. While a run is active, the Overview keeps the form with a disabled "Scan running" button, so it can come back. | Approved by Rob on November 6, 2026 |
| 17.6.27 | Both scripts are vendored, with no inline script and no change to the Content Security Policy. Without JavaScript, every action works as before. `tests/test_scripts_js.py` runs both scripts under Node with a stand-in page (skipped without Node). | Approved by Rob on November 6, 2026 |

#### Part F: templates in the app

| # | Change | Status |
|---|---|---|
| 17.6.28 | Inventory and Findings show each custom script's template ID and backing script ID, from the `objects` table's `template_id` and `backing_script_id` (no new columns). **The backing script is linked only when it is itself in the same scan**, with the link the scan stored for it (`common/urls.object_url`). The `objects` row stores the backing script's ID but not its type, and a Civis link needs the type, so otherwise both IDs are shown as text. No URL pattern is guessed. | Approved by Rob on November 6, 2026 |
| 17.6.29 | Both pages filter by template ID like the other filters. A value that is not a template ID (digits, at most 18) matches nothing; the checklist save keeps the filter. | Approved by Rob on November 6, 2026 |
| 17.6.30 | One fixed sentence where custom scripts with findings are shown: "Custom scripts run their template's code. Fixing the template's backing script fixes every custom script made from that template." | Approved by Rob on November 6, 2026 |
| 17.6.31 | The Overview adds "N templates, used by M custom scripts, have findings." for the current scan, from its objects and findings rows, with a link to Findings. **Implementation choice:** shown when the scan has custom scripts made from a template, including when N is 0. | Approved by Rob on November 6, 2026; the implementation choice is for review |
| 17.6.32 | The CSV report had no `template_id` column and gains no columns. | Approved by Rob on November 6, 2026 |

#### Review changes (November 6, 2026)

| # | Change | Status |
|---|---|---|
| 17.6.33 | **Preview rows: ask for 100, fall back at 100** (changes 17.6.21). `PREVIEW_ROWS` in `app/backends/civis_backend.py` is 100, not 1,000. The civis 2.10 API spec gives 1,000 as the maximum, but civis 2.7.1's own `query_civis` docstring says "No more than 100 rows can be returned at once", and the first live test never asked for more than 10. If the Queries API refused 1,000, every page would fail; if it silently kept only 100, a larger result would be cut with no fallback. Asking for 100 is safe either way. A result with 100 rows or more is read again with `read_civis_sql`; `scan_runs` (two rows per scan) does so after 50 scans. The request memo, `normalize_row`, and zero rows being normal are unchanged, and so is the reads-per-page table. | Approved by Rob on November 6, 2026 |
| 17.6.34 | **The app reads `LOOKBACK_DAYS`'s default too** (changes 17.6.13). Civis's API spec says a parameter's default is used when no argument is set ("If an argument for this parameter is not defined, it will use this default value"), and the scanner gets that value as its `LOOKBACK_DAYS` environment variable. So a job with only a default would have shown 400 next to Run scan while the scanner used the default. `app/job_settings.lookback_days` now reads, in order, the saved argument, the parameter's fixed value (`value`), the parameter's `default`, then 400 (`common/release.DEFAULT_LOOKBACK_DAYS`); None and blank text count as not set at each step. The range check (1 to 3650) applies to whichever value is used, so a default outside it also fails Setup line 4 and gives the Overview's "would stop before it starts" sentence. `parameter_value` for `RESULTS_DB` and `RESULTS_SCHEMA` is unchanged: Civis does not allow defaults on required parameters. **Implementation choice:** text of only spaces counts as not set, as it already did for the saved argument. | Approved by Rob on November 6, 2026 |

#### Not changed

- `REQUEST_BUDGET` stays 500 per 5 minutes.
- Scanner resources (CPU, memory, disk) stay as they are until the live test measures peak memory (TESTING item 1.4).
- The synthetic instance's times are fixed (2026). Tests pass a fixed scan time; a dry run on this machine uses today's date, so its window is measured from today.

### 17.7 Live test fixes, scan A on rc7 (November 10, 2026)

**Why.** Scan A of the first live test ran on `v0.1.0-rc7` in the test organization's Civis. The speed build worked: inventory took about 19 minutes and the whole run 26 minutes. But the run ended with status `tables_failed` (exit code 3), and no git-backed file was read through Civis. A read-only check script then showed the shape of the Civis git answers. Requested by Rob on November 10, 2026. Scans in the live test move to `v0.1.0-rc8`, with `LOOKBACK_DAYS` still 30.

#### What the live test showed

Counts, statuses, and error types only.

- Run log: `TABLE_WRITE_FAILED table=objects error=CivisJobFailure` near the end of the code and log scan, at the first checkpoint write (360 objects). Then `RUN status=tables_failed objects_total=360 objects_scanned=360 api_calls=1651 civis_git_reads=0 civis_git_failures=10`. The CSV run output was saved (no `OUTPUT_FAILED` line).
- Peak memory about 215 MB of 4096 MB; CPU about 40 of 1000 millicores. Resources are not changed.
- This was the first live scan to reach a checkpoint write. The `scan_runs` "running" row was written. A checkpoint writes findings, then coverage, then objects (`scanner/checkpoint.py`), so the run likely has findings and coverage rows, no objects rows, and no final `scan_runs` row.
- `CIVIS_GIT_FAILED` lines: 3 Python scripts with `GitFileEmpty`; 7 workflows: five `CivisAPIError status=404`, one `GitCommitNotFound`, one `GitFileEmpty`.
- The check script (civis 2.10.0, GET only) on those 10 objects:
  - Three items (two Python scripts, one workflow) on a branch: `get_git` passes, the commits call returns a list of commits, and the file call returns a JSON array with one object: keys `content`, `fileHash`, `size`, `type`; `type` "file"; `content` is plain text (not base64), not blank, and its length equals `size`. civis 2.10 turns a JSON array into a `civis.ListResponse` (a list of `Response` objects), so `field_of(response, "content")` found nothing and `_file_text` raised `GitFileEmpty`. The same item read with the branch name passed as the commit gives the same one-item array.
  - Five workflows have a commit SHA saved as `gitRef` (`gitRefType` "branch"). The commits call gives HTTP 400 (Civis's description mentions the branch), and the file call at the saved SHA gives 404. The scanner uses the saved SHA directly (17.1.2), gets 404, and falls back to the saved definition with a note. That is correct and kept.
  - One workflow on a branch: the commits call returns an empty list, so `GitCommitNotFound` and the saved definition. Correct and kept.
  - One Python script: `get_git` and the commits call both gave 404 in the check (possibly a mistyped ID in the check; not a tool problem).
- On November 10, 2026 the Overview said "No scan yet" when the scans so far were one failed and one canceled.
- The message after Run scan showed beside the button and pushed it sideways; after a reload the button was back in place.

#### Part A: whole numbers written as whole numbers (the `tables_failed` cause)

`CivisSink.append` built a pandas DataFrame from `table_rows` and called `civis.io.dataframe_to_civis`, which in civis 2.10 writes the frame with `df.to_csv(index=False)` and loads that CSV into the table. When an INTEGER or BIGINT column holds a mix of numbers and None, pandas makes it float64 and `to_csv` writes `12345.0`, which the database load rejects for a whole-number column. The objects table has several such columns (`owner_id`, `last_run_id`, `template_id`, `backing_script_id`), and the coverage table's final write (summary rows plus the users row, which has no counts) has them too. SQLite in the dry run accepts floats, and the fake `dataframe_to_civis` did not render CSV, so nothing caught it. Civis's own error text was not available (the log gives the type only), so this is the likely cause, and every way a typed column can be written wrongly is fixed.

| # | Change | Status |
|---|---|---|
| 17.7.1 | One function, `scanner/output.table_frame`, builds each table's frame from its column types, and `CivisSink.append` uses it. INTEGER and BIGINT columns use pandas' nullable `Int64` dtype, so `to_csv` writes digits, and an empty cell for None. BOOLEAN columns hold the text `true` or `false`, and None for an empty cell. TIMESTAMP and VARCHAR columns are built as before (`scan_runs` rows with timestamps loaded fine live). Checked with pandas 3.0.5 (the scanner image's, `requirements-scanner.txt`) on Python 3.14, and in the pinned scanner image. | Requested by Rob on November 10, 2026 |
| 17.7.2 | A value that does not fit raises `ColumnValueError` (table, column, and type, never the value) before anything is sent. `CivisSink.append` raises it as `TableWriteError`, so the scan ends `tables_failed` with `TABLE_WRITE_FAILED table=<table> error=ColumnValueError`, like a failed load. | Requested by Rob on November 10, 2026 |
| 17.7.3 | The fakes render the frame as civis 2.10 does (`df.to_csv(index=False)`) and check every cell against its column's type in one shared helper, `tests/civis_fakes.load_frame_like_civis`: INTEGER and BIGINT must be an optional minus sign and digits, or empty; BOOLEAN must be `true`, `false`, or empty. A bad cell, or column names that do not match the table, makes the load's future raise `civis.base.CivisJobFailure`, so a scan with a bad cell ends `tables_failed` in the tests the way it did live. `RecordingIO` keeps `loaded` (table and CSV text) and `failed_loads`; the fake in `tests/test_output_and_runs.py` uses the same helper. | Requested by Rob on November 10, 2026 |
| 17.7.4 | `tests/test_typed_columns.py`: for each of the five tables, rows that mix None and values in every INTEGER, BIGINT, and BOOLEAN column load with no error; the live case (an objects batch where only custom scripts have `template_id` and `backing_script_id`); the coverage final write with a users row; the old frame fails the check for every table, which proves the check; a full fake Civis scan of the synthetic instance succeeds and loads every table; the same scan with the old frame ends `tables_failed` with `TABLE_WRITE_FAILED ... error=CivisJobFailure`; and the dry run succeeds with every row it writes passing the same check. | Requested by Rob on November 10, 2026 |
| 17.7.5 | A scan that ended `tables_failed` before this fix left findings and coverage rows for its run ID, no objects rows, and only a "running" `scan_runs` row. `tests/test_left_behind_run.py` shows the app already handles it, with no app change: Scan history lists it as Failed (the status Civis gives), the Overview keeps the last completed scan as current (or says "No completed scan yet" when there is none), and every page loads. | Requested by Rob on November 10, 2026 |

**Implementation choices, for review:**

- `whole_number` accepts an int (including numpy integers), a float that is whole (12.0 becomes 12), and text of digits with an optional minus sign. It refuses a bool (Python's or numpy's, since a bool is an int in Python but never a valid ID or count), a float that is not whole, NaN, infinity, and any other value.
- `boolean_text` accepts only a bool (Python's or numpy's) or None. Anything else, including 0, 1, and the text "true", is `ColumnValueError`, so a wrong type is found in the tests, not written.
- The fake's BOOLEAN check accepts only `true`, `false`, and empty, because Redshift's COPY rules for other spellings were not read in this session. The old frame also wrote Python's `True` and `False` for BOOLEAN columns, which the strict check refuses. Whether the live load also refused those is not known; the objects table is the only table with BOOLEAN columns and the one whose load failed. Either way, the new frame writes `true` and `false`.
- `SqliteSink` is unchanged, since SQLite accepts floats; the dry-run test runs every batch through `table_frame` and the CSV check as well.
- A run left by the old failure has its CSV report on its Civis run, but Scan history offers no CSV link for it, because its only `scan_runs` row is "running" (a link needs `succeeded` or `tables_failed`). Unchanged. **Changed by 17.11, Part D:** the link shows once Civis has ended the run.

#### Part B: the git file read from the list Civis returns

| # | Change | Status |
|---|---|---|
| 17.7.6 | `scanner/retrieval/civis_git._file_text` accepts both shapes: one object (the API spec's shape) and a list (what Civis returns). A list or tuple (a civis `ListResponse` is a list) with no items is `GitFileEmpty`; one item is that item; with more than one item, the one item whose `type` is "file" and whose `content` is not blank is used, and if there is not exactly one, the new `GitFileAmbiguous` gives the reason "The {item}'s own file could not be read through Civis: Civis returned more than one file." Everything after that (the 2 MB limit, the base64 check, decoding, in memory only) is unchanged. A civis `ListResponse`, a plain list, a tuple, and a `Response` all work. | Requested by Rob on November 10, 2026 |
| 17.7.7 | The synthetic client's file call answers the live shape by default: a list with one object with `content` (plain text), `file_hash`, `size`, and `type` "file" (civis 2.10 turns `fileHash` into `file_hash`). An entry with `"file_shape": "object"` answers with the spec's one object, and one test keeps that shape. The synthetic instance needed no edit: with the new default, every file read in the dry run and the preview goes through the list shape, and the dry run's counts are the same as before (`civis_git_reads=2 civis_git_failures=4`). | Requested by Rob on November 10, 2026 |
| 17.7.8 | Tests in `tests/test_retrieval.py` for Python scripts and workflows: a list with one item, no items, two items (one file with content is read; two files with content are `GitFileAmbiguous`), an item with blank content (`GitFileEmpty`), the object shape, a civis `ListResponse`, a `Response`, a list, and a tuple, and the size limit and base64 decoding for a list item. The commits call and the SHA, tag, and branch rules (17.1.2) are unchanged. | Requested by Rob on November 10, 2026 |
| 17.7.9 | No allow list names `CIVIS_GIT_FAILED` error types: the test summary counts any class-name token as itself (17.2.17). A test checks that `GitFileAmbiguous` is counted by type and not as an "other" line. | Requested by Rob on November 10, 2026 |

**Expected in the test organization:** the three items on a branch are read (`civis_git_reads` about 3), and the six workflows whose commits cannot be found still fall back to their saved definitions (`civis_git_failures` about 6, from the 400 or 404 and the empty commit list). No change for those.

**Implementation choices, for review:** a one-item list is used as is, whatever its `type`, so a blank one-item list is still `GitFileEmpty` from the content check, as before. The `type` comparison for several items is exact ("file").

#### Part C: the Run scan message under the button

| # | Change | Status |
|---|---|---|
| 17.7.10 | The `.run-scan` box was a wrapping flex row, so the message after Run scan sat beside the button and widened the box, which pushed both buttons sideways. The Overview's page head (the only one with the live Run scan box) is now a grid, styled in `app/static/css/app.css` only: the title and both buttons share row 1, bottom-aligned as before, and the message has row 2, right-aligned. At phone width (the existing rule that makes `.actions` full width) it is one column with the message last, so Download CSV does not move either. With no Download CSV button, the grid has two columns, so Run scan stays at the right edge. The message keeps its status region (`role="status"`, `aria-live="polite"`). No inline style, no markup change, and no change to the Content Security Policy. | Requested by Rob on November 10, 2026 |
| 17.7.11 | **Checked in the local preview** (normal state, with a scan running and Download CSV; and `no-scan`, with no Download CSV) at 1280 px, 900 px, and phone width (headless Edge lays a page out at no less than about 500 px, which is still under the 640 px rule). A measuring script read each button's position with the message hidden, then shown: both buttons kept the same position at every width, and only the page head grew by the message's row (28 px at desktop width). `tests/test_scripts_js.py` checks the markup path the selectors rely on and the CSS rules. | Requested by Rob on November 10, 2026 |

**Implementation choices, for review:** the grid is scoped with `.page-head:has(> .actions > .run-scan)`, so no other page changes, and the wrappers use `display: contents` (on two `div` elements with no role). `:has()` needs Chrome or Edge 105, Firefox 121, or Safari 15.4 or newer; an older browser gets the old layout, with the message beside the button. A bottom-aligned page head means any extra height inside `.actions` would move the buttons up, so a grid on the page head is what keeps them still.

#### Part D: "No completed scan yet"

| # | Change | Status |
|---|---|---|
| 17.7.12 | When at least one scan exists but none completed, the Overview's title is "No completed scan yet". A failed newest scan keeps its text. A canceled newest scan says "The last scan was cancelled before it finished. Run the scan again." Any other ending that is not succeeded and not `tables_failed` (Civis lists the run in another final state, or the scan has a status row but no final one) says "No scan has finished with results to show yet. Check the scanner job's run log in Civis, then run the scan again." "No scan yet" is only for no scan at all, and the `tables_failed` text is unchanged (`app/pages._empty_state`). | Requested by Rob on November 10, 2026 |
| 17.7.13 | New local preview state `first-scan-cancelled`: the first scan's run is canceled and it wrote no final status row. `tests/test_empty_states.py` covers each case, and `tests/test_app.py` the new state on every page. | Requested by Rob on November 10, 2026 |

**Implementation choices, for review:** the body text for other endings. With a canceled newest scan and an older completed one, the Overview shows the older results with no banner, as before (the failed and `tables_failed` cases have banners).

#### Part E: docs

| # | Change | Status |
|---|---|---|
| 17.7.14 | **Frame rule enforced by default** (the item "approved for after the live test" in 17.2). The code already treats a blank or unset `CIVIS_FRAME_ANCESTORS_REPORT_ONLY` as false (`app/security.frame_ancestors_report_only`: blank or `false` is off, `true` is on, anything else is refused). The README's Service settings table marks it optional (default false), for troubleshooting only: set it to true if the app does not show inside Civis, then back to false. The step that said to change it to false after the first deployment is now a check of the enforced rule, with the troubleshooting path. SECURITY.md's "Setup aid" bullet (in "Web app protections", outside "By design") and `.env.example` say the same. | Requested by Rob on November 10, 2026 |
| 17.7.15 | After **Start Deployment**, Civis shows the app in a preview pane on the Service's page. The README's "View Report" label does not exist in Civis, so the README and TESTING.md describe the preview pane instead. | Requested by Rob on November 10, 2026 |
| 17.7.16 | TESTING.md: scans use `v0.1.0-rc8` (`LOOKBACK_DAYS` 30); item 2.1 checks the enforced rule with no Content Security Policy errors, and the report-only check is the optional item 2.2; in "Order" step 2, Setup line 7 is "review", not pass, after a tag change when Civis added the deploying user's GitHub token to the Service as `REPO_HTTP_TOKEN`. **Implementation choice:** the same note is added to README "Update to a new release" step 4 and TESTING item 5.6, and item 4.8's expectation says what `v0.1.0-rc8` reads. | Requested by Rob on November 10, 2026 |

#### Not changed

- Scanner resources (peak memory about 215 MB of 4096 MB, CPU about 40 of 1000 millicores).
- The commits call, and the SHA, tag, and branch rules. A saved commit SHA that Civis cannot find falls back to the saved definition with a note.
- Legal text and SECURITY.md "By design".

### 17.8 Live test fixes, scans A and B on rc8 (November 11, 2026)

Superseded by 17.20 (v0.1.2): only a blank or "latest" tag counts as the default image.

**Why.** Scans A and B of the first live test ran on `v0.1.0-rc8` in the test organization's Civis. Both succeeded in about 20 minutes and gave identical counts, so the table write fix and the git file fix (17.7) work. The scans found four problems and two small requests. Requested by Rob on November 11, 2026. Scans in the live test move to `v0.1.0-rc9`, with `LOOKBACK_DAYS` still 30.

#### What the live test showed

Counts, labels, host shapes, and error types only.

- Run 4 (scan A) and Run 5 (scan B): status `succeeded`, `objects_total` 360, `api_calls` 1651, `civis_git_reads` 4, `civis_git_failures` 6 (the expected workflow fallbacks). Scanned, partly scanned, and not scanned: Python scripts 57/3/0, container scripts 2/10/0, custom scripts 40/185/0, notebooks 0/0/58, Services 0/1/2, workflows 2/0/0. Findings: 1 affected object, 35 advisory objects, 36 in all. Peak memory about 215 MB, CPU about 44 of 1000 millicores.
- **Live progress.** On Scan history, the progress card changed only when the page was reloaded. The page asked `/api/scan-status` every 15 seconds as designed, but every request failed (shown red in Chrome's Network list), and the response body was Civis's own "Cookie expired." page, not the app's JSON. After a page load (of the app frame or of the whole Civis page), the card updated on its own for a while, then stopped again. So Civis's proxy in front of the Service uses a cookie that expires after some minutes: a page load renews it and a background request does not. `scan-status.js` and `run-scan.js` treated a failed or non-JSON answer as "try again later", so the page silently stayed as it was. The status code of the turned-away responses was not read, and the cookie's lifetime is not known.
- **Notebooks.** All 58 were not scanned, each with "The notebook file could not be downloaded. The link points to a host the scanner is not allowed to contact." The Civis notebook page loads the file from a host shaped `<bucket>.s3-fips.<region>.amazonaws.com` (an Amazon S3 FIPS endpoint). `_S3_HOST` in `scanner/retrieval/http.py` accepted only `s3` and `s3.<region>`.
- **Default image tag.** Every test Python, container, and custom script was created through the API with no image tag, and every one shows datascience-python tag `9.1` and Default image "No". The test notebook shows civis-jupyter-python3 tag `5.1`. So Civis saves the then-current default tag on an object made with none, and the scanner (`is_default_tag`: blank or "latest" only) counted those objects as pinned, so their findings were Advisory. Civis's notice says objects that run on the default images are affected, and does not say whether objects saved on 9.1 move in February.
- **Archived custom script in a workflow.** A workflow runs three archived test scripts (Python, container, custom). The archived Python and container scripts showed as archived with the workflow listed. The archived custom script showed as a Python script with 0 findings, although its template's code holds a known pattern. `_job_kind` checked the words in the `jobs.get` `type` before `from_template_id`, so a custom script whose job type contains "python" was built as a Python script, and its template's code was not read. The civis 2.10 API spec lists `fromTemplateId` on the `GET /jobs/{id}` response.
- **Page speed** (first loads after a restart): Overview 8 seconds, Inventory 5 seconds, Findings 8 seconds. Scan history took about a minute to load on the first test day, with no sign of progress.

#### Part A: notebook downloads from S3 FIPS hosts

| # | Change | Status |
|---|---|---|
| 17.8.1 | `is_s3_host` also accepts `s3-fips.<region>.amazonaws.com` and `<bucket>.s3-fips.<region>.amazonaws.com`, with the existing region and bucket patterns (including the `-gov-` regions). The region is required in the FIPS forms, because Amazon publishes FIPS endpoints per region. Nothing else changes: https only, the redirect checks, and the refusal of every other `amazonaws.com` host (EC2, API Gateway, dualstack, s3-accelerate, s3-website, and look-alike domains). | Requested by Rob on November 11, 2026 |
| 17.8.2 | Tests (`tests/test_retrieval.py`): allowed `s3-fips.us-east-1.amazonaws.com`, `s3-fips.us-gov-west-1.amazonaws.com`, `example-bucket.s3-fips.us-east-2.amazonaws.com`, and `example-bucket.s3-fips.us-gov-east-1.amazonaws.com`; refused `s3-fips.amazonaws.com`, `example-bucket.s3-fips.amazonaws.com`, `s3-fips.us-east-1.amazonaws.com.evil.example`, `s3-fips-us-east-1.amazonaws.com`, `example-bucket.s3-fips.dualstack.us-east-1.amazonaws.com`, `s3-fips.evil.amazonaws.com`, `bucket.s3.dualstack.us-east-1.amazonaws.com`, `bucket.s3-accelerate.amazonaws.com`, and `bucket.s3-website.us-east-1.amazonaws.com`; and an `http://` link on a FIPS host is refused with no request. Synthetic notebook 404's link is on `example-notebooks.s3-fips.us-east-1.amazonaws.com`, and the dry run downloads and scans it (`tests/test_output_and_runs.py`). | Requested by Rob on November 11, 2026 |

#### Part B: live progress when Civis's proxy turns a status request away

| # | Change | Status |
|---|---|---|
| 17.8.3 | New `app/static/js/proxy-refresh.js`, loaded (deferred) before `scan-status.js` on Scan history and before `run-scan.js` on the Overview, and on no other page. It sends both scripts' requests. A status request is **turned away** when the fetch rejects (a network or CORS failure, as Chrome showed it), the response is not ok, its Content-Type is not JSON, or its body does not parse as a JSON object. An ok JSON answer from the app is a success. | Requested by Rob on November 11, 2026 |
| 17.8.4 | When a poll is turned away, the page reloads itself (`window.location.reload()`) so the proxy issues a fresh cookie: at most one automatic reload per minute per page; after 3 automatic reloads with no successful poll in between, polling stops and one line shows in the page's status area; a successful poll resets the count. The count and the time of the last reload are kept in `sessionStorage` under `pmsc-refresh:<path>`, inside try/catch. If `sessionStorage` is missing or throws, the page never reloads itself and shows the line at the first turned-away poll. No reload while the page is hidden (`document.hidden`); it reloads when it becomes visible again if a turned-away poll is waiting. No reload while a POST from the page waits for its answer, and a POST is never sent again; a turned-away Run scan POST keeps "Civis did not start the scan. Reload the page and try again." The reloaded page shows the server's state and polling starts again from there. The existing reload when a scan finishes stays. **Replaced by 17.9, Part B (November 12, 2026):** a frame reload does not renew Civis's proxy cookie, so the frame landed on Civis's "Cookie expired." page; the page no longer reloads itself, and after 2 turned-away polls in a row it stops and says to reload the whole Civis page. | Requested by Rob on November 11, 2026 |
| 17.8.5 | **The stop line:** "Progress stopped updating because Civis asked for the page to be reloaded. Reload this page to see the latest progress." It is set with `textContent` in Scan history's note under the headline (`data-field="eta"`) and in the Overview's Run scan note (`data-run-scan-note`). Both have class `note` (`--muted` on `--bg` and `--surface`, in the contrast test). Without JavaScript, nothing changes. | Requested by Rob on November 11, 2026 |
| 17.8.6 | Tests (`tests/test_scripts_js.py`) run the scripts under Node with a stand-in page that now has `sessionStorage` (working, throwing, or missing), a clock, `document.hidden` and `visibilitychange`, intervals, answers held until a later step, and a reload counter. They cover: each kind of turned-away answer reloads once (both pages); no second reload within 60 seconds, also across page loads; the stop line after 3 reloads with no success (both pages); a success resets the count; `sessionStorage` that throws or is missing shows the line and never reloads; a hidden page does not reload until it is visible; no reload while the Run scan POST waits, and the POST is sent once; a turned-away POST keeps its message; a JSON answer never reloads; the reload when a scan ends; the stop line's wording and color; and the script order in both pages. | Requested by Rob on November 11, 2026 |

**Implementation choices, for review:**

- A JSON answer that parses but is not an object (for example `null` or a list) counts as turned away; the app's status API always answers an object.
- Within the minute after a reload, a turned-away poll does not reload; the next turned-away poll (15 seconds later) tries again. No separate timer is set.
- After writing the new count, the script reads it back and reloads only if it was kept, so storage that silently drops writes cannot cause a loop. A stored value the script cannot parse counts as no reloads yet.
- The last reload time is kept when a success resets the count, so the one-a-minute limit also holds across a success. A clock that moved backward does not block a reload.
- The shared object is `window.pmscProxyRefresh`. If the file did not load, both page scripts do nothing, as without JavaScript.

#### Part C: the current default tag and its major tag count as the default image

| # | Change | Status |
|---|---|---|
| 17.8.7 | `common/release.CURRENT_DEFAULT_TAGS` holds the current tags in one place, with a comment on where they come from (the tag Civis saved on new objects made with no tag in the live test, November 5, 2026) and that they are updated when Civis changes its default images: `civisanalytics/datascience-python` `9.1` and `civisanalytics/civis-jupyter-python3` `5.1`. No current tag is known for `civisanalytics/civis-services-streamlit`, so Services keep the blank or "latest" rule. `major_tag` derives the major part (the text before the first dot), and `default_tag_forms(image)` gives the current tag and its major part; neither is stored. | Decided by Rob on November 11, 2026 |
| 17.8.8 | The default-image rule (`scanner/inventory/base.is_default_tag(image, tag)`, through `classify_image`): a known Civis default image with a blank tag, "latest", exactly that image's current default tag, or that tag's major part, after stripping spaces and the existing name and tag normalization (an image name with the tag inside it, the Docker Hub prefix, case). Civis writes the minor tag itself on an object made with no tag, and a major tag follows Civis's newest image in that family, so both can move with Civis's default. A patch tag (`9.1.1`, `5.1.0`) and an older minor tag (`9.0`) name a fixed image, so they still count as pinned (Advisory). The tag is checked for its own image only (`5.1` or `5` on datascience-python is pinned). | Decided by Rob on November 11, 2026 |
| 17.8.9 | Every caller goes through `classify_image`: Python, container, and custom scripts (each backing type), dbt scripts, notebooks, workflow inline tasks, and Services. **dbt scripts and dbt-backed custom scripts saved on the current default tag are now inventoried instead of being counted as not Python.** In the synthetic instance this changes one object: dbt script 233 (on `9.1`), added in this build. No synthetic dbt-backed custom script is on the current tag (`tests/test_default_tags.py` covers one). | Decided by Rob on November 11, 2026 |
| 17.8.10 | `PY315-PINNED-PACKAGE-INSTALL`, the only rule with `default_image_only`, now also applies to objects saved on the current default tag. Its text ("Confirm each pinned version supports Python 3.15 ...") is still right for an object that moves with Civis's default, so no rule text changed. | Decided by Rob on November 11, 2026 |
| 17.8.11 | Synthetic objects saved on the current default tags, so the dry run and the preview show them: Python script 114 (`9.1`), container script 209 (`9`, with a pinned `pip install`), custom script 309 (template 36, backed by unlisted Python script 116 on `9.1`), dbt script 233 (`9.1`), notebook 405 (`5`), and notebook 404 (`5.1`, from Part A). `tests/test_default_tags.py` checks each object type with `9.1` and `9` (or `5.1` and `5`) Affected, the patch, older, and look-alike tags Advisory, the tags on the wrong image Advisory, spaces and an image name with the tag inside it, the rules, the synthetic objects, the preview, and that the README states the same tags. | Decided by Rob on November 11, 2026 |

The dry run of the same synthetic instance (with this build's new objects), before and after the rule change:

```
Before: RUN ... status=succeeded objects_total=36 objects_scanned=36 api_calls=96 ... civis_git_reads=2 civis_git_failures=4
        affected objects 14, advisory objects 7, findings 34
After:  RUN ... status=succeeded objects_total=37 objects_scanned=37 api_calls=96 ... civis_git_reads=2 civis_git_failures=4
        affected objects 19, advisory objects 4, findings 38
```

The `INVENTORY` lines are the same before and after (they count list rows; dbt 233 is kept from the list either way, and before the change it was dropped as not Python after its detail call). Objects whose impact changed: Python 1 (114), container 1 (209), custom 1 (309), notebook 2 (404, 405), and dbt 1 (233, newly inventoried, so `objects_total` rises by 1 and the dbt coverage `not_python` count falls from 2 to 1).

#### Part D: an archived custom script run by a workflow is read as a custom script

| # | Change | Status |
|---|---|---|
| 17.8.12 | `_job_kind` returns `CUSTOM_SCRIPT` when the `jobs.get` response has `from_template_id` set, before it looks at the words in the type. The type words still decide the other kinds (dbt, Python, container, then "custom"). | Requested by Rob on November 11, 2026 |
| 17.8.13 | The archived custom script is built with `custom_item`, so its template's backing script code is read the same way as for a listed custom script, and it keeps `archived=True`, its workflow references, and its counts (`archived_included`, `found`) under custom scripts. `custom_item` reads only `id`, `name`, `archived`, and `hidden` from the row it is given (all on the `jobs.get` response), then calls `scripts.get_custom` for the template ID and the rest, so the `jobs.get` shape works. The scan's one `TemplateCache` is passed in (17.6.4), so a template already read for a listed custom script is not read again. | Requested by Rob on November 11, 2026 |
| 17.8.14 | Synthetic custom script 311: archived, run by active workflow 601, `jobs.get` type `JobTypes::PythonDocker` (the live type string is not known; this one contains "python", so the old order mistyped it), `from_template_id` 36, whose backing script holds a known pattern. Tests (`tests/test_inventory.py`, `tests/test_output_and_runs.py`): it is a custom script with its finding, archived, with the workflow listed; template 36 and its backing script are read once in the scan; one on a container-backed template (type `JobTypes::ContainerDocker`) works the same way; archived Python, container, and dbt jobs are unchanged; `_job_kind` cases. With the old order, 9 tests fail. | Requested by Rob on November 11, 2026 |
| 17.8.15 | **Out of scope for this build:** Python inline in a container's docker command (`python -c "..."`) is scanned as shell only. Not changed. **Done in 17.12, Part A.** | Requested by Rob on November 11, 2026 |

#### Part E: Scan history's working message and "How to read this page"

| # | Change | Status |
|---|---|---|
| 17.8.16 | The Scan history link in the top menu has `data-busy`, like Setup, so `busy.js` shows "Working. This can take up to a minute." when it is clicked. No other nav link changes. | Requested by Rob on November 11, 2026 |
| 17.8.17 | Findings has a "How to read this page" section near the top, above the filters: a `details` element, closed by default, with no JavaScript. It covers impact (Affected in February, Advisory, Image unknown, the Part C rule with the tags read from `common/release.py` through `views.default_tag_help`, and the two rules that set their own impact), what to fix first, confidence, location, and status. Styles are in `app.css` (`.page-help`) with existing color tokens. It shows whenever the current scan has findings, including when the filters hide them all, and not in the empty states. It holds no value from Civis. | Requested by Rob on November 11, 2026 |

**Implementation choices, for review:**

- Image names in the help text are shown without `civisanalytics/`, and the patch example is the first image's current tag plus ".1" (`9.1.1`), so it follows `CURRENT_DEFAULT_TAGS`.
- The section also says that a Streamlit Service counts only with a blank or "latest" tag, that installing civis with no version limit is Affected on any image, and that a pinned install is Advisory and checked only on a default image (`CV3-UNPINNED-INSTALL` and `PY315-PINNED-PACKAGE-INSTALL` set their own impact).
- The confidence text is drawn from the rules: high for removed or changed features and civis-python log warnings, medium for matches that depend on context (common method names, a changed default, Python 3.15 log warnings), low for pinned installs, and one level lower for a file checked by text patterns because it does not parse (10.10).
- A completed scan with no findings shows no help section.

#### Part F: docs

| # | Change | Status |
|---|---|---|
| 17.8.18 | This section; decisions 1.4, 12.4, and 13.4 point here. CLAUDE.md (status, the default tags, the shared progress refresh, the Node tests), the README ("Affected and Advisory" and "If progress stops updating", which replaces the "Cookie expired" note), and TESTING.md (`v0.1.0-rc9`; items 3.3, 4.2, 4.6, and 5.6; one results line for the default-tag rule). SECURITY.md lists no S3 host forms outside "By design", so it is unchanged. | Requested by Rob on November 11, 2026 |

#### Not changed

- Scanner resources, the request budget, and the Content Security Policy. No new SQL statement kinds.
- Legal text and SECURITY.md "By design".

### 17.9 Live test fixes, session 4 on rc9 (November 12, 2026)

**Why.** Session 4 of the first live test ran on `v0.1.0-rc9` (`e3e1715`) in the test organization's Civis. Scan C succeeded in 22 minutes. The S3 FIPS host fix, the default-tag rule, the archived custom script fix, retention, and the Service waking from sleep all passed. Two items failed (TESTING 4.2, notebooks, and 3.3, live progress), and Rob asked for two small changes. Requested by Rob on November 12, 2026. Scans in the live test move to `v0.1.0-rc10`, with `LOOKBACK_DAYS` still 30.

#### What the live test showed

Counts, labels, host shapes, status codes, and error types only.

- Scan C (rc9): status `succeeded`, `objects_total` 361, `api_calls` 1653, `civis_git_reads` 4, `civis_git_failures` 6 (the expected workflow fallbacks). Scanned, partly scanned, and not scanned: Python scripts 56/3/0, container scripts 2/10/0, custom scripts 41/186/0, notebooks 0/0/58, Services 0/1/2, workflows 2/0/0. 5 affected objects, 32 advisory objects, 37 findings.
- **Notebooks.** All 58 were not scanned, each with "The notebook file could not be downloaded. The request was refused (HTTP 403)." The FIPS host is accepted now. A read-only check run in the test organization as the scanning user got the test notebook's link from `notebooks.get` and downloaded it with a plain GET, the way `SafeHttp` does (requests defaults, no extra headers). The link is https on an S3 FIPS host, SigV4, `X-Amz-Expires` 300, signed headers `host` only, with `X-Amz-Security-Token`, and 0 seconds old when `notebooks.get` returned it. Downloaded at once: 200, a valid `.ipynb`, no redirects. The same link 320 seconds later: 403, S3 error code `AccessDenied`, with a message that the request has expired. A second `notebooks.get` returned a different link, also 0 seconds old, and it downloaded with 200. So each `notebooks.get` issues a new link that expires 5 minutes later. The scanner read `notebook_url` during Inventory (`scanner/inventory/notebooks.py`) and downloaded it in the code and log scan (`scanner/process.py`), which starts after Inventory ends, many minutes later in a scan of this size, so every link had expired.
- **Live progress.** Scan history was open from the start of scan C. The progress card never updated on its own. About 5 minutes into the run, Civis's "Cookie expired." page replaced the app frame. After a reload of the whole Civis page (F5), the card showed current counts, and about 6 minutes later "Cookie expired." replaced the frame again. The stop line never showed. When a poll was turned away, `proxy-refresh.js` (17.8.4) called `window.location.reload()`, which reloads only the app frame. A frame reload does not renew Civis's proxy cookie, so the frame landed on Civis's "Cookie expired." page and the app's code never ran again. Only a reload of the whole Civis page renews the cookie, and the cookie lasts about 5 to 6 minutes. The app cannot renew it.
- **Run numbers.** Retention removed Runs 1 to 5, and the Overview then called scan C "Run 1", because `app/views.summarize_scan_runs` numbered runs by their position among the runs still stored.
- **Page speed.** Most pages take a few seconds to load, and the browser shows nothing until the next page arrives, so links seem not to respond (Rob).

#### Part A: a fresh notebook link right before each download

| # | Change | Status |
|---|---|---|
| 17.9.1 | In the code and log scan, each notebook's file is downloaded from a link asked for right before the download: `scanner/retrieval/notebooks.NotebookLinks` calls `notebooks.get` through the scan's `BudgetedClient` (so it is charged to the request budget and counted in `api_calls`) and downloads that response's `notebook_url` at once with `SafeHttp`, as before. The link stays in memory only; it is never logged, stored, or put in an exception. | Requested by Rob on November 12, 2026 |
| 17.9.2 | A download refused with HTTP 403 or 400 gets one more `notebooks.get` and one more download. If that fails too, the notebook gets the not-scanned reason of the last failure (for example "The notebook file could not be downloaded. The request was refused (HTTP 403)."). No other status is retried, and `SafeHttp` is unchanged. | Requested by Rob on November 12, 2026 |
| 17.9.3 | A failed `notebooks.get` before a download leaves the notebook not scanned with "The link to the notebook file could not be requested from Civis." and the same short reason inventory gives for a failed detail call (for example "The scanning user cannot read this object (HTTP 403)."). An answer with no link gives "Civis did not return a link to the notebook file." `read_log` is still called for the notebook as before; notebooks have no log to read (12.6), so it sends nothing. | Requested by Rob on November 12, 2026 |
| 17.9.4 | Inventory still calls `notebooks.get` for the language, image, owner, and git fields, but no longer keeps `notebook_url` in `item.code`. Nothing else in Inventory changes. | Requested by Rob on November 12, 2026 |
| 17.9.5 | The final `RUN` line adds `notebook_links` (`notebooks.get` calls made for downloads, retries included) and `notebook_link_retries` (second links after a refused download), in `scan_log.RUN_COUNTS`, the `scan_log` docstring, and the test summary's allow list (`app/summary.RUN_COUNTS`, now checked equal to the scanner's). Like the other counts, a resumed scan counts only its own calls. | Requested by Rob on November 12, 2026 |
| 17.9.6 | The synthetic client's `notebooks.get` signs a new link on every call, with its issue time on a `SyntheticClock` (`scanner/synthetic/links.py`): SigV4-shaped, `X-Amz-Expires=300`, signed headers `host`, a new security token each time, and a made-up signature. The synthetic file host checks the signature and refuses a link more than 300 seconds old with 403 and an `AccessDenied` XML body that says the request has expired. The clock moves only when a test advances it; `dry_run(..., file_clock=)` shares one clock between the client and the file host. The synthetic instance and the preview now store each notebook's file address with no query string. `notebook_download_statuses` (statuses a file's downloads answer first) and a notebook's `_get_errors` (statuses for its successive `notebooks.get` calls) force answers in tests. | Requested by Rob on November 12, 2026 |
| 17.9.7 | Tests (`tests/test_notebook_links.py`, `tests/test_security.py`): a dry run whose code and log scan starts 301 seconds after Inventory scans every Python notebook that has a file, and fails if any download uses a link issued during Inventory; a first 403 then 200 scans with one retry; two 403s leave it not scanned with "The request was refused (HTTP 403)."; a 400 is retried once the same way; 404, 500, and a host the scanner may not contact are not retried; a failed `notebooks.get` before the download (403, 404, 500) gives its reason and the log is still read; a failed second link call; no link in the answer; the counts match the calls and every call is charged to the budget; objects that are not notebooks make no extra calls; a resumed run's counts; and no link, host, bucket, query string, or signature appears in any log line, table row, CSV line, or exception text. | Requested by Rob on November 12, 2026 |

The dry run of the synthetic instance, before and after Part A:

```
Before: RUN ... status=succeeded objects_total=38 objects_scanned=38 api_calls=98 github_tarball_requests=8 github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4
After:  RUN ... status=succeeded objects_total=38 objects_scanned=38 api_calls=102 github_tarball_requests=8 github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4 notebook_links=4 notebook_link_retries=0
```

The `INVENTORY` lines are the same before and after (notebooks: `listed=5 kept=4 outside_window=0 template_copies=0 not_python=1`). `api_calls` rises by 4, one fresh link for each Python notebook. Notebooks scanned, partly scanned, and not scanned: 3/0/1 before and after; the one not scanned is synthetic notebook 403, which has no file on purpose ("The request was refused (HTTP 404)."). 17.8's table shows `api_calls=96` because it was measured before its Part D added synthetic custom script 311.

**Expected in the test organization:** about 58 more `api_calls` (one link per Python notebook), Python notebooks scanned, `notebook_links` about 58, and `notebook_link_retries` 0 or small.

**Implementation choices, for review:**

- `notebook_links` counts every `notebooks.get` call made for a download, including one that fails. `notebook_link_retries` counts each second link asked for, including one whose call then fails.
- A failed link call writes no `OBJECT_ERROR` line, like a failed inventory detail call: the reason is in the coverage note.
- A refused host, a redirect problem, the size limit, and network errors are not retried; only a 403 or 400 answer from the file host is.
- Inventory's `notebooks.get` is kept, so a notebook costs one call more than in rc9. Dropping the inventory call would need the language, image, owner, and git fields from the list row or the later call, which changes Inventory; not done.

#### Part B: live progress without reloading the app frame

| # | Change | Status |
|---|---|---|
| 17.9.8 | `app/static/js/proxy-refresh.js` is now `app/static/js/status-requests.js` (`window.pmscStatusRequests`), loaded the same way before `scan-status.js` and `run-scan.js`. The automatic reload and every use of `sessionStorage` are removed: the page never calls `window.location.reload()` because a request was turned away. Templates, tests, and CLAUDE.md use the new name. | Requested by Rob on November 12, 2026 |
| 17.9.9 | The turned-away test is unchanged (the fetch rejects, the response is not ok, its Content-Type is not JSON, or its body is not a JSON object). After 2 turned-away polls in a row, polling stops and one line shows in the page's existing status area. A successful poll resets the count. A hidden page behaves the same as a visible one (no `visibilitychange` handling). | Requested by Rob on November 12, 2026 |
| 17.9.10 | **The stop line:** "Progress stopped updating because the Civis session for this page expired. To see the latest progress, reload the whole Civis page with the browser's reload button (F5 on Windows). Reloading only this frame does not help." Set with `textContent` only, in Scan history's note under the headline and under the Overview's Run scan button (both class `note`, in the contrast test). | Requested by Rob on November 12, 2026 |
| 17.9.11 | Overview (`run-scan.js`): the same rule for its status polls. A turned-away Run scan POST shows "Civis did not start the scan. Reload the whole Civis page with the browser's reload button, then try again." The POST is sent once and never repeated. "The scan has ended. Reload this page to see its results." is now "The scan has ended. Reload the whole Civis page to see its results." | Requested by Rob on November 12, 2026 |
| 17.9.12 | Scan history's reload when a scan finishes (`scan-status.js`) stays. It follows a successful poll, so the proxy's cookie was valid a moment earlier, and the reload loads the page through the proxy with that cookie. **Agreed**, with one limit: if the cookie expires in the moment between that poll and the reload, the frame shows "Cookie expired.", which a reload of the whole Civis page fixes, as it would anyway. | Requested by Rob on November 12, 2026 |
| 17.9.13 | Tests (`tests/test_scripts_js.py`): the stand-in page counts every use of `sessionStorage` (working, throwing, or missing). Each kind of turned-away answer counts on both pages; one turned-away poll keeps polling, two in a row stop polling and show the stop line, and a success between them resets the count; no reload and no `sessionStorage` use on either page, hidden or visible, in every storage mode; a turned-away POST shows its message and is sent once; the reload when a scan finishes still happens after a successful poll, and only then; the messages' wording; and the stop line's color through the existing contrast test. | Requested by Rob on November 12, 2026 |

**Implementation choices, for review:** a turned-away Run scan POST does not count toward the 2 polls. Once polling stops, nothing restarts it until the page is loaded again, and the Overview's button stays as it was ("Scan running" while a run was active). A JSON answer that is not an object still counts as turned away, as in 17.8. A `pmsc-refresh:` value that rc9 left in a viewer's `sessionStorage` is ignored, and it goes away when the tab closes.

#### Part C: run labels that stay the same after retention

| # | Change | Status |
|---|---|---|
| 17.9.14 | A scan's label is "Civis run <ID>", where the ID is the Civis run ID of the scanner run that started it: the earliest `scan_runs` row for that run ID that has one (`ScanRun.first_civis_run_id`), so a resumed scan keeps the label of the run that started it. `ScanRun.civis_run_id` (the newest row's, used for Download CSV) is unchanged. | Requested by Rob on November 12, 2026 |
| 17.9.15 | A scan with no Civis run ID on any row is labeled with its run ID, for example "Scan run-20261013T120000Z-a1b2c3". | Requested by Rob on November 12, 2026 |
| 17.9.16 | `ScanRun.ordinal` and every use of it are removed. The label shows in the Overview subtitle, the Inventory subtitle, the banner text in `app/pages.py`, Scan history (the runs table from `app/views.history` and `scan.html`, including the CSV link's screen reader text), and the test summary's run choice. Scan history's existing "Civis run <ID>" text for a run with no results row now matches. | Requested by Rob on November 12, 2026 |
| 17.9.17 | Tests (`tests/test_run_labels.py`, with updates in `tests/test_app.py`, `tests/test_left_behind_run.py`, and `tests/test_empty_states.py`): labels are unchanged after the oldest runs are removed (in the views and through the app, after deleting the preview's two oldest scans from every table); a resumed scan uses its first Civis run ID; the earliest row with a Civis run ID names the scan; the fallback label; the preview's four scans are "Civis run 501" to "Civis run 504"; and no "Run 1"-style label remains in templates, pages, or tests. | Requested by Rob on November 12, 2026 |

**Implementation choices, for review:** rows are ordered by `recorded_at`, with a "running" row before a final row on a tie, before the first Civis run ID is taken. The test summary's run choice shows "Civis run <ID> (<run ID>)", and only the label for a fallback scan, so the run ID is not shown twice.

#### Part D: a short busy cue on every same-tab app link

| # | Change | Status |
|---|---|---|
| 17.9.18 | `app/static/js/busy.js` starts a cue on a plain click (left button, no modifier keys, default not prevented) on a same-origin link that loads another app page in the same tab, and when a form is sent: the Inventory and Findings filters (GET), the Findings "Save changes" form, the test summary's run choice, and "Set up results storage". The cue is the text " Loading" in a small span (`busy-cue`) set with `textContent`, after the link's text or next to the form's submit button (the `submitter`, else the form's submit button, else a `button[form=<id>]`, as for "Save changes"); `aria-busy="true"` on main; and the `is-loading` class on body. | Requested by Rob on November 12, 2026 |
| 17.9.19 | `app.css`: `body.is-loading` shows the progress cursor (on body, links, buttons, and selects) and dims main to opacity 0.9. Blended over `--bg`, every pair in the contrast test stays at 4.5 to 1 or more (the lowest is `--muted` on `--bg`, 4.54), so the dimmed state passes the contrast test (`test_busy_dimming_keeps_text_contrast`). The cue inherits its link's or container's color. No inline style, no change to the Content Security Policy. | Requested by Rob on November 12, 2026 |
| 17.9.20 | No cue on links with a target other than `_self`, links with a `download` attribute or `data-no-busy`, links to a place on the same page (the skip link), links to another origin, or the Run scan form (`run-scan.js` keeps its behavior). Every Download CSV link has `data-no-busy`: the Overview's and Findings' buttons, Scan history's CSV links, and the banner's "Download its CSV report" after a `tables_failed` scan. | Requested by Rob on November 12, 2026 |
| 17.9.21 | Links and forms with `data-busy` (Scan history and Setup in the nav, Build test summary, Back to Setup, the summary's run choice, and "Set up results storage") get the cue and still show "Working. This can take up to a minute." Coming back from the browser's history (`pageshow` with `persisted`) removes the cue, the class, `aria-busy` on main and on the clicked link or form, and the message. A second click while the cue shows adds nothing. | Requested by Rob on November 12, 2026 |
| 17.9.22 | Tests: the Node stand-in page has a small DOM (nesting, `createElement`, `insertBefore`, `removeChild`, `classList`, `closest`, tag and attribute selectors) and a page address. A nav link, a pagination link, Clear filters, a link with `target="_self"`, a filter form, and Save changes (with or without a `submitter`) get the cue; a new-tab link, modified and middle clicks, a prevented click, hash links, download links, a link to another site, and the Run scan form do not; `data-busy` links and the storage form get both the cue and the message; `pageshow` clears everything; a second click adds nothing. In `tests/test_app.py`, every download link has `data-no-busy`, and the dimmed state passes the contrast test. | Requested by Rob on November 12, 2026 |

**Implementation choices, for review:**

- Every form sent gets the cue except the Run scan form and a form with `data-no-busy`. Those are exactly the forms listed in the request, since the app has no others.
- While the Findings checklist has unsaved changes (`data-dirty="true"`, from `findings.js`), a link or the filters show no cue, because the browser asks before leaving and the viewer may stay. Saving the changes still shows it.
- The cue works on a page without the busy region; only the "Working" message needs the region.
- A second click on a different link does not move the cue; the browser follows the latest click either way. If the viewer stops the load (for example with Esc), the cue stays until the next page arrives or the viewer comes back from history.
- Checked under Node with the stand-in page only, not in a real browser.

#### Part E: docs

| # | Change | Status |
|---|---|---|
| 17.9.23 | This section, and a note in 17.8.4 that 17.9 replaces the frame reload. CLAUDE.md (status, `v0.1.0-rc10`, the fresh notebook link and the two `RUN` keys, `status-requests.js` and the stop line, run labels, the busy cue, and the testing notes). README ("If progress stops updating" rewritten; Scan history labels scans by Civis run ID). TESTING.md (`v0.1.0-rc10`; items 3.3, 3.5, 3.7, 4.2, 4.4, and 5.6; a results line for the busy cue). SECURITY.md had no text outside "By design" about the progress pages' reload or `sessionStorage`, so it is unchanged. | Requested by Rob on November 12, 2026 |

#### Not changed

- The request budget and the docker command gap (17.8.15; done in 17.12, Part A).
- The Content Security Policy, and no inline scripts or styles. No new SQL statement kinds.
- Legal text and SECURITY.md "By design".

### 17.10 Docs after the live test (November 2026, no tag)

**Why.** The first live test of `v0.1.0-rc10` (`bba8d3a`) is done except a scan with a GitHub token. These changes bring README.md, TESTING.md, CLAUDE.md, and this file in line with what it found. Docs only, on `main` with no tag. The live test's Civis objects stay pinned to the `v0.1.0-rc10` tag, so these changes do not affect it. Requested by Rob on November 13, 2026.

#### What the live test showed

Setup on `v0.1.0-rc4` and `v0.1.0-rc5`, scans through `v0.1.0-rc10`. Interface labels and behavior only.

- **Scanner job page (Container script).** No git credential field. Docker section "Image" and "Tag"; a "GIT CONNECTION" section with "Repository" and "Branch"; "CPU (m)", "Memory (MB)", and "Disk Space (GB)". Parameters have "Parameter Name*", "Type*", and a "Make Required" checkbox. The Database type shows two dropdowns (database and credential), and String a text field. Integer and Custom Credential were not checked in the form: the live test set those parameters through the Civis API. After setup the page shows the values as `RESULTS_DB`, `RESULTS_DB_credential`, and `RESULTS_SCHEMA`.
- **The job's repository.** The Repository field is a dropdown that lists only repositories from a GitHub account connected to the user's Civis profile, and a typed URL does not stay. The Civis API accepts this repository's public URL with no GitHub connection (`scripts.patch_containers` with `repo_http_uri` and `repo_ref`). The page then shows Repository blank and Branch the tag. Saving the job page after that was not tested.
- **Command and required parameters.** The command was entered with a trailing period by mistake, and the period had to be removed. Required parameters need "Make Required" ticked.
- **Sharing.** Civis shares a new job and a new Service with the creating user's default group.
- **Service form.** "Repository *" (its hint says the list of repositories is in the user profile, "Manage repositories"), "Initial Branch or Tag", and "Path/Directory"; Docker "Image Name" and "Tag"; Resources "Partition Label", "EC2 Instance Type", "Replicas" (default 1), "CPU (m)" (default 800), and "Memory (MB)" (default 3000); "ENVIRONMENT VARIABLES" with Name and Value; "CREDENTIALS" (Add Credential) as its own section; "SECURITY AND ACCESS" (service tokens, not used); and "Advanced", which holds only "PERMISSION SET". The Service's Repository field shows a URL set through the API. The form has no On Demand or schedule setting; the live test set it with `services.patch` (`schedule` with runtime plan `on_demand`). Archive is the last item of the three-dot menu at the top right.
- **Opening the app.** There is no "View Report" or Service report step. After Start Deployment, the app opens in Civis's preview pane on the Service's page.
- **Schema list.** Civis's schema selector did not list the new results schema. Searching for its name found it.
- **Who the job runs as (16.22).** Civis does not show who started a job run; the app's Scan history line "Started ... as <user>" does. Every scan was started with Run scan, the job was last updated as the Robot user, and the line named the Robot user. Item 5.4 (resume) was cut, so the two rules were not separated.
- **Sleep.** The Service sleeps when unused and takes about a minute to wake (item 5.5).
- **Cookie.** After F5 the app opens on the Overview. Any app click after the proxy cookie expires shows Civis's "Cookie expired." in the frame until F5.
- **CSV output.** Where Civis's own pages list a scanner run's CSV output was not confirmed.
- **Storage setup.** Set up results storage took a while with no sign of progress. This was on `v0.1.0-rc4` and `v0.1.0-rc5`; since `v0.1.0-rc7` the button shows "Working. This can take up to a minute." (17.6.25).

#### README changes

| # | Change | Status |
|---|---|---|
| 17.10.1 | "Create the scanner job": the job page's labels; no git credential row (the page has none, and none is needed); the command typed with no period at the end; Make Required for `RESULTS_DB` and `RESULTS_SCHEMA`; the values the page shows after setup. Integer and Custom Credential keep "(label to confirm)". Step 6 sets the repository and tag through the API, after step 5's save. | Requested by Rob on November 13, 2026 |
| 17.10.2 | New "Settings the Civis forms cannot set", before "Create the scanner job": the job's repository and the Service's On Demand schedule, with API method and field names; what the job page shows after that; if a later save clears the repository, Setup line 1 or 2 fails and Run scan does not start the job. Linked from job steps 3 and 6, Service steps 4 and 7, the `LOOKBACK_DAYS` and `RETENTION_DAYS` changes, both resume saves, and "Update to a new release" step 2. It also names `services.patch` with `git_repo_url` and `git_repo_ref` (from the civis-python 2.10 API spec) for a Service form that does not keep a typed URL. | Requested by Rob on November 13, 2026 |
| 17.10.3 | Job step 7 and Service step 9: remove the creating user's default group and everyone else who is not a Civis admin; adding admins is optional. Service step 9 starts from the Service's page, marks its sharing control "(label to confirm)", and points to the Setup page's sharing line. | Requested by Rob on November 13, 2026 |
| 17.10.4 | "Create the Service": the form's labels, Name and Value, the CREDENTIALS section, the resource defaults, no On Demand option on the form, and about a minute to wake. "Remove the tool": a Service's Archive is the last item of its three-dot menu. | Requested by Rob on November 13, 2026 |
| 17.10.5 | "Who the job runs as": the live test's result, with the same advice (create and edit the job as the Robot user, start scans with Run scan). | Requested by Rob on November 13, 2026 |
| 17.10.6 | "Set up results storage" step 2: wait for the app's message, and search for the schema's name in Civis's lists. New "Read access to the result tables": the three statements the schema's owner or a database admin can run, and who should get that access. The "Use a dedicated results schema" bullet links to it. SECURITY.md still agrees (a database admin can grant read access, and the tool runs no `GRANT`), so it is unchanged. | Requested by Rob on November 13, 2026 |
| 17.10.7 | "If progress stops updating": the Overview after F5, and "Cookie expired." on any click until F5. "Run the first scan" step 5 and "The CSV report": Download CSV is the way to get the report; where Civis's pages list a run's outputs is not stated. | Requested by Rob on November 13, 2026 |
| 17.10.8 | The intro says field names come from a live test or from Civis help. "canceled" in prose in every doc; literals keep `cancelled`. Step numbers are unchanged, because the Setup page's fixes cite them (scanner job steps 3, 4, 5, and 7; Service steps 3, 5, 6, 9, and 10). | Requested by Rob on November 13, 2026 |

TESTING.md changes "canceled" in prose only. Its Order step 2 and item 1.10 already said that line 7 is "review" when Civis added `REPO_HTTP_TOKEN`. CLAUDE.md changes "canceled" in prose and adds a status sentence.

#### Not changed

- UI text (for example the Scan history status label "Cancelled") waited for the next tagged build: 17.11, Part B changed it to "Canceled". No code, tests, or SECURITY.md.

### 17.11 Post-test build, part 1: app look and small fixes (November 17, 2026)

**Why.** The first live test of `v0.1.0-rc10` is finished. This is the first of four post-test parts that make up one build, which gets one new tag later and a retest with a fresh install. This part changes the web app only: the busy cue's look, "Canceled" in UI text, a sideways scroll on Findings at phone width, and a CSV link for a run left with only a "running" row. Requested by Rob on November 17, 2026. No tag.

#### What the live test showed

- **Busy cue.** The cue worked, but the " Loading" text beside the link label looked odd, and the progress cursor and main at 0.9 opacity went unnoticed (Rob).
- **Spelling.** Scan history's status label read "Cancelled" (17.10, "Not changed").
- **Phone width.** At 390 px wide, Findings scrolled sideways as a whole page in the local preview on `v0.1.0-rc9` and `v0.1.0-rc10`; the Overview did not.
- **Left-behind run.** A scan whose only `scan_runs` row is "running" while its Civis run has ended had no CSV link (17.7.5), although the scanner may have attached its CSV before it stopped.

#### Part A: busy cue look

| # | Change | Status |
|---|---|---|
| 17.11.1 | `app/static/js/busy.js` adds no text: the " Loading" span is gone. It puts the class `is-busy-trigger` on the clicked link, or on the sent form's submit button (the `submitter`, else the form's submit button, else a `button[form=<id>]`, as before). The button is not given `disabled`, so the form still sends its name and value. A second click adds nothing, and `pageshow` (coming back from history) removes the class with the rest of the cue. | Decided by Rob on November 12, 2026 |
| 17.11.2 | `app.css`: a new custom property, `--busy-trigger` (`#595959`). The trigger link is that gray with no underline, no hover change (a nav link that is not the active one keeps no hover background), and the progress cursor. A secondary button gets gray text and border on `--surface`; a primary button gets a gray background with white text. | Decided by Rob on November 12, 2026 |
| 17.11.3 | Main dims to opacity **0.7**, not the 0.6 asked for: at 0.6, `--muted` on `--bg` is 2.51 to 1, below the 3 to 1 floor. 0.7 is the lowest opacity, in steps of 0.01, that keeps every text pair in main at 3 to 1; at 0.69, `--muted` on `--bg` is 2.95. Kept: `aria-busy="true"` on main, the `is-loading` body class and the progress cursor, the "Working. This can take up to a minute." line for `data-busy` links and forms, and no cue for Run scan, new-tab, modified, hash, download, and `data-no-busy` links, or while the checklist has unsaved changes. | Decided by Rob on November 12, 2026 |
| 17.11.4 | Contrast (`tests/test_app.py`). WCAG 1.4.3 exempts text in an inactive part of the interface, and main is inactive while the next page loads, so `test_busy_dimming_keeps_text_contrast` now has a floor of 3 to 1 for every pair in the contrast list and for the gray in main, blended over `--bg` at the dimmed opacity, and checks that one step lower fails. The lowest dimmed pairs at 0.7: `--muted` on `--bg` 3.02, on `--stripe` 3.05, on `--surface` 3.17; `--fixed` on `--success-bg` 3.13; the gray on `--error-bg` 3.15 and on `--info-bg` 3.17. New `test_busy_trigger_gray_meets_4_5_to_1_outside_main`: the gray undimmed on `--surface` (the header) 7.00, `--stripe` 6.68, and `--nav-active-bg` (the active nav link) 6.19, and white on the gray 7.00. New `test_busy_trigger_rules_gray_the_link_or_button_without_disabling_it` checks the CSS rules and that `busy.js` never disables a button. | Decided by Rob on November 12, 2026 |
| 17.11.5 | `tests/test_scripts_js.py`: the stand-in page reports each element's classes and how many elements the script added. Every check of the " Loading" span is now a check of the trigger's class (the link, the Apply filters button, Save changes, and the storage form's button), plus a check that nothing was added; the submit buttons stay enabled. Every other busy cue test is kept. TESTING.md's busy cue item and results line say the link or button turns gray. | Decided by Rob on November 12, 2026 |

**Implementation choices, for review:**

- The gray is `#595959`, darker than the first choice (`#5f5f5f`), so it also keeps 3 to 1 dimmed on the banner backgrounds, where a banner's app link can sit (`#5f5f5f` gave 2.96 on `--error-bg`).
- The trigger rules are scoped with `body.is-loading`, which busy.js sets at the same moment, so they win over the nav, banner, and button rules without `!important`.
- A form with no submit button found gets the rest of the cue with no gray element. The app has no such form.

#### Part B: "Canceled" in UI text

| # | Change | Status |
|---|---|---|
| 17.11.6 | Shown text now says "canceled": Scan history's status label "Canceled" (`app/views._status_label`), the Overview's empty state "The last scan was canceled before it finished. Run the scan again." (`app/pages._empty_state`), and Setup line 10 "The newest scan was canceled." (`app/setup.py`). The test summary's sentences and the CSV report's notes had no such word. | Requested by Rob on November 17, 2026 |
| 17.11.7 | "cancelled" is kept wherever it is a value: Civis's run state and every comparison with it (`app/views.py`, `app/pages.py`), the `latest_state` values (`app/setup.LATEST_STATES` and the Setup line 10 table key), the local preview state `first-scan-cancelled` and the synthetic runs' state, comments that name the state, and identifiers (for example `CANCELLED` in `tests/test_empty_states.py`). No table column, stored value, or log key has the word. | Requested by Rob on November 17, 2026 |
| 17.11.8 | Tests: no page in any local preview state shows "cancelled" as text (the test summary's text box, which holds allow-list values, is left out); the canceled scan's label and Setup line; the values are unchanged; and the two tests that checked the empty state's sentence. 17.10's "Not changed" line says this part changed it. | Requested by Rob on November 17, 2026 |

#### Part C: Findings scrolls sideways at 390 px

| # | Change | Status |
|---|---|---|
| 17.11.9 | **Cause.** `.sr-only` is absolutely positioned. The status labels in Findings' Status column (and the screen reader text of Scan history's CSV links) had no positioned ancestor, so their containing block was the page, and the `.table-wrap` scroll box did not clip them. Placed at the table's right edge (Findings' table is at least 1000 px wide), they widened the page: Findings was 957 px wide at 390 px, and Scan history 874 px. The Overview, Inventory, and Setup have no `.sr-only` text inside a table, so they did not scroll. | Requested by Rob on November 17, 2026 |
| 17.11.10 | **Fix.** `.table-wrap { overflow-x: auto; position: relative; }`, so the box is that text's containing block and clips it. Measured in headless Edge at 390 px (device metrics set through its DevTools protocol) on the local preview: the Overview, Findings (open and all), Inventory, Scan history, Setup, and the test summary are 390 px wide in the normal state, and the five pages in nine other states (`no-scan`, `first-scan-running`, `first-scan-cancelled`, `failed`, `tables-failed`, `schema-refused`, `setup-failures`, `not-scanner-job`, `schema-shared`). | Requested by Rob on November 17, 2026 |
| 17.11.11 | Tests (`tests/test_app.py`): the `.table-wrap` rule and the `.sr-only` rule's `position: absolute`; every table, and every `.sr-only` element inside a table, sits in a `.table-wrap` on every page in five preview states. | Requested by Rob on November 17, 2026 |

#### Part D: CSV link for a run left with only a "running" row

| # | Change | Status |
|---|---|---|
| 17.11.12 | `app/views.history` shows the CSV link (with `data-no-busy` and the same screen reader text) also for a scan whose newest `scan_runs` row is "running" and whose Civis run is listed and not active (failed or canceled). Scan history makes no new API call. | Requested by Rob on November 17, 2026 |
| 17.11.13 | The download route (`app/pages.download`) answers a run with no CSV output with the app's normal error page, status 404, titled "No CSV report", with "This scan has no CSV report. It stopped before saving one." The route still refuses another job's run outputs: a `SCANNER_JOB_ID` that is not this tool's job reads no outputs, and a run whose outputs cannot be read (for example a run of another job) gets the plain 404 page, as before. `error_page` renders both. No new civis call. | Requested by Rob on November 17, 2026 |
| 17.11.14 | Tests (`tests/test_left_behind_run.py`, `tests/test_app.py`): the link shows for a failed or canceled run left running, with no outputs call, and not for a queued or running one; the download redirects when the run attached a CSV; the no-report page, its title, text, and status, with no outputs or with outputs that are not a CSV; another job's run is still refused. The local preview's existing `first-scan-cancelled` state shows the case: Scan history links Civis run 504's CSV, and the link opens the no-report page. No new preview state. README "The CSV report" says when the link shows. | Requested by Rob on November 17, 2026 |

**Implementation choices, for review:**

- A scan whose Civis run is not in the listed runs gets no link, because the app cannot tell whether that run is still active (for example when the runs list could not be read).
- `/download/latest` uses the same route, so a newest completed scan with no CSV output also gets the no-report page instead of the plain 404.

#### Part E: docs

| # | Change | Status |
|---|---|---|
| 17.11.15 | This section, and notes in 17.7 (Part A's choices) and 17.10 ("Not changed"). CLAUDE.md (the busy cue in "App flow", the test entries for `test_scripts_js.py` and `test_app.py`, and the status). README "The CSV report" (Part D). SECURITY.md describes none of these four parts, so it is unchanged. | Requested by Rob on November 17, 2026 |

#### Not changed

- The scanner, the request budget, civis calls, SQL statements, and the Content Security Policy. No inline scripts or styles.
- Legal text and SECURITY.md "By design".

### 17.12 Post-test build, part 2: scanner fixes (November 17, 2026)

**Why.** The first live test of `v0.1.0-rc10` is finished. This is the second of four post-test parts that make up one build, which gets one new tag later and a retest with a fresh install. This part changes the scanner, plus the app text that shows its results: Python inside shell commands, a failed list call for one object type, a timeout on Civis requests, and the Inventory progress wording. Requested by Rob on November 17, 2026. No tag.

#### What the live test showed

Counts and command shapes only.

- **Docker commands.** Both test container scripts had 0 findings. Their docker command was `python -c "import civis; civis.APIClient().users.list_me()"`, and the scanner read a docker command as shell only (shell rules and pip installs), so the Python rules never saw that code (TESTING item 4.6, container, recorded as "partial"; 17.8.15 left it out of scope).
- **List calls.** A list call that failed after civis's retries stopped the whole scan with `FATAL ... step=inventory_list_<type>` (17.5.9), throwing away every other type. In 17.5, one custom script list request took more than a minute before an HTTP 503.
- **No request timeout.** civis 2.10 sets no request timeout, and `Endpoint._make_request` holds one class-level lock for each whole request, retries included (17.5.8). A request that never got a response would have held every other Civis call in the scan forever.
- **Progress wording.** The progress card read "Inventory: N of 542 objects read" and then "361 Python objects listed", while the `RUN` line said `objects_total=361`. Both counts are right but measure different things: 542 is the detail calls (kept script rows, notebooks, Services, and every active workflow), and 361 is the objects kept after those calls (Services and workflows with no Python, and custom scripts on non-Python templates, drop out; archived jobs that workflows run are added after). The second number is not known until the detail calls end.

#### Part A: Python inside shell commands

| # | Change | Status |
|---|---|---|
| 17.12.1 | `scanner/engine.python_in_shell` finds Python passed inline to a Python interpreter in shell text, and the engine scans it with `scan_python` as well as the shell rules. **`-c <code>`:** an interpreter word is `python`, `python3`, or `python3.N`, with or without a path (`/usr/bin/python3`) or `env` in front (`/usr/bin/env python3`, with optional `NAME=value` and options), followed by any interpreter options before `-c` (`-u`, `-B`, `-W <value>`, `-X <value>`, `--check-hash-based-pycs <value>`, and a cluster such as `-uc <code>` or `-c<code>`). `-m` and a script file end the search. The logical line is split with `shlex` (posix, `punctuation_chars` on, `whitespace_split`), so `&&`, `;`, `||`, `|`, `&`, and parentheses end a command, and the interpreter must start a command. **Heredocs:** `python - <<EOF`, `python3 <<'PY'`, `python3 -u - <<-END` (and `<<"PY"`, `<< PY`, `<<- END`, redirects such as `> out.log 2>&1`), on the interpreter's stdin, through the line that ends it. The body is Python, and its lines (and the line that ends it) are not also checked as shell lines. A heredoc on another command (`cat <<EOF`, `bash <<EOF`, `python3 run.py <<EOF`) is skipped when finding commands and stays shell text, as before. | Requested by Rob on November 17, 2026 |
| 17.12.2 | **Not covered,** and said so in the docstring: code piped in from another command (`cat job.py \| python -`), `bash -c` holding a `python -c`, `python script.py` (a file, already covered through the repository when one is attached), a here-string (`python3 <<< "..."`), and the `%%script python3` cell magic. A line `shlex` cannot split (for example a quote that never closes within 200 lines) is checked with the shell rules only, as before. | Requested by Rob on November 17, 2026 |
| 17.12.3 | Applied wherever shell text is scanned: `Engine.scan_shell` (container docker commands, template docker commands, workflow task docker commands, notebook shell cell magics), notebook `!` and `%` lines (`-c` only, one line), and `scan_dockerfile` RUN lines (`-c` on the joined RUN line, and a BuildKit heredoc after it: `RUN python3 <<EOF`). | Requested by Rob on November 17, 2026 |
| 17.12.4 | **Line numbers:** a finding's line is the shell text's line where that Python line sits. For `-c` code that spans lines inside quotes, lines count from the line where the quote opens; a quote that opens after a backslash continuation is found the same way. A Dockerfile RUN line is joined, so its `-c` findings are on the RUN line. Findings keep the unit's label ("docker command", "template docker command", "workflow task <name> docker command", "notebook file [cell N]", the Dockerfile path). | Requested by Rob on November 17, 2026 |
| 17.12.5 | Code that does not parse as Python 3 (for example a shell variable inside the quotes) goes through the regex fallback as other Python does: a `PARSE_ERROR` line with the error type only, and the object is partly scanned with the existing `PARSE_NOTE`. A rule that matches the same line both as Python and as shell (same rule ID, label, and line) is reported once. | Requested by Rob on November 17, 2026 |
| 17.12.6 | Synthetic container script 212 (`python3 -c "..." && python3 - <<'PY'`, findings `CV3-RENAME-USERS-LIST-ME` on line 1 and `CV3-PARALLEL` on line 2) and an inline container task in workflow 601 (`inline_container_step`: a `python -u -c` whose quote spans two lines and a `python3 <<EOF` heredoc, findings on lines 2 and 5), so the dry run and the local preview show the findings. Tests that count synthetic objects move by one (`DRY_RUN_OBJECTS` 39, the preview's 103 objects, the container `INVENTORY` line, inventory progress 42). | Requested by Rob on November 17, 2026 |
| 17.12.7 | Tests (`tests/test_shell_python.py`): each `-c` form, each heredoc form, quoted multi-line `-c` (and after a backslash, and with a `first_line`), `&&` and the other separators with Python in the second command, a line `shlex` cannot split (and the lines after it), unparseable code (regex fallback, `SyntaxError`, and a dry run where the object is partial with `PARSE_NOTE` and a `PARSE_ERROR` line), the dedupe, heredoc bodies not checked as shell, other heredocs still shell, negatives (`python run.py`, `python -m`, `echo "python -c"`, `echo python -c ...`, `pip install`, a `-c` not after an interpreter, `python2`, `bash -c`, a pipe, a comment), Dockerfile RUN lines, notebook `!` lines and `%%bash` cells, labels, and the synthetic objects. `tests/test_security.py`: a marker inside `python -c` code, inside a heredoc, and inside code that does not parse reaches no log line, table row, or CSV line. | Requested by Rob on November 17, 2026 |

**Self-scan.** `tests/test_self_scan.py` passes unchanged. This repo's own shell text gains no findings: `docker/scanner.Dockerfile` and `docker/service.Dockerfile` keep their one existing `PY315-PINNED-PACKAGE-INSTALL` match (the pinned pytest install, line 11), and `start_service.sh` and `.githooks/pre-commit` have none. None of them runs `python -c` or a Python heredoc.

**Implementation choices, for review:**

- Shell rules still run on each physical (backslash-joined) line, as before; only the search for Python joins lines inside open quotes, so no shell finding changes its line.
- A backslash at the end of a line outside quotes is dropped and the line break kept, so line numbers stay right. Inside double quotes it is kept, which Python reads as a line continuation.
- Words allowed before the interpreter: `NAME=value` assignments and `!`, `{`, `if`, `then`, `elif`, `else`, `while`, `until`, `do`, `exec`, `time`, `nohup`.
- When a rule matches as both Python and shell on one line, the shell match is kept (it comes first). Its confidence is the rule's own, never the lowered fallback confidence.
- A quoted `;` or `&&` is read as a separator, because `shlex` does not tell quoted and unquoted punctuation apart. Only the last heredoc of a Python command is its stdin.

#### Part B: one type's list call fails

| # | Change | Status |
|---|---|---|
| 17.12.8 | `InventoryContext.list_all` (used by the six lists in `_LISTS` and the workflow list) keeps rows as the iterator gives them. If the list fails, it raises `ListFailed`, which carries the rows read and the original error; its own text is only the error's type name, and it is raised `from None`. | Requested by Rob on November 17, 2026 |
| 17.12.9 | On a failure, `build_inventory` keeps the rows read, logs one `LIST_FAILED type=<object type> rows_read=<n> error=<type name> [status=<n>]` line (`scan_log.list_failed`, counts and type names only, validated like the others), records an `Inventory.list_failures` entry, and goes on with the next type. The runner adds a coverage row with the new `row_kind` `list_failed` (11 characters; the column is `VARCHAR(16)`): `object_type`, `found_count` = rows read, and `reason` a fixed note from `common/models.list_failed_note`: "Civis stopped returning the list of <type plural> after <n> rows (<HTTP status or error type>). Any <type plural> after that point were not found or scanned. Run a new scan to check them." For example "(HTTP 503)" or "(ReadTimeout)". Text from Civis or the exception's message never goes in the note. | Requested by Rob on November 17, 2026 |
| 17.12.10 | Choosing rows works as before on the rows read. If the custom script list failed, Python, container, and dbt rows that are template copies of custom scripts the list did not return are read under their own type (the existing path for a copy the custom list did not return). If the workflow list failed, workflows it did not return add no references and no archived jobs; the note covers it. | Requested by Rob on November 17, 2026 |
| 17.12.11 | If all seven list calls fail, the scan stops as before: `build_inventory` sets the step back to the first failure's (`inventory_list_<type>` or `inventory_workflows`) and raises its error, so the line is `FATAL error=<type> [status=<n>] step=<that step>`, with the final "failed" `scan_runs` row and exit code 1. Otherwise the scan's final status stays "succeeded" when the rest finishes. | Requested by Rob on November 17, 2026 |
| 17.12.12 | **App.** The Overview shows one warning line per `list_failed` row, under the users note: "<Type plural>: <fixed note>", for example "Custom scripts: Civis stopped returning ...", in type order, escaped like every value (new class `.note-warning`: `--warn-text` on `--warn-bg`, a pair already in the contrast test). The test summary counts `LIST_FAILED` lines by error token like the other error lines, and adds `list_failed: <type>=<rows_read>` per failed type (a type not in the allow list is `list_failed: other`), or `list_failed: none`. `common/schema.py`'s `row_kind`, `found_count`, and `reason` descriptions name the new kind (no DDL change). The CSV report lists objects and findings only, not coverage notes, so it is unchanged. | Requested by Rob on November 17, 2026 |
| 17.12.13 | **Synthetic client:** `list_errors` (like `users_list_errors`), keyed by object type, for example `{"custom_script": {"status": 503, "after": 3}}`: the list returns the first `after` rows (0 by default), then raises `FakeAPIError` with that status, as civis-python's paginated iterator raises when a later page fails. **Local preview:** new state `list-failed` (no existing state showed a list failure): every scan's coverage gets a made-up `list_failed` row (custom scripts, 150 rows, HTTP 503), so the Overview shows the warning. | Requested by Rob on November 17, 2026 |
| 17.12.14 | Tests (`tests/test_list_failed.py`, `tests/test_fatal.py`, `tests/test_app.py`): `list_all` keeps the rows and the error; the synthetic setting; a failure on the first page (the other types scanned exactly as without it, the `LIST_FAILED` and `INVENTORY` lines, the coverage row and note, status succeeded) and after some rows (those rows kept); two failed lists; the note without a status; the custom list failing (template copies read under their own type); the workflow list failing on the first page (no workflows, no archived jobs from references) and partway; every list failing (FATAL with the first failure's error and step, the failed row, exit 1); one failed list no longer stops the scan; the Overview warning in the new state, escaped, and from `list_failed` rows only; the test summary lines; and no exception text in the log, tables, CSV, or summary. | Requested by Rob on November 17, 2026 |

**Implementation choices, for review:**

- The workflows read before the workflow list failed are read as usual, with their references and the archived jobs they run. Only the workflows the list did not return add nothing. With a failure on the first page (the likely case), no archived jobs are added through references at all.
- The note says "1 row" for one row and puts commas in large counts ("1,250 rows"). A failed type's `INVENTORY` line counts the rows read as `listed`.
- The note's text lives in `common/models.py`, so the local preview's made-up row uses the same text as the scanner.
- The scan does not retry a failed list; the note asks for a new scan.

#### Part C: a timeout on Civis requests

| # | Change | Status |
|---|---|---|
| 17.12.15 | Confirmed in the installed civis 2.10.0 source: `Endpoint._make_request` makes a new session for each request with `civis.base.open_session` and, under `Endpoint._lock`, sends it through `civis._retries.retry_request`, which calls `sess.send(req)` with no timeout. `get_api_spec` (the `/endpoints` download when `civis.APIClient()` is made) does the same with `open_session` imported by name into `civis.resources._resources`. The CLI also imports it; the scanner does not use the CLI. | Requested by Rob on November 17, 2026 |
| 17.12.16 | `install_request_timeout()` in `scanner/ratelimit.py` replaces `open_session` in those two modules with a wrapper that returns the same session with a `send` that sets `timeout=(REQUEST_CONNECT_TIMEOUT_SECONDS, REQUEST_READ_TIMEOUT_SECONDS)`, 15 and 120 seconds, when the caller gave none (a caller's own timeout is kept), and counts requests that end in a timeout before raising the error again. `live_run` calls it before `civis.APIClient(...)`. If either module has no `open_session`, nothing is installed and it logs `REQUEST_TIMEOUT installed=no`; otherwise `REQUEST_TIMEOUT installed=yes connect=15 read=120`. Calling it twice wraps nothing twice. requests is never patched globally: `SafeHttp` and civis.io's own file transfers keep their own timeouts. | Requested by Rob on November 17, 2026 |
| 17.12.17 | A timed-out request raises at once: civis's retry policy retries only on status codes, so it does not retry a timeout, and no retry is added. The lock is released when the error leaves `_make_request`. | Requested by Rob on November 17, 2026 |
| 17.12.18 | The final `RUN` line adds `request_timeouts=<n>` at the end of `scan_log.RUN_COUNTS`, in the `scan_log` docstring, and in `app/summary.RUN_COUNTS`. Like the other counts, a resumed run counts only its own (the runner takes the process count at its start). `REQUEST_TIMEOUT` lines are scanner lines in the test summary, not "other" lines. | Requested by Rob on November 17, 2026 |
| 17.12.19 | The docstrings in `scanner/ratelimit.py` (`civis_retrying`, the module) and the comment in `scanner/__main__.live_run` no longer say the timeout is not handled. | Requested by Rob on November 17, 2026 |
| 17.12.20 | Tests (`tests/test_request_timeout.py`, skipped on civis 2.7.1 like `tests/test_retries.py`): civis 2.10.0's own client with `requests.adapters.HTTPAdapter.send` stubbed to serve the bundled API spec for `/endpoints` (a made-up API host, no network): every request after `install_request_timeout()` carries the timeout, and without it none does; a caller's own timeout is kept in both modules; a stubbed `ReadTimeout`, `ConnectTimeout`, or body-read timeout raises out of the API call, is sent once, is counted, and releases civis's lock (a second call in another thread completes); other errors are not counted; a missing `open_session` installs nothing and logs `installed=no`; calling it twice does not wrap twice; `live_run` installs it before making the client; the RUN line and the test summary carry `request_timeouts`. | Requested by Rob on November 17, 2026 |

**Where a timeout goes** (each raises requests' `ReadTimeout` or `ConnectTimeout` out of the civis call; the scan never logs its message):

| Path | What happens |
|---|---|
| Detail calls in inventory (`scripts.get_*`, `notebooks.get`, `services.get`, `workflows.get`, `jobs.get`) | The object is not scanned with "Reading this object failed (ReadTimeout)." (`describe_error`, unchanged). A failed template or backing script read gives the custom script "The template could not be read. Reading this object failed (ReadTimeout)." (or "The template's backing script could not be read. ..."), and a failed `jobs.get` for a workflow reference adds the workflow's coverage note, as for any other error. |
| List calls | Part B: `LIST_FAILED ... error=ReadTimeout` (no status), the rows read are kept, and the note ends "(ReadTimeout)". |
| The users list | **Changed by 17.12.24:** `"all"`: falls back to the active list, as after a 403 or 404 (`USERS source=active reason=timeout`). `"active"` (after a fallback): the scan goes on with no user lookup (`USERS source=none reason=timeout`). Before 17.12.24, a timeout on `"all"` stopped the scan with `FATAL error=ReadTimeout step=inventory_users`. |
| `scanning_user` (`users.get_me`) | `FATAL ... step=scanning_user`, the failed row, exit 1. |
| The run log and deployment log reads | "The run log could not be read. Reading this object failed (ReadTimeout)." The object is partial or not scanned as before. |
| The git file read through Civis (`get_git`, commits, file) | `CIVIS_GIT_FAILED ... error=ReadTimeout`; a workflow falls back to its saved definition, a Python script gets the existing reason. |
| `notebooks.get` before a download | Not scanned with "The link to the notebook file could not be requested from Civis. Reading this object failed (ReadTimeout)." No retry (only an HTTP 403 or 400 from the file host is retried). |
| Table writes (civis.io's API calls and the schema checks) | `TABLE_WRITE_FAILED table=<table> error=ReadTimeout`; the scan ends `tables_failed` and still saves the CSV. The dedicated-schema check before any write: no tables written, the CSV still saved, as for any failed check. |
| The CSV output (`file_to_civis` API calls, the run output post) | `OUTPUT_FAILED error=ReadTimeout`; the status is unchanged. |
| The client's API spec download in `live_run` | Before the scan starts: `FATAL ... step=setup`, exit 1. |

**Worst-case lock time.** `civis_retrying` checks its 120 seconds after each try. A try that answers with a retried status (429, 502, 503, or 504 on GET) just before 120 seconds, a wait of at most 30 seconds, and one more try of at most 15 + 120 seconds hold civis's lock for about 285 seconds (4 minutes 45 seconds). Before this part there was no limit. Two limits remain, stated in the docstring: the read timeout is the time between bytes, so a server that keeps sending slowly can take longer, and civis waits at least a `Retry-After` header before a retry, whatever its value.

**Implementation choices, for review:**

- A timeout while the response body is read surfaces from requests as a `ConnectionError` caused by urllib3's `ReadTimeoutError`. It is counted in `request_timeouts` too; in coverage notes it reads "(ConnectionError)".
- `scanner/ratelimit.py` recognizes requests' exceptions by class name, so it imports no HTTP client and the network test (only `scanner/retrieval/http.py` imports one) is unchanged.
- The `REQUEST_TIMEOUT` line is logged on every call that finds `open_session`, which in a live scan is once. The test summary does not report it.

**Review change (November 17, 2026):**

| # | Change | Status |
|---|---|---|
| 17.12.24 | **A request timeout on the "all" users list falls back to the active list, like HTTP 403 or 404** (changes 17.5.1 for timeouts). The test is `scanner/ratelimit.is_request_timeout` (the former `_timed_out`, now public and used by both the timeout wrapper and `scanner/inventory/users.load_users`): requests' `Timeout`, or its `ConnectionError` for a read timeout while the body is read, matched by class name, so ratelimit still imports no HTTP client. Any other error on the "all" list still raises (`FATAL ... step=inventory_users`), and an active list that then fails gives source "none", as before. The cause is recorded without any error text: `UserLookup.reason` "timeout"; the log line `USERS source=active reason=timeout` (a 403 or 404 keeps `status=NNN`); for source "none" the active list's own failure, `status=NNN` or `reason=timeout`; `scan_log.users` takes the reason from `scan_log.USER_REASONS` ("timeout") and refuses a status with it. The coverage notes say "(the request timed out)" in place of " (HTTP 404)" (`USERS_ACTIVE_NOTE` and `USERS_NONE_NOTE`, whose placeholder is now `{cause}`). The test summary's `users_list` shows `active reason=timeout` or `none reason=timeout`; an unknown reason is "other" (`app/summary.USER_REASONS`). A timed-out "all" call can add up to about 285 seconds (the worst case above) before the fallback, and it is counted in `request_timeouts`. The synthetic client's `users_list_errors` takes `"read_timeout"`, `"connect_timeout"`, or `"body_read_timeout"` to raise a made-up requests timeout. Tests: `tests/test_users_timeout.py` (each timeout kind on "all", on both lists, a timeout then a 404, a 404 then a timeout, a 500 still FATAL, dry runs with the USERS line and the coverage note and no FATAL, the summary lines, and no exception text in the log, tables, CSV, or summary) and `tests/test_request_timeout.py` (civis 2.10's own client: the timed-out "all" call is counted and the active list is read). No existing test asserted FATAL on a timeout of the "all" list; the ones that assert FATAL use HTTP 500 and are unchanged. | Decided by Rob on November 17, 2026 |

#### Part D: Inventory progress wording

| # | Change | Status |
|---|---|---|
| 17.12.21 | `app/views.progress_view`, words only. During the detail calls: headline "Inventory: checking <n> of <m> listed objects" (was "Inventory: <n> of <m> objects read"), step detail "<n> of <m> listed objects checked" (was "<n> of <m> objects"). After inventory: step detail "<n> Python objects found" (was "<n> Python objects listed"), from the code phase total as before. Code scan: headline "Scanning code and logs: <n> of <m> Python objects" (was "... <n> of <m> objects"), step detail "<n> of <m> Python objects" (was "<n> of <m> objects"). "Listing Python objects" and "Listing every Python object" (before the first inventory `PROGRESS` line) are unchanged. | Requested by Rob on November 17, 2026 |
| 17.12.22 | The log keys and values are unchanged (`PROGRESS phase=inventory objects_done objects_total`). The `scan_log` docstring says what each total counts, and so does the comment on `Progress` in `app/backends/base.py`. Tests that check these strings (`tests/test_app.py`, `tests/test_scripts_js.py`) and TESTING.md item 3.3 use the new text. The README quotes none of them. | Requested by Rob on November 17, 2026 |

#### Part E: docs

| # | Change | Status |
|---|---|---|
| 17.12.23 | This section, and notes in 17.5.8, 17.5.9, 17.6.18, 17.8.15, and 17.9 "Not changed". CLAUDE.md (status, scanner flow, the users and FATAL paragraph, the local preview states, and the test list). README (what the scanner reads in docker commands, and the Overview's warning when a list stops partway; it lists no `RUN` counts). TESTING.md (items 3.3, 3.4, 3.6, and 4.6, and the results lines for 3.4 and 4.6). SECURITY.md describes none of these four parts outside "By design", so it is unchanged. | Requested by Rob on November 17, 2026 |

The dry run of the synthetic instance, before and after this part:

```
Before: RUN ... status=succeeded objects_total=38 objects_scanned=38 api_calls=102 github_tarball_requests=8 github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4 notebook_links=4 notebook_link_retries=0
        39 findings; affected objects 20, advisory objects 10
After:  RUN ... status=succeeded objects_total=39 objects_scanned=39 api_calls=103 github_tarball_requests=8 github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4 notebook_links=4 notebook_link_retries=0 request_timeouts=0
        43 findings; affected objects 21, advisory objects 10
```

The new container script 212 adds one object, one detail call, and two findings; workflow 601's new container task adds two findings to an object that already had one. The container `INVENTORY` line is `listed=12 kept=9` (was 11 and 8), and inventory progress counts 42 listed objects (was 41).

**Expected in the next live test:** the test container scripts have their `python -c` findings (TESTING item 4.6), `LIST_FAILED` and `list_failed` appear only if a list fails, `REQUEST_TIMEOUT installed=yes connect=15 read=120` is near the top of the run log, and `request_timeouts` is 0 or small.

#### Not changed

- The request budget, the retries policy (17.5.7), scanner resources, and the Content Security Policy. No inline scripts or styles.
- No table or column change; the only new stored values are `list_failed` coverage rows in existing columns. No new SQL statement kinds and no new Civis API write calls. `app/` and `common/` still call only civis 2.7.1 methods.
- The users list's own fallback (17.5.1) for errors other than a timeout: any other failure of the "all" list still stops the scan. (A timeout falls back since 17.12.24.)
- Legal text and SECURITY.md "By design".

### 17.13 Post-test build, part 3: resume without editing the job (November 17, 2026)

**Why.** The first live test of `v0.1.0-rc10` is finished. This is the third of four post-test parts that make up one build, which gets one new tag later and a retest with a fresh install. It builds "Resume a stopped scan from the app," approved on November 4, 2026 (17.2, "Approved for after the live test"): a stopped scan is picked up where it stopped, and nobody edits the scanner job to do it. Requested by Rob on November 17, 2026. No tag.

**Why the design is this one (decided by Rob on November 13, 2026).** Civis starts a container run with the job's saved parameters: `POST /scripts/containers/{id}/runs` takes the job ID and nothing else (civis 2.10 API spec), so the app cannot pass a run ID to one run. Setting `RUN_ID` on the job would edit a Civis object, which the read-only rule forbids. Writing a "resume requested" row from the app was considered and not chosen: it adds an app write and a status value every `scan_runs` reader would have to skip. So the scanner decides by itself, from its own tables and one read call, whether to resume. The app writes nothing new and calls nothing new.

#### The decision

`common/resume.py` (Python 3.12 and 3.14, no civis import) holds `RESUME_WINDOW_HOURS = 24`, `MAX_RESUMES = 2`, and one pure function, `decide`, that the scanner and the app both use. Only the newest scan, by its first start, is considered. Checked in this order; the first that applies starts a new scan with that reason:

| Reason | A new scan starts when |
|---|---|
| `no_scan` | There is no scan at all. |
| `last_scan_finished` | The newest scan has a `succeeded` or `tables_failed` row, or its newest row is not `running` or `failed`. |
| `run_state_unknown` | No row of that scan has a Civis run ID (a dry run). |
| `run_active` | One of its Civis runs is still queued or running. |
| `run_state_unknown` | Its newest Civis run's end time is not known (not read, not listed, or empty). |
| `too_old` | Its newest Civis run ended more than 24 hours ago (exactly 24 hours still resumes). |
| `resumed_twice` | It was resumed 2 times already: its distinct Civis run IDs minus one. |
| `version_changed` | A row's `tool_version` is not this build's `__version__`. |
| `settings_changed` | A row's `lookback_days` or `github_token_attached` (in `parameters`) differs from the current value, or the row's parameters cannot be read. `max_concurrency`, `request_budget_per_5_minutes`, and `retention_days` do not block a resume. |
| `results_saved` | It already wrote its `summary` rows to `coverage`, so a resume would write them twice. |
| `tables_unavailable` | Scanner only: the tables could not be created or the schema check failed. |
| `read_failed` | Scanner only: a read for the decision failed. |

Otherwise it is resumed. A caller that cannot check an input passes None and that check is skipped.

#### Part A: the scanner

| # | Change | Status |
|---|---|---|
| 17.13.1 | `scanner/runner.py`: after the dedicated-schema check and `ensure_tables`, and before the "running" row, `_resume_decision` reads the `scan_runs` rows (`ResultSink.scan_run_rows`: `run_id`, `started_at`, `status`, `tool_version`, `parameters`, `civis_job_id`, `civis_run_id`, `recorded_at`), then, only for a stopped scan whose newest Civis run belongs to this job, that run with `scripts.get_containers_runs(job_id, civis_run_id)` through the `BudgetedClient` (civis 2.10, a read, the `get_*` name so it runs on civis v3; only `state` and `finished_at` are kept), then, only when everything else allows a resume, `ResultSink.has_summary_rows(run_id)` (`SELECT COUNT(*) ... FROM <schema>.coverage WHERE run_id = ... AND row_kind = 'summary'`). Both sinks have both reads (SQLite and Civis forms), SELECT only, results schema only. | Requested by Rob on November 17, 2026 |
| 17.13.2 | On a resume, the run continues exactly as the `RUN_ID` path did: the same run ID, finished objects skipped, earlier rows kept, the first start used for the window (17.6.10), and `resumed_run_id` in `parameters`. Unusable tables give `tables_unavailable`, and any failed read gives `read_failed`; the decision never stops the scan, and a failed read does not turn the table writes off. | Requested by Rob on November 17, 2026 |
| 17.13.3 | One line before the `RUN ... status=running` line (`scan_log.resume`): `RESUME decision=resume run_id=<id> resumes=<n>` (n is this resume's number, 1 for the first) or `RESUME decision=new reason=<reason>` (`common.resume.REASONS` only). | Requested by Rob on November 17, 2026 |
| 17.13.4 | `ScanConfig.from_env` no longer reads `RUN_ID`. A live run with a non-empty `RUN_ID` in its environment (a job set up on an earlier release) ignores it and logs `RUN_ID_IGNORED` once (`config.run_id_left_over`, `scan_log.run_id_ignored`). The dry run keeps `--run-id` for local resume tests, and `AlreadyFinished` stays for it; its message now says to run the dry run again without `--run-id`. A dry run without `--run-id` makes the same decision; it can resume only when `civis_job_id` and `civis_run_id` are set and the synthetic instance's `container_runs` holds the stopped run. | Requested by Rob on November 17, 2026 |
| 17.13.5 | The synthetic client answers `scripts.get_containers_runs` from `container_runs` (`"<job ID>/<run ID>": {state, finished_at, ...}`); a run that is not there answers 404, and `_error` raises a status or a made-up timeout. | Requested by Rob on November 17, 2026 |
| 17.13.6 | Tests (`tests/test_resume.py`): every branch of the decision with made-up rows and times, including the window edge, a scan resumed once and twice, a changed version, a changed lookback, a token added and removed, a scan that saved its summary rows, an active run, text values as Civis returns them, and checks a caller skips; the runner resuming a canceled scan (only a "running" row) and a failed scan (a "failed" row from FATAL), skipping finished objects and keeping the label "Civis run <first ID>"; the next start after a resumed scan finishes starting a new scan; a third resume refused; a failed or timed-out Civis read, a 404, unusable tables, and failed table reads starting a new scan; a run of another job not read; the read charged to the budget; no read when the last scan finished; `RUN_ID` in the environment ignored with the log line; and the `RESUME` line holding no names or text from Civis. `tests/test_sql_scope.py` covers the two new SELECTs. The write-call test in `tests/test_security.py` is unchanged: no new Civis write call. | Requested by Rob on November 17, 2026 |

#### Part B: the app

| # | Change | Status |
|---|---|---|
| 17.13.7 | **Overview.** `app/views.resume_window` runs `decide` with what the app already has: the `scan_runs` rows, `jobs.runs()`, the app's `__version__`, the job's `LOOKBACK_DAYS` (`JobSettings.lookback_days`), and whether the job's `GITHUB` parameter has a saved argument or fixed value (`JobSettings.github_attached`; never the credential). When it would resume, one line shows under Run scan: "The last scan stopped before it finished. Run scan picks it up where it stopped, unless the tool or the scanner job's settings changed since it started. After <local time>, Run scan starts a new scan." The time is the end of the 24-hour window, with the existing local-time markup. The button keeps its label. No Civis call and no write. | Requested by Rob on November 17, 2026 |
| 17.13.8 | The "No completed scan yet" empty states for a failed or canceled last scan end with "Within 24 hours of when it stopped, Run scan picks it up where it stopped, unless the tool or the scanner job's settings changed. After that, Run scan starts a new scan." | Requested by Rob on November 17, 2026 |
| 17.13.9 | **Progress.** `Progress.feed` parses the `RESUME` line (`resumed_scan`). While a resumed scan runs, the progress card's headline starts with "Resuming <label>." (the 17.9 label), on the page and in the status API. **Scan history** shows "Resumed <n> time(s)" under the label of a scan with resumes (its distinct Civis run IDs minus one, `ScanRun.civis_run_ids`), and shows the scan once: an earlier Civis run of a resumed scan has no row of its own. | Requested by Rob on November 17, 2026 |
| 17.13.10 | **Setup line 4.** `RUN_ID` on the job, as a parameter or an argument, with any value or none, is "review": "RUN_ID is no longer used. The scanner resumes a stopped scan by itself." with the fix "Remove RUN_ID from the scanner job (see README, Create the scanner job)." `RUN_ID` is out of `OPTIONAL_PARAMETERS` and `README_PARAMETERS`, so a job without it passes, and it is not also counted as a name not in the README. With other issues, the line keeps the worst result and both fixes. The preview's `setup-failures` job keeps its `RUN_ID`, so that state shows the review. | Requested by Rob on November 17, 2026 |
| 17.13.11 | **Test summary.** `resume: resume` or `resume: new reason=<reason>` for the chosen scan, from its log's `RESUME` line, allow list only (`common.resume.DECISIONS` and `REASONS`), else `other`, or `not_found`. `RESUME` and `RUN_ID_IGNORED` are scanner lines, not "other" lines. | Requested by Rob on November 17, 2026 |
| 17.13.12 | **Local preview.** The seed adds Civis run 504, canceled three hours before the build after 20 objects, and Civis run 505, still running, which resumes it through the scanner's own decision (the earlier runs' states are in the synthetic `container_runs`), so the normal state shows "Resuming Civis run 504." and Scan history shows "Resumed 1 time". Each seeded run logs its `RESUME` line (501 `no_scan`, 502 and 504 `last_scan_finished`, 503 `too_old`, 505 a resume). The existing `first-scan-cancelled` state shows the Overview line: there Civis run 505 is canceled 12 minutes after it started. No new state. `failed` and `tables-failed` drop run 504 as well as the running run, so they show what they did before. | Requested by Rob on November 17, 2026 |
| 17.13.13 | Tests (`tests/test_app.py`, with updates in `tests/test_empty_states.py`, `tests/test_setup_page.py`, `tests/test_preview.py`, and `tests/test_security.py`): the line shown, not shown after the window (one second either side), after two resumes, with a run active, in other states, and after a `LOOKBACK_DAYS` change or a `GITHUB` value; the progress text and a new scan with no "Resuming"; the Scan history count and one row per scan; the Setup line; the summary line; and escaping of the label. `Services.wall_clock` lets tests set the time. The GitHub token test now allows the bare parameter name `GITHUB` in `app/job_settings.py`, which reads only whether the job's parameter has a value. | Requested by Rob on November 17, 2026 |

**What the app checks and what it leaves to the scanner.** The app checks every reason except `results_saved` (it would need a new read of `coverage`), `tables_unavailable`, and `read_failed`. Its run states come from the job's 20 newest runs; a stopped scan whose newest run is not among them has no line. The scanner decides; the line is a forecast.

#### Part C: docs

| # | Change | Status |
|---|---|---|
| 17.13.14 | This section; the 12 parameter table, 16.17, and 17.2's approved item marked. README: "Resuming a stopped scan" rewritten (what stops a scan, the conditions, what starts a new scan, the Overview line, "Resuming", Scan history, the `RESUME` line, and removing a `RUN_ID` left from an earlier release); `RUN_ID` out of the parameter table. TESTING.md 5.4 rewritten with no job edit, and its results line. CLAUDE.md (status, scanner flow, app flow, Setup line 4, and the test list). SECURITY.md lists the new read call and says the app writes nothing new. | Requested by Rob on November 17, 2026 |

The dry run of the synthetic instance has no Civis run ID, so it starts a new scan with no Civis read: its `RUN` line is unchanged, with `RESUME decision=new reason=no_scan` (or `run_state_unknown` after a stopped dry run) right before `RUN ... status=running`.

**Expected in the next live test:** a `RESUME decision=new reason=no_scan` line on the first scan of the fresh install; TESTING 5.4 shows the Overview line after a cancel, "Resuming" during the resumed run, `RESUME decision=resume ... resumes=1`, `objects_scanned` below `objects_total`, the same label, and then `RESUME decision=new reason=last_scan_finished`.

**Implementation choices, for review:**

- `run_active` is checked before the end time, because an active run has no end time yet.
- Only a Civis run of this job is read: when the stopped scan's newest Civis run has another `civis_job_id`, the scanner reads nothing and starts a new scan (`run_state_unknown`).
- If Civis leaves `finished_at` empty on a canceled run, the scan is never resumed (`run_state_unknown`). TESTING 5.4 shows which it is.
- `__version__` is `0.1.0` on every release candidate so far, so moving between `-rcN` tags does not block a resume; a version bump does.
- The settings check reads every row of the scan; a row whose `parameters` cannot be read counts as changed.
- The `RUN ... status=running` line now comes after `ensure_tables` and the decision, so a `TABLE_WRITE_FAILED` from creating the tables now comes before it.
- A dry run's `--run-id` also logs `RESUME decision=resume`, with the resume number from its rows.
- The progress card adds "Resuming <label>. " to the start of its existing headline, so `scan-status.js` is unchanged.
- In Scan history, a resumed scan's Started time is its first start, and its Duration runs from then to the end of its newest run, gaps included.
- In the local preview, the Overview line shows for 24 hours after the preview was built, like a real window.
- 16.22's question (who the job runs as) is not checked by 5.4 any more, because nobody edits the job.

#### Not changed

- No new table, column, or SQL statement kind; the two new reads are SELECTs in the results schema. No new Civis write call. `app/` and `common/` still call only civis 2.7.1 methods, and the app adds no Civis call.
- The request budget, retries, and timeouts. The Content Security Policy; no inline scripts or styles.
- Legal text and SECURITY.md "By design".

### 17.14 Post-test build, part 4: install script and setup rewrite (November 17, 2026)

**Why.** The first live test of `v0.1.0-rc10` is finished. This is the last of four post-test parts that make up one build, which gets one new tag later (`v0.1.0-rc11`) and a retest with a fresh install. It adds an install script that an admin pastes into Civis, which creates and updates the scanner job and the Service through the Civis API, and rewrites the README setup around it. Requested by Rob on November 17, 2026. No tag.

#### What the live test showed

Interface behavior, field names, and aggregate measurements only.

- **Forms.** The Civis forms cannot set the scanner job's repository (the **Repository** field is a dropdown of repositories from a GitHub account on the user's profile), the Service's On Demand schedule, or, as far as the test saw, the Integer and Custom Credential parameter types. A saved job page may clear the repository (17.10).
- **The helper.** Every one of these was set by a private helper script, run as a Civis Python script signed in as the Robot user, with `scripts.patch_containers` (`repo_http_uri`, `repo_ref`, `required_resources`, `params`, `arguments`) and `services.patch` (`git_repo_url`, `git_repo_ref`, `environment_variables`, `schedule` as `{"runtimePlan": "on_demand", "recurrences": []}`, `credentials` as an empty list). Those calls and field names are tested. Its safety checks: it stops unless the running user owns the object and the object's image and command are this tool's; it keeps `RESULTS_DB` and `RESULTS_SCHEMA` exactly as they are and checks that after the update; it lists the names of any other fields that changed; before it attaches a GitHub credential, it reads it and stops unless its type is Custom; it prints only pass or fail, field names, fixed labels, and error types.
- **`RESULTS_DB`.** The value had the `object` shape (`{"database": <id>, "credential": <id>}`, 17.2.8).
- **Resources.** Three scans without a token peaked at about 215 MB of memory and 40 to 45 millicores of CPU. No scan with a GitHub token has run yet; that test moves to the retest of this build, so the with-token profile comes from the design limits: the GitHub file cache holds at most 1 GB of text (`CACHE_MAX_BYTES`), each tarball is streamed to the temp directory and deleted (at most 200 MB, `TARBALL_MAX_BYTES`), and each notebook file is held in memory while it is scanned (at most 50 MB, `NOTEBOOK_MAX_BYTES`, one per thread). The 1 GB cache plus the 215 MB peak plus four notebooks fits in 4096 MB.

#### The rule exception (decided by Rob on November 13, 2026)

The standing rule (17.2) says the tool never creates or edits any Civis object other than its results schema, tables, rows, scanner runs, and their CSV outputs, and "The app creating the scanner job" was rejected under it. The install script is not the app or the scanner: an admin reads it, sets its values, and runs it by hand, once to install and once per update, as they would follow the README by hand. Rob decided to keep the rule for the scanner and the app, and to add the install script as the one stated exception. It creates the scanner job and the Service, and on update changes only the fields it lists, on the two objects whose IDs the admin gives. It never deletes, archives, or shares anything, and never starts a run or a deployment. **Rob's condition:** the script must not be able to touch anything else in the client's Civis (Part A).

#### Part A: the rule and how the script is held to it

| # | Change | Status |
|---|---|---|
| 17.14.1 | CLAUDE.md "Hard rules" and SECURITY.md (a new section, "The install script", outside "By design") state the exception and the design below. The scanner and the app stay read-only as before. `tests/test_install_boundary.py` checks that `scanner/`, `app/`, and `common/` never import the install script, and that `install/` has no `__init__.py`. | Decided by Rob on November 13, 2026 |
| 17.14.2 | **Four write calls.** The script's only write calls are `scripts.post_containers`, `scripts.patch_containers`, `services.post`, and `services.patch`, each called directly. Every other call is a read: `users.get_me` (or `users.list_me` where `get_me` is missing), `credentials.get` (the results credential and the GitHub credential's type), `databases.get` or `databases.list` (the database lookup), `scripts.get_containers`, and `services.get`. It sends no SQL, calls nothing in `civis.io`, reads no table, file, run log, or other script, and never asks for a credential's secret. | Requested by Rob on November 17, 2026 |
| 17.14.3 | **Identity checks.** A patch goes only to an object that passed the identity check in the same run, read fresh right before the patch. The scanner job: owned by the running user (`author`), image `civisanalytics/datascience-python`, and command exactly the scanner command (apart from leading and trailing spaces, like `common/release.scanner_job_mismatches`). The Service: owned by the running user (`user`), image `civisanalytics/civis-services-flask`, and either its repository is this repository or its `SCANNER_JOB_ID` equals `JOB_ID`. The helper checked only the Service's image; this is stricter on purpose. In install mode, a patch goes only to the ID the same run's post returned. | Requested by Rob on November 17, 2026 |
| 17.14.4 | **Before any write.** Every check runs before the first write. A failed check prints `CHECK <label>: fail reason=<fixed reason>` or `error=<type> [status=N]` and "Nothing changed." | Requested by Rob on November 17, 2026 |
| 17.14.5 | **Tests** (`tests/test_install_script.py`, a recording fake client): 18 scenarios (check, install with and without a token, install by database ID, service only, update, clear, refused objects, and each failing call), every call is a listed read or one of the four writes, and the source names no other civis method; every patch's ID is the object read right before it (update) or the one the preceding post returned (install); a job owned by another user, with another image, or another command, and a Service owned by another user, with another image, or with another repository and another `SCANNER_JOB_ID`, are refused with no write; no `civis.io` use, no SQL text, and no delete, archive, share, run, deployment, transfer, clone, token, or project call in any mode. The security walkers in `tests/test_security.py` and the self-scan cover `install/`; the write list adds the two `scripts.*` writes (the walker reads `post` and `patch` alone as Flask route decorators, so `services.post` and `services.patch` are checked in the install tests). | Requested by Rob on November 17, 2026 |

#### Part B: the install script

| # | Change | Status |
|---|---|---|
| 17.14.6 | New `install/civis_install.py` (Apache 2.0 header). Standard library and `civis` only, no import from this repository; `main(client, settings=None)` and `if __name__ == "__main__"` with `civis.APIClient()`, so tests pass a fake. Settings at the top, each with a one-line comment: `MODE` (`"check"` by default), `TAG`, `RESULTS_DATABASE`, `RESULTS_CREDENTIAL`, `RESULTS_SCHEMA`, `GITHUB_CREDENTIAL`, `LOOKBACK_DAYS`, `RETENTION_DAYS`, `JOB_ID`, `SERVICE_ID`, and `INSTALL_SERVICE_ONLY`; the code is below "Do not change anything below this line". | Requested by Rob on November 17, 2026 |
| 17.14.7 | **Constants** equal `common/release.py` (a test checks each): the repository URL, the scanner command, both pinned images and tags, the health path (new `HEALTH_PATH`), the default `LOOKBACK_DAYS` and its range, the `RETENTION_DAYS` range (new `RETENTION_DAYS_RANGE`, now also used by `scanner/config.py`), the parameter names and types (new `PARAMETER_TYPES` and `REQUIRED_PARAMETERS`), the release tag pattern, the schema name rule (`common/sql`), and both resource profiles. The repository check and the job's image and command check give the same answers as the app's. | Requested by Rob on November 17, 2026 |
| 17.14.8 | **Checks in every mode:** the settings; the running user; `RESULTS_CREDENTIAL` readable and of type Database; the database found by ID or by name (an exact name, else one case-insensitive match); `RESULTS_SCHEMA` a plain identifier; the GitHub credential, if set, readable and of type Custom. In update mode (and install with `INSTALL_SERVICE_ONLY`), the results settings must be `None`, and the checks run on the job's own `RESULTS_DB` credential, database, and `RESULTS_SCHEMA`. | Requested by Rob on November 17, 2026 |
| 17.14.9 | **Resource profiles** (`common/release.ResourceProfile`): with a GitHub credential, CPU 1000, memory 4096 MB, disk 4 GB (the 1 GB cache, the scans' peak, and up to one 200 MB tarball per thread on disk); without one, CPU 500, memory 2048 MB, disk 1 GB (no cache and no tarballs: CPU peaked at 45 in every scan, memory holds the 215 MB peak plus up to one 50 MB notebook per thread, and the disk holds only the clone, about 2 MB, and the CSV report). `MEMORY_PER_EXTRA_THREAD_MB` (512) applies to both, from the job's `MAX_CONCURRENCY`. The script picks the profile from `GITHUB_CREDENTIAL`; on update with `None`, from whether the job already has a `GITHUB` value. | Requested by Rob on November 17, 2026 |
| 17.14.10 | **MODE "check"** reads, prints the checks and `PLAN` lines (the fields install would post and patch, or the fields update would change, the profile, and whether `RUN_ID` would be removed), and writes nothing. When `JOB_ID` or `SERVICE_ID` is set, it checks an update; otherwise an install. | Requested by Rob on November 17, 2026 |
| 17.14.11 | **MODE "install"** creates the scanner job with `scripts.post_containers`, sets its repository, tag, parameters, and arguments with `scripts.patch_containers`, creates the Service with `services.post`, and sets its repository, tag, variables, On Demand, and no credentials with `services.patch`. Parameters: `RESULTS_DB` (Database, required) and `RESULTS_SCHEMA` (String, required), plus `GITHUB`, `LOOKBACK_DAYS`, and `RETENTION_DAYS` (not required) only when set; arguments with `RESULTS_DB` in the `object` shape; no `RUN_ID`. It reads both back and prints `RESULT` lines: `repository_set`, `tag_set`, `image_set`, `resources_set` (with the profile), `params` (with the names), `results_db_shape`, `env_set`, `on_demand`, `credentials_none`, and `other_fields_changed`. | Requested by Rob on November 17, 2026 |
| 17.14.12 | **Recovery.** A failed job post says Civis did not confirm a new job and to archive one if Civis lists it; a failed job patch prints the job's ID and says to archive it and install again; a failed Service post or patch prints the IDs created, says to archive an unfinished Service, and how to rerun with `INSTALL_SERVICE_ONLY = True` and `JOB_ID` for the Service, and `MODE` `"update"` for later changes to the job. `INSTALL_SERVICE_ONLY` checks the job's identity and that its tag equals `TAG`. | Requested by Rob on November 17, 2026 |
| 17.14.13 | **MODE "update"** does the helper's work for both objects: the owner and identity checks, then, read fresh before each patch, only the fields that differ: the repository and tag, the pinned image tag, resources, optional parameters (`"clear"` removes `GITHUB` or `RETENTION_DAYS`, argument and definition), the Service's `SCANNER_JOB_ID` and `CIVIS_SERVICE_HEALTH_PATH` (every other variable kept), On Demand, and no credentials. It removes a `RUN_ID` parameter and argument and reports `run_id_removed: yes` or `no_parameter`, keeps `RESULTS_DB` and `RESULTS_SCHEMA` (values and definitions) and checks them after (`results_kept`), and lists other changed fields by name. | Requested by Rob on November 17, 2026 |
| 17.14.14 | **Output.** `CHECK`, `PLAN`, `WRITE`, `RESULT`, `RECOVER`, and `NEXT` lines with fixed labels, pass or fail, field names, and error types only. The IDs of new objects print on one line starting `KEEP IN CIVIS:`, with a sentence that they are needed for every later update and are not to be sent to anyone who supports the setup. The `NEXT` lines: share both objects with Civis admins only and remove the default group, Start Deployment (install) or Update Deployment (update), Set up results storage (install), the Setup page, and archive the script's Civis copy. | Requested by Rob on November 17, 2026 |
| 17.14.15 | **Tests** (`tests/test_install_script.py`): every method called exists in the civis 2.10 API spec and binds with the arguments sent (skipped on civis 2.7.1); nested keys are the live-tested forms (`disk_space`, `runtimePlan`) and parameter definitions use only the spec's keys; check writes nothing; install's post and patch fields, in order, for each token case; `RESULTS_DB` in the `object` shape (and the app reads it as `object`); no `RUN_ID`; update keeps the results settings, removes `RUN_ID`, sets and clears optional parameters, restores a cleared repository, keeps other variables, lists other changed fields, and fails a result that did not take; a refused Custom check; each failure's recovery lines; no printed line holds a marker seeded into names, credential fields, database names, variables, or error messages (the `KEEP IN CIVIS:` line holds only the two new IDs); the constants; and imports of the standard library and `civis` only. | Requested by Rob on November 17, 2026 |

#### Part C: the Setup page, the README, and TESTING.md

| # | Change | Status |
|---|---|---|
| 17.14.16 | **Setup line 2** checks CPU, memory, and disk against the profile that matches whether the job has a `GITHUB` value: below is fail, above is a warning ("more than needed"), as before. The line shows the profile in its details ("Resource profile: without_token (500 CPU, 2048 MB, 1 GB)"). Its fix points to the install script's update. The local preview's job and the test fakes use the profile without a token. | Requested by Rob on November 17, 2026 |
| 17.14.17 | **README "Setup".** "Settings the Civis forms cannot set", "Create the scanner job", and "Create the Service" are replaced. "Before you start" stays, and its token item says to set `GITHUB_CREDENTIAL` in the script. New "Install" (10 steps: a Python script signed in as the Robot user, the script from the release tag, its values, check, install, the `KEEP IN CIVIS:` IDs, sharing, Start Deployment, the frame rule), "What the install script sets" (both objects' fields, values, and when, plus the parameter table and "Which scripts a scan checks"), and "Who the job runs as" (run the script as the Robot user). "Update to a new release" is `MODE` `"update"` with the new tag and no page save. The README says plainly not to save the scanner job's page, because a save can clear the repository, and to make changes through the script. "Read access to the result tables", "Run the first scan" (now holding "Resuming a stopped scan"), "The CSV report", and "Remove the tool" (plus archiving the script's copy) are kept. No Civis notebook as the place for API calls, and no `runtime_plan`. | Requested by Rob on November 17, 2026 |
| 17.14.18 | **Citations.** `app/setup.py` now cites README "Install" (steps 8 and 10), "What the install script sets", "Update to a new release" (steps 3 and 5), and "Before you start". `tests/test_readme_citations.py` reads every string in `app/` and fails if a cited section is not a README heading or a cited step is not a numbered step in it, or if a citation leaves its section unquoted. | Requested by Rob on November 17, 2026 |
| 17.14.19 | **TESTING.md section 1** follows the new README: 1.2 check mode, 1.3 labels (rows a, b, c, and e "removed"; new rows f, g, and h), 1.4 both profiles, 1.5 install mode and its result lines, 1.6 Start Deployment, 1.7 sharing, and 1.8 to 1.10 storage and the Setup page. No item is renumbered, and the results template lines up. Items 2.1, 4.3, 4.5, and 4.8 point to the install script instead of a removed section or a page save. | Requested by Rob on November 17, 2026 |

#### Part D: docs

| # | Change | Status |
|---|---|---|
| 17.14.20 | This section, and a note in 17.2 "Considered and rejected". CLAUDE.md: the exception in "Hard rules", the architecture summary (a fourth part, `install/`, run by hand), the resource profiles, the test list, the status, and "Git workflow" checked line by line. | Requested by Rob on November 17, 2026 |

**What the civis 2.10 API spec shows (checked November 17, 2026):**

- `POST /scripts/containers` requires only `requiredResources`, whose definition requires `cpu` and `memory`. `POST /services/` requires nothing.
- `schedule` on a Service (`SchedulingMultiScheduleCreateRequest`) requires both `runtimePlan` and `recurrences`; `runtimePlan` is one of `on_demand`, `specific_times`, and `always_on`.
- civis-python 2.10 sends a method's top-level body arguments under their snake_case names and leaves the keys of a nested dict as given. The live test saved `disk_space` in `required_resources` and `runtimePlan` in `schedule`, so the script sends exactly those forms. `allowedValues` is sent only when Civis already returns allowed values for a parameter (the script sets none).
- A parameter's `type` is one of the spec's names, among them `database`, `string`, `integer`, and `credential_custom`.
- `users.get_me` exists in civis 2.10, and `users.list_me` is its deprecated alias. `databases.list` takes no arguments.

**Implementation choices, for review:**

- **Post or patch.** Required fields and fields with no tested patch field go in the post; every field with a tested patch field goes in the patch. So `scripts.post_containers` sends `name`, `required_resources` (the spec requires it in the post, so it is not sent again in the patch), `docker_image_name`, `docker_image_tag`, and `docker_command`; `scripts.patch_containers` sends `repo_http_uri`, `repo_ref`, `params`, and `arguments`. `services.post` sends `name`, `docker_image_name`, and `docker_image_tag`; `services.patch` sends `git_repo_url`, `git_repo_ref`, `environment_variables`, `schedule`, and `credentials`. The prompt listed the parameters and the Service's variables in the posts; they moved to the patches by the same rule.
- The three variables install sets are `SCANNER_JOB_ID`, `CIVIS_SERVICE_HEALTH_PATH`, and `CIVIS_FRAME_ANCESTORS_REPORT_ONLY` (`false`, as on the live test's Service). An update sets only the first two and keeps every other variable, so a `true` set for troubleshooting is not undone.
- An update sends only the fields that differ, and says "no change" when there are none. It also sets the pinned Docker image tag when it differs, so a release that changes the pinned image needs no page save; this field was not in the helper's tested set.
- `"clear"` is refused in install mode, and the job settings are refused with `INSTALL_SERVICE_ONLY`, so a setting never does nothing silently.
- The script marks a write as attempted before each write call, so after a failed write it never says "Nothing changed."
- A failed job patch leads to archiving the job and installing again, not to an update, because an update keeps `RESULTS_DB` and `RESULTS_SCHEMA`, which such a job does not have.
- In install mode the patch goes to the ID the post returned, with no read in between; the read-back then checks the image, command, and repository.
- `main` returns 0 or 1 and the script exits with it, so a failed run shows as failed in Civis.
- No other file in the repository carries a license header, so the script uses the standard Apache 2.0 notice with the copyright line from NOTICE.
- `MAX_CONCURRENCY` and `REQUEST_BUDGET` are not settings of the script; an update keeps them, and memory follows the job's `MAX_CONCURRENCY`. The Service's resources are not set (Civis's defaults), and the Setup page does not check them.
- `tests/test_app.py`'s check that the Service has no results settings now allows `RESULTS_DATABASE` in README.md and TESTING.md (the script's setting) and checks that no README Service row names a `RESULTS_` field.
- "Before you start" keeps its four items; where Civis shows a credential's ID is marked "(label to confirm)" in the Install table.

#### Not changed

- The scanner and the app: no new Civis call, write, or SQL statement kind. `app/` and `common/` still call only civis 2.7.1 methods.
- The request budget, retries, and timeouts. The Content Security Policy; no inline scripts or styles.
- Legal text and SECURITY.md "By design".

### 17.15 Default tags after Civis moved to 9.2 (November 19, 2026)

Superseded by 17.20 (v0.1.2): only a blank or "latest" tag counts as the default image.

**Why.** In the retest of `v0.1.0-rc11`, a container script made through the API with no image tag was saved on a new tag, and the scanner counted it as pinned. Civis moved its default images after the first live test: datascience-python 9.2.0 (merged November 9, 2026) has Python 3.14.10 and civis-python 2.11.0, and civis-jupyter-python3 5.2.0 (merged November 10, 2026) is built on datascience-python 9.2.0. Both still run Python 3.14 and civis-python v2, so objects on them are affected by the February update. `common/release.CURRENT_DEFAULT_TAGS` held one tag per image (`9.1` and `5.1`), so every object made with no tag since the move was misclassified. Decided by Rob on November 19, 2026. The retest's job and Service move to `v0.1.0-rc12` for the last scan with the GitHub token and the test summary.

#### What the live test showed

Tags, labels, and rule IDs only.

- A container script made through the API with no image tag during the retest (November 19, 2026) shows `civisanalytics/datascience-python` tag `9.2`. Inventory showed Default image "No", its findings were Advisory, and `PY315-PINNED-PACKAGE-INSTALL` (a default-image-only rule) was not reported, although its docker command installs a pinned package.
- A container script made the same way in the first live test (November 5, 2026) shows tag `9.1` and still counts as the default image (Default image "Yes").

#### Part A: the default-tag rule

| # | Change | Status |
|---|---|---|
| 17.15.1 | `common/release.CURRENT_DEFAULT_TAGS` keeps its name, and each value is a tuple of minor tags, oldest first: `civisanalytics/datascience-python` `("9.1", "9.2")` and `civisanalytics/civis-jupyter-python3` `("5.1", "5.2")`. The comment says these are the tags Civis has saved as its default on objects made with no tag: `9.1` and `5.1` on November 5, 2026, and datascience-python `9.2` (Python 3.14.10, civis-python 2.11.0) on November 19, 2026. civis-jupyter-python3 `5.2` (5.2.0, released November 10, 2026 on datascience-python 9.2.0) is listed before it was seen in the live test. A tag stays on the list after Civis moves on, because objects saved on it were made to follow the default. The newest tag is added when Civis changes its default images. Streamlit still has no known tag. | Decided by Rob on November 19, 2026 |
| 17.15.2 | `default_tag_forms(image)` gives every listed tag, then each listed tag's major part, with duplicates removed, in that order (`("9.1", "9.2", "9")`, `("5.1", "5.2", "5")`). It is empty for an image with no listed tags. | Decided by Rob on November 19, 2026 |
| 17.15.3 | New `common/release.is_newer_minor(image, tag)`: True when the stripped tag is exactly two runs of ASCII digits joined by one dot, its major equals the major of a listed tag for that image, and its minor, as an integer, is greater than the largest listed minor in that major. So `9.3` and `9.10` count; `9.2`, `9.0`, `9.2.1`, `9.3.0`, `10.0`, `9.x`, `v9.3`, and `5.3` on datascience-python do not. It is False for an image with no listed tags, and derived, never stored. **Why:** Civis may move its default to a newer minor tag (as it did from 9.1 to 9.2) before a release lists it, and an object made with no tag after that move would be counted as pinned until the next release. A newer major (`10.0`) or a patch tag is not assumed to be a default. | Decided by Rob on November 19, 2026 |
| 17.15.4 | `scanner/inventory/base.is_default_tag(image, tag)`: True for blank or "latest" (unchanged), for a tag in `default_tag_forms(image)`, or when `is_newer_minor(image, tag)`. Its docstring and `classify_image`'s say a newer minor tag counts because Civis may have moved its default to it since this release, and a patch tag or an older minor tag still names a fixed image. The docstrings in `scanner/inventory/custom.py` and `dbt.py` that describe the rule follow. No other scanner change. | Decided by Rob on November 19, 2026 |
| 17.15.5 | Findings' "How to read this page" (`views.default_tag_help`, `findings.html`): each image entry gives its name without `civisanalytics/`, its listed tags, the major, and the tags and major as one list ("9.1, 9.2, or 9"); images are separated by a semicolon. `patch_example` stays the first image's first tag plus ".1" (`9.1.1`), and the new `newer_example` is the first image's major, a dot, and its largest listed minor plus one (`9.3`). The paragraph now names a tag Civis has saved as its default, that tag's major part, and a newer minor tag in the same major, and says an older minor tag is Advisory too. README "Affected and Advisory" lists the same tags as bullets. | Decided by Rob on November 19, 2026 |
| 17.15.6 | Synthetic instance: Python script 116 (the backing script of custom script 309) and dbt script 233 move from `9.1` to `9.2`, and notebook 404 from `5.1` to `5.2`. Python script 114 stays on `9.1`, container script 209 on `9`, notebook 405 on `5`, and every patch-tag object stays as it is. No object is added. | Decided by Rob on November 19, 2026 |
| 17.15.7 | Tests. `tests/test_default_tags.py`: the tag lists (`9.2`, `9.3`, and `9.10` count; `9.2.1`, `9.2.0`, `9.3.0`, `10.0`, `9.x`, `v9.3`, and `9.` are pinned; `5.2` and `5.3` count on a notebook and `5.2.0` is pinned; tags on the wrong image stay pinned), the tuples, `default_tag_forms`, and `is_newer_minor` cases, a monkeypatched list of `("10.2",)` (`10.2`, `10`, and `10.3` count; `9.1`, `9`, and `9.3` do not), a Streamlit Service on `9.3` or `5.3` is pinned, the default-image-only rule on `9.2` and `9.3` (and not on `9.2.1`), a container on `9.2` (and on `9.1`) with a pinned `pip install` that is Affected and gets `PY315-PINNED-PACKAGE-INSTALL`, the synthetic objects on their new tags, and the README text built from `common/release.py`. `tests/test_app.py`: the whole help paragraph, and the help read from a monkeypatched list. | Decided by Rob on November 19, 2026 |

The plain dry run of the synthetic instance, before and after this part:

```
Before: INVENTORY lines: python_script listed=12 kept=10, container_script listed=12 kept=9, custom_script listed=8 kept=6,
        dbt_script listed=4 kept=3, notebook listed=5 kept=4, service listed=5 kept=5, workflow listed=5 kept=5
        RUN ... status=succeeded objects_total=39 objects_scanned=39 api_calls=103 github_tarball_requests=8
        civis_git_reads=2 civis_git_failures=4 notebook_links=4 notebook_link_retries=0 request_timeouts=0
        affected objects 21, advisory objects 4, findings 43
After:  the same INVENTORY lines, the same RUN counts, affected objects 21, advisory objects 4, findings 43
```

The counts do not change because the three moved objects are on a listed tag both before (`9.1`, `5.1`) and after (`9.2`, `5.2`). Affected and advisory objects are counted as in the test summary (`app/summary.scan_counts`).

#### Part B: docs and install script text from the retest

| # | Change | Status |
|---|---|---|
| 17.15.8 | `install/civis_install.py` `next_steps`, install plan, step 3: "Open the app. If it shows Set up results storage, click it." A reused results schema already has its tables, so the button does not show. No README step quotes this line. `tests/test_install_script.py` checks the new words. | Found in the retest, November 2026 |
| 17.15.9 | `next_steps`, update plan, step 2: "On the Service's page in Civis, click Update Deployment, or Start Deployment if the Service is stopped." README "Update to a new release" step 6 says the same. `tests/test_install_script.py` keeps its "Update Deployment" check and adds "Start Deployment if the Service is stopped". | Found in the retest, November 2026 |
| 17.15.10 | Setup line 10 (latest scan) reads the new scanner job's runs. README "Set up results storage and check the setup" step 4, where the Setup page lines are described (no earlier text described line 10), and TESTING 1.10: if the results schema was used by an earlier install, the Overview shows that install's last scan, while line 10 says "No scan has run yet." until the new scanner job's first scan. TESTING 1.10 already expected "review". | Found in the retest, November 2026 |
| 17.15.11 | README "Update to a new release" step 7: while another install of this tool in the organization uses the same repository (for example an old install not yet removed), line 7's Service lookup finds several matches. From `app/setup.py`, line 7 is then "Review", with the reason "<n> Services use this repository, so the app cannot tell which one it is.", the fix "Check the Service by hand against README "What the install script sets", or archive extra copies.", and the small line "Service lookup: several_matches (<n> matches)". (It is "Fail" instead if an environment variable in the app ends in `_PASSWORD`.) | Found in the retest, November 2026 |
| 17.15.12 | TESTING 3.4 and 5.7: press F5 (reload the whole Civis page) before clicking Build test summary, or the frame can show "Cookie expired.". | Found in the retest, November 2026 |
| 17.15.13 | README "Resuming a stopped scan" and TESTING 5.4: the scanner saves its progress every 500 objects or every 10 minutes of the code scan (`scanner/checkpoint.py` `EVERY_OBJECTS` 500 and `EVERY_SECONDS` 600, checked as each object finishes, with the clock starting when the code scan starts), and logs a `CHECKPOINT` line each time. A scan stopped before its first save keeps its label and run ID when resumed, but scans every object again, so `objects_scanned` equals `objects_total`. TESTING 5.4 expects `objects_scanned` lower than `objects_total` only if the canceled run logged a `CHECKPOINT` line, and records whether it did. The README's "skips the objects it already finished" now says "already saved". | Found in the retest, November 2026 |
| 17.15.14 | TESTING 3.3: the Inventory count does not show during the first minutes of listing, and the first stop line can come before it does. | Found in the retest, November 2026 |
| 17.15.15 | README "If progress stops updating": the cookie lasts about 5 to 6 minutes from the whole-page load, and clicks inside the app do not extend it (measured November 18, 2026). Press F5 before changing checklist statuses on Findings: a save after the cookie expires shows "Cookie expired." and the unsaved statuses are lost. | Found in the retest, November 2026 |
| 17.15.16 | GitHub gives every fine-grained token read access to all public repositories, whatever repositories it is limited to. With a token attached, the scan also downloads public repositories that Civis objects use, so those objects are scanned from GitHub. The retest saw this: the scan with the token read public repositories as well as the private test repository. Stated in the README ("Security and privacy" token bullets and "Before you start"), SECURITY.md's token list in "Credentials" (not "By design"), and TESTING "Retest on v0.1.0-rc11" step 6 and 4.8 step 4. "Limit it to the repositories your Civis objects use" stays, because it still limits which private repositories the token can read. | Found in the retest, November 2026 |
| 17.15.17 | TESTING.md for `v0.1.0-rc12`: a first sentence in "Release tag", a new "Default tags on v0.1.0-rc12" list in "Order" (update the retest's job and Service with `GITHUB_CREDENTIAL` `None`, one scan with the token, then the rest of step 6 and item 5.7), and the results template's "Release tag:" line and new "rc12 tags:" line. CLAUDE.md "Git workflow" and "Status". | Requested by Rob on November 19, 2026 |

#### Not changed

- No new Civis call, write, or SQL statement kind in the scanner or the app. `app/` and `common/` still call only civis 2.7.1 methods.
- Streamlit Services: no known tag, so only a blank or "latest" tag counts.
- A patch tag (`9.1.1`, `9.2.1`) or an older minor tag (`9.0`) is still pinned. Civis has not said whether objects saved on a minor or patch tag move to the new image in February; that is the known limit, waiting on Civis support.
- The scanner and Service images (`civisanalytics/datascience-python:9.1.1` and `civisanalytics/civis-services-flask:0.1.0`).
- Legal text and SECURITY.md "By design".

### 17.16 Scanner image moved to datascience-python 9.2.0 (November 19, 2026)

**Why.** The scanner job ran on `civisanalytics/datascience-python:9.1.1`, whose certifi predates the CA bundle (certifi 2026.10.23) that Civis shipped in datascience-python 9.2.0 after the eMudhra certificate authority compromise. The scanner sends the Civis API key over HTTPS on every Civis API call, and a GitHub token when one is attached. So the scanner image moves to 9.2.0 now, as `v0.1.0-rc13`, before `v0.1.0`. The Service image does not change: `civisanalytics/civis-services-flask:0.1.0` is still its newest tag. Decided by Rob on November 19, 2026.

#### Part A: the image move

| # | Change | Status |
|---|---|---|
| 17.16.1 | **Image and package versions.** The scanner job's image is `civisanalytics/datascience-python:9.2.0` (was `9.1.1`): Python 3.14.10 (was 3.14.6), civis 2.11.0 (was 2.10.0), pandas 3.1.1 (was 3.0.5), PyYAML 6.0.3, requests 2.34.2, tenacity 9.2.1 (was 9.1.4), certifi 2026.10.23, and urllib3 2.6.3 (not pinned). `requirements-scanner.txt` names the image and Python version in its header and pins civis, pandas, PyYAML, requests, tenacity, and certifi. `docker/scanner.Dockerfile` names the tag in its comment and pins the digest in `FROM`. README "What the install script sets" gives `9.2.0` for the scanner job's **Tag**, and "Pinned Docker images" gives the new tag, digest, and pushed date. The local `.venv` takes the new pins; its own Python version is unchanged, and the scanner test image is the Python 3.14.10 check. | Decided by Rob on November 19, 2026 |
| 17.16.2 | **What was checked in civis 2.11.0** (from the civis 2.10.0 and 2.11.0 wheels on PyPI, and again in the pulled image): civis/base.py, civis/_retries.py, and civis/resources/_resources.py are byte-identical in 2.10.0 and 2.11.0 (md5 `206617460ad76006e8621894d8de4768`, `0cb77d59391879987ded4bdfc82e7910`, and `325357d7f5f7b499f9be4aadbafb6730`). So `install_request_timeout`'s `open_session` wrapper, the class-level request lock, and `retry_request` are unchanged. The 2.11.0 API spec adds and removes no path. Archive and share PUT body definitions are renumbered, and optional properties are added (`readOnly` on queries and SQL scripts, `existingTableRows` on CASS/NCOA database output, `awsAccountId` on organization summaries, `analysisId` on report and search result summaries). No call the scanner or the install script makes changed. | Decided by Rob on November 19, 2026 |
| 17.16.3 | **civis.io changes.** In 2.11.0, `civis_to_csv`'s `unquoted` argument is deprecated (it has no effect, and v3 removes it; Part B adds a rule for it), and S3 error messages from file transfers no longer carry the response body or the URL's query string. 2.10.1 fixed `file_to_civis` completing a multipart upload after a part failed. The scanner calls none of these. | Decided by Rob on November 19, 2026 |
| 17.16.4 | **tenacity 9.2.1 and pandas 3.1.1.** `tests/test_retries.py` drives `civis_retrying` through civis's own `retry_request` on tenacity 9.2.1, and `tests/test_typed_columns.py` checks the typed result frames rendered with pandas 3.1.1's `to_csv`. Both pass unchanged. | Decided by Rob on November 19, 2026 |
| 17.16.5 | **certifi pin.** `requirements-scanner.txt` pins `certifi==2026.10.23` with a comment: the scanner does not import it, requests uses it for every HTTPS call the scanner makes, and datascience-python 9.2.0 updated it after the eMudhra certificate authority compromise. The scanner test image's build fails if any pinned version differs (`docker/check_image.py`), so the image check confirms the new bundle is there. | Decided by Rob on November 19, 2026 |
| 17.16.6 | **Install script.** `install/civis_install.py` sets `SCANNER_IMAGE = ("civisanalytics/datascience-python", "9.2.0")`, equal to `common/release.pinned_image("scanner")` (a test checks it). Nothing else in the script changes. Update mode already patches `docker_image_tag` when the job's tag differs, so an update from `v0.1.0-rc12` plans and patches `fields=docker_image_tag,repo_ref` on the scanner job and `fields=git_repo_ref` on the Service, and `RESULT scanner_job image_set` passes. | Decided by Rob on November 19, 2026 |
| 17.16.7 | **Setup line 2** compares the job's tag with the pinned tag from `requirements-scanner.txt`, so it now expects `9.2.0`. A job left on `9.1.1` fails line 2 ("Docker Image Tag is not 9.2.0") until it is updated with the install script. | Decided by Rob on November 19, 2026 |
| 17.16.8 | **Digest.** `docker buildx imagetools inspect civisanalytics/datascience-python:9.1.1` gave the README's `sha256:d6903fdcf6b13801417621ad7522c09a16e1d2c01d11eb398f75ad0f73d974ef`, so the method matches how the earlier digests were read. The same command for `9.2.0` gave one linux/amd64 manifest, `sha256:8a5a9fb50b93cdcd5280acf170ca9d7b1bcfdd9c9d50e13decdd1a18ef5b2956` (read November 19, 2026). Docker Hub's `tag_last_pushed` for `9.2.0` is November 9, 2026. The image was pulled by that digest and run with no network: it reported Python 3.14.10, civis 2.11.0, pandas 3.1.1, PyYAML 6.0.3, requests 2.34.2, tenacity 9.2.1, certifi 2026.10.23, and urllib3 2.6.3, the three civis md5 values in 17.16.2, `CMD ["python3"]`, the root user, and no Flask. | Decided by Rob on November 19, 2026 |
| 17.16.9 | **Tests.** `tests/civis_fakes.py`: the made-up scanner job's and Service's image tags come from `release.pinned_image`, so the fakes stand for objects set up as the README says. `tests/test_setup_page.py`: the pinned scanner image is `9.2.0`, the README install table's scanner **Tag** row and the Service's **Image Name** and **Tag** row give the pinned values, and the "Docker Image Tag is not ..." case is built from the pinned tag. `tests/test_install_script.py`: `existing_job` stays a job from an earlier release, on `EARLIER_SCANNER_TAG` (`9.1.1`); the install post expects the pinned tag; the update test's patched fields include `docker_image_tag`; the "nothing to change" job is on the pinned tag; and a new test updates a job set up as the README sets it but on `9.1.1` and an earlier `repo_ref`, with `GITHUB_CREDENTIAL` `None`, and checks `PLAN scanner_job: update fields=docker_image_tag,repo_ref`, `WRITE scanner_job: patched fields=docker_image_tag,repo_ref`, `RESULT scanner_job image_set: pass`, and that only those two fields are patched. `tests/test_deploy.py`: `IMAGES` builds both image strings from `release.pinned_image`, and the scanner requirements name Python 3.14.10. `tests/test_start_guard.py` passes unchanged. Every `9.1.1` that stands for a customer object's patch tag (`tests/test_default_tags.py`, the synthetic instance, the preview, `tests/test_shell_python.py`) stays. | Decided by Rob on November 19, 2026 |
| 17.16.10 | **Docstrings.** The `scanner/ratelimit.py` module, `civis_retrying`, and `install_request_timeout` docstrings, and the module docstrings of `tests/test_request_timeout.py`, `tests/test_retries.py`, and `tests/test_install_script.py`, say civis 2.10 and 2.11, and that civis/base.py, civis/_retries.py, and civis/resources/_resources.py are the same in both. Lines that record what the live test saw on civis 2.10.0 stay as they are. | Decided by Rob on November 19, 2026 |

The plain dry run of the synthetic instance, before and after this part:

```
Before: INVENTORY lines: python_script listed=12 kept=10, container_script listed=12 kept=9, custom_script listed=8 kept=6,
        dbt_script listed=4 kept=3, notebook listed=5 kept=4, service listed=5 kept=5, workflow listed=5 kept=5
        RUN ... status=succeeded objects_total=39 objects_scanned=39 api_calls=103 github_tarball_requests=8
        github_cache_peak_bytes=1026 github_cache_evictions=0 civis_git_reads=2 civis_git_failures=4
        notebook_links=4 notebook_link_retries=0 request_timeouts=0
        affected objects 21, advisory objects 4, findings 43
After:  the same INVENTORY lines, the same RUN counts, affected objects 21, advisory objects 4, findings 43
```

Affected and advisory objects are counted as in the test summary (`app/summary.scan_counts`).

#### Part B: CV3-CIVIS-TO-CSV-UNQUOTED

| # | Change | Status |
|---|---|---|
| 17.16.11 | **The rule.** New `CV3-CIVIS-TO-CSV-UNQUOTED` in `common/rules/civis_v3.yaml`, after `CV3-RUN-TEMPLATE-DEFAULT` (severity high, confidence high, source the civis-python `CHANGELOG.md` on main). civis-python 2.11.0 deprecates the `unquoted` argument of `civis.io.civis_to_csv` (it has no effect) and removes it in v3. The v3-changelog branch does not list it yet; the 2.11.0 changelog and the `civis_to_csv` docstring do. The file's header comment records that the 2.11.0 changelog was read on November 19, 2026. The civis_v3 family has 34 rules. | Decided by Rob on November 19, 2026 |
| 17.16.12 | **The regex fallback** is `civis_to_csv\s*\(.*\bunquoted\s*=`. It names `civis_to_csv`, so `civis_to_multifile_csv(..., unquoted=...)`, which keeps its `unquoted` argument in v3, does not match (its name does not contain `civis_to_csv`). The AST match names `civis.io.civis_to_csv` and a bare `civis_to_csv`. | Decided by Rob on November 19, 2026 |
| 17.16.13 | **Positional count.** `unquoted` is the 11th parameter of `civis_to_csv` in civis 2.10.0 and 2.11.0, so the AST match also fires on 11 or more positional arguments (`or_min_positional: 11`). | Decided by Rob on November 19, 2026 |
| 17.16.14 | **Log.** The log pattern matches the exact civis 2.11.0 warning: "FutureWarning: The keyword argument 'unquoted' of civis.io.civis_to_csv has no effect and is deprecated since civis-python v2.11.0. It will be removed in civis-python v3.0.0 (scheduled for February 2027). Please stop setting 'unquoted'." Before this rule, the catch-all log rule `CV3-LOG-FUTUREWARNING` caught that warning, but only on runs made with civis 2.11; civis 2.10 and earlier print no warning for `unquoted`. Now the specific rule explains the line, and the catch-all does not also fire. | Decided by Rob on November 19, 2026 |
| 17.16.15 | **Tests.** `tests/test_rules.py`: fixtures for `civis.io.civis_to_csv(..., unquoted=True)` (positive) and the same call with `delimiter='\|'` (negative); `from civis.io import civis_to_csv` with `unquoted=False` (positive) and `civis.io.civis_to_multifile_csv('select 1', 'db', unquoted=True)` (negative); 11 positional arguments (positive) and 10 (negative); the exact 2.11.0 warning as a log sample (`test_rule_log_samples` checks that `CV3-LOG-FUTUREWARNING` does not also fire); `civis_to_multifile_csv(..., unquoted=True)` matches no rule in code that parses and in code that does not (the regex fallback); and `civis_to_csv(..., unquoted=True` in code that does not parse still matches the new rule. `tests/test_rule_loader.py` counts 34 civis_v3 rules. `tests/test_self_scan.py` scans only `scanner/`, `common/`, `app/`, and `install/`, so it does not read the fixtures and is unchanged. The synthetic instance and the preview are unchanged. | Decided by Rob on November 19, 2026 |
| 17.16.16 | **Section 7 Confidence cells.** The rows for `CV3-RUN-TEMPLATE-JSONVALUE` and `CV3-CIVIS-TO-CSV-UNQUOTED` now say "High (AST and log), Medium (regex fallback)", which is what `scanner/engine.py` does: every AST match, keyword or positional, takes the rule's own confidence (High), and only the regex fallback is Medium. The JSONValue row said "Medium (positional)" before. This was found while writing rc13, and no code changed. | Decided by Rob on November 19, 2026 |

The plain dry run after this part has the same INVENTORY lines, the same RUN counts, affected objects 21, advisory objects 4, and findings 43, because no synthetic object calls `civis_to_csv`.

#### Not changed

- The Service image: `civisanalytics/civis-services-flask:0.1.0` is still the newest version tag on Docker Hub (its tags are `0.1.0` and `latest`; checked November 19, 2026).
- `common/release.CURRENT_DEFAULT_TAGS`: it lists the tags Civis saves on customer objects, not the scanner's own image.
- Every scanner and app code path. No new Civis call, write, or SQL statement kind. `app/` and `common/` still call only civis 2.7.1 methods.
- The request timeout, the lock, and the retries design (docs/PLAN.md 17.5 and 17.12).
- Legal text and SECURITY.md "By design".

### 17.17 Scan history counts and the support summary (November 20, 2026)

**Why.** After the retest, the install was kept for real use. With 9 scans in the results tables, Scan history returned 502 Bad Gateway on every load, while the other pages loaded. The deployment log had no WORKER TIMEOUT, SIGKILL, or out-of-memory line, so Civis's proxy gave up while the worker was still reading. This is fixed in `v0.1.0-rc14`, before `v0.1.0`, and the same release removes app text that was written for the live test. Decided by Rob on November 20, 2026.

#### Part A: Scan history

| # | Change | Status |
|---|---|---|
| 17.17.1 | **Cause.** `scan()` in `app/pages.py` read the whole objects and findings tables of every completed scan it listed (up to 10, `HISTORY_LIMIT`) with `read_civis_sql`, and the results cache keeps 12 run tables (`MAX_RUN_TABLES`), least recently used dropped first. With 7 or more completed scans, the reads swept past the cache in the same order on every load, so every read missed. That is the known limit in 17.6.24, which in real use after the retest failed on every load with 7 or more completed scans, and Civis's proxy returned 502. | Decided by Rob on November 20, 2026 |
| 17.17.2 | **Two aggregate statements** in `common/schema.py`. `history_impact_sql(schema, run_ids)`: `SELECT run_id, SUM(affected) AS affected_objects, SUM(1 - affected) AS advisory_objects FROM (SELECT run_id, object_id, MAX(CASE WHEN impact = 'affected' THEN 1 ELSE 0 END) AS affected FROM <findings> WHERE run_id IN (<run IDs>) GROUP BY run_id, object_id) AS per_object GROUP BY run_id`. `history_fixed_sql(schema, pairs)`, one part per (older, newer) pair joined with ` UNION ALL `: `SELECT <newer> AS run_id, COUNT(1) AS fixed_pairs FROM (SELECT object_id, rule_id FROM <findings> WHERE run_id = <older> EXCEPT SELECT object_id, rule_id FROM <findings> WHERE run_id = <newer>) AS fixed_<n>`. `<findings>` is `<schema>.findings`, or `findings` when `schema` is None (the local preview's SQLite file). Every run ID goes through `sql.run_id`, and an empty list raises `UnsafeValueError`. An object is affected when any of its findings has impact "affected", and advisory otherwise (as `views._object_impacts`). EXCEPT removes duplicates, which matches rc13's set of (object ID, rule ID) pairs. The statements use `COUNT(1)` and qualify no column with an alias, because the SQL scope check reads `word.word` as a schema name. Both pass `scope_problems` in `tests/test_sql_scope.py` unchanged. | Decided by Rob on November 20, 2026 |
| 17.17.3 | **query_civis.** Each result has at most one row per listed scan (10), far below the 100 preview rows, so `CivisResults.history_counts` sends both reads with `query_civis` (`_small`). No read for no run IDs, and no second read for no pairs. Any error is `ResultsUnavailable("error")`, as for the table reads. `base.history_counts_from_rows` gives every run ID affected and advisory (0 and 0 with no row: a scan with no findings), and fixed for the newer side of each pair, converting text or integers with `int()`. | Decided by Rob on November 20, 2026 |
| 17.17.4 | **Cache.** `CachedResults.history_counts` keys on `("history", run IDs, pairs)`, uses the same per-key load lock as `rows()` (concurrent first loads start one read), counts in `reads`, and keeps at most 4 results (`MAX_HISTORY_COUNTS`), least recently used dropped first. It does not expire: a completed scan's findings never change, and the key changes when a scan completes or `RETENTION_DAYS` removes one. `clear()` drops it; a checklist save does not. | Decided by Rob on November 20, 2026 |
| 17.17.5 | **What the page shows** is unchanged: Affected and Advisory for each completed scan among the newest 10, "Fixed since last run" for each of those with an earlier completed scan among them, "n/a" everywhere else, and the same labels, CSV links, and "Resumed" notes. The 10-scan limit is kept. The page no longer reads the objects table (rc13 counted its rows but never showed the count). `views.finding_pairs` is removed; `views._object_impacts` stays for the Overview. `LocalResults.history_counts` runs the same two statements on the preview's SQLite file under the same state guards as its table reads. Every preview state's Scan history rows were compared before and after the change and are identical. | Decided by Rob on November 20, 2026 |
| 17.17.6 | **Replaces the 17.6.24 known limit.** 17.6.24 and the 17.6 reads table stay as they are, as history. | Decided by Rob on November 20, 2026 |
| 17.17.7 | **Reads per load.** First load: 4 small reads (the catalog check, `scan_runs`, and the two history reads), then none until the list of completed scans changes or the short cache of the check and `scan_runs` expires. Before: two full-table `read_civis_sql` reads per listed completed scan, missed on every load with 7 or more completed scans (18 per load with 9). | Decided by Rob on November 20, 2026 |
| 17.17.8 | **The SQLite fake.** `tests/civis_fakes.RecordingIO` answers the two history reads before its key loop: from a key `affected_objects` or `fixed_pairs` that the SQL contains (exact answers), else by running the SQL on an in-memory SQLite database loaded with the fake's own `<schema>.findings` rows, with values returned as text. So every existing test's /scan load stays realistic without a new key. | Decided by Rob on November 20, 2026 |
| 17.17.9 | **Tests.** `tests/test_read_counts.py`: /scan is `((0, 4), (0, 0))`; 9 completed scans give 0 full and 4 small reads on the first load, none on the second, no objects read, and the fake's exact values on the page (n/a for the oldest scan's Fixed); 11 completed scans send the newest 10 run IDs and 9 pairs, and the oldest shows n/a for all three counts and the 10th for Fixed only. New `tests/test_history_counts.py`: a reference copy of rc13's logic against the two statements on SQLite (no findings, affected and advisory on one object, impact "unknown" and empty, duplicate rows, an empty object ID, a fixed finding, a rule moved to another object, and 200 seeded random cases), the statements' text and scope with 10 run IDs and 9 pairs, refused values and empty lists, `history_counts_from_rows`, `CivisResults.history_counts`'s reads and errors, and the cache (one read for 4 concurrent first loads, no expiry, a new key, the 4-entry limit, `clear()`, and a checklist save). `tests/test_sql_scope.py` checks both statements on a /scan load with two completed scans. `tests/test_app.py`: every preview state's /scan returns 200 and its history rows equal rc13's. | Decided by Rob on November 20, 2026 |
| 17.17.10 | **Known limit, not changed:** the Overview and Scan history count objects by object ID only. Civis numbers notebooks, Services, and workflows apart from scripts, so two objects of different types can share an ID and count as one. Planned for v0.1.1, on both pages at once. | Decided by Rob on November 20, 2026 |

#### Part B: support summary

| # | Change | Status |
|---|---|---|
| 17.17.11 | **Page names.** The Setup page's link "Build test summary" is "Support summary" (same `data-busy`, href, and classes). The summary page's title and h1 are "Support summary", and its screen-reader label is "Support summary text". The subtitle stays. | Decided by Rob on November 20, 2026 |
| 17.17.12 | **Copy messages.** The page's status text "Select the text and copy it, then paste it into your message." is "Select the text and copy it." In `app/static/js/copy-summary.js`, "Copied. Paste it into your message." is "Copied."; "Copy did not work here. Select the text and press Ctrl+C (Cmd+C on a Mac)." stays. | Decided by Rob on November 20, 2026 |
| 17.17.13 | **Summary text.** The first line "Python Migration Scanner test summary" is "Python Migration Scanner support summary". The field `testing_4_8:` is `git_backed_objects:`, with the same lines under it (python_script and workflow). The function `summary.testing_4_8` is `summary.git_backed_objects`; its docstring still points to TESTING.md item 4.8. | Decided by Rob on November 20, 2026 |
| 17.17.14 | **Comments and docs.** Code comments and docstrings in `app/`, `common/`, and `tests/` say "support summary". Test file and function names with `test_summary` stay. README "Set up results storage and check the setup", step 5, names **Support summary**. TESTING.md uses "support summary", **Support summary**, `git_backed_objects`, the heading "5.7 Support summary", and "Support summary (item 5.7):" in the results template; item numbers and the retest history stay. CLAUDE.md says "support summary". | Decided by Rob on November 20, 2026 |
| 17.17.15 | **Earlier sections keep the old names** ("test summary", "Build test summary", `testing_4_8`) as history. | Decided by Rob on November 20, 2026 |
| 17.17.16 | **Search for other text written for the live test.** Templates, every string in `app/` and `common/` that reaches a page, an error page, a Setup line, a JSON answer, or the summary text, and the scripts in `app/static/js/` were searched for "test summary", "live test", "retest", "testing", "TESTING.md", "paste", "your message", "send it with", and text that assumes the reader reports to a tester ("Test every job before February 2027" and code comments not counted). Hits: `app/templates/setup.html` "Build test summary"; `app/templates/summary.html` title and h1 "Test summary", label "Test summary text", and status "Select the text and copy it, then paste it into your message."; `app/static/js/copy-summary.js` "Copied. Paste it into your message."; `app/summary.py` "Python Migration Scanner test summary" and `testing_4_8:`. All are changed above. One more, not changed: the summary page's subtitle, "Counts, fixed labels, and error types only, so you can share it with whoever supports your setup. It holds no names, addresses, code, or log text. Read it before you send it." It stays, as decided. | Decided by Rob on November 20, 2026 |
| 17.17.17 | **Tests.** `tests/test_summary.py`: the first line, the `git_backed_objects` lines and function, and the Setup link text. `tests/test_scripts_js.py`: the `summary_link` text, the Setup page assertion, and `copy-summary.js` under Node (the stand-in page gains `getElementById`, `readyState`, `execCommand`, an element's `value`, `focus()`, and `select()`, and a clipboard that works, rejects, or is missing): "Copied." with a working clipboard or a working fallback copy, the "Copy did not work here..." message otherwise, and the file has no "Paste it into your message". `tests/test_app.py`: the summary page's title, h1, label, and status text, and in every preview state no page's shown text has "test summary" or "into your message", and the summary text starts with "Python Migration Scanner support summary" and has no `testing_4_8`. | Decided by Rob on November 20, 2026 |

### 17.18 Release v0.1.0 (November 20, 2026)

**Why.** `v0.1.0-rc14` passed its live check, and its install was kept for real use. `v0.1.0` releases the same code as `v0.1.0-rc14`, with docs changes only.

| # | Change | Status |
|---|---|---|
| 17.18.1 | **README status line removed.** The "Status: release candidate" line at the top of the README and the blank line after it are gone. | Requested by Rob on November 20, 2026 |
| 17.18.2 | **README "Remove the tool", step 3** drops the five result tables with `DROP TABLE`, then the schema with `DROP SCHEMA` and no `CASCADE`. With `CASCADE`, a schema that also held other objects would lose them; without it, `DROP SCHEMA` refuses, which matches the dedicated-schema guard (17.3). The step number is unchanged. | Decided by Rob on November 20, 2026 |
| 17.18.3 | **SECURITY.md** "Keeping and deleting results" points to README "Remove the tool" instead of saying "drop the schema". | Requested by Rob on November 20, 2026 |
| 17.18.4 | **TESTING.md note.** Both tests are done; the retest's install (its scanner job, Service, and results schema) was kept for real use and moved to `v0.1.0`. The file stays as the record of those tests. | Requested by Rob on November 20, 2026 |
| 17.18.5 | **Releases.** `v0.1.0` and every later release get a GitHub Release with notes (CLAUDE.md "Git workflow"). | Requested by Rob on November 20, 2026 |
| 17.18.6 | **The test organization stays anonymous** (the CLAUDE.md hard rule). | Decided by Rob on November 20, 2026 |
| 17.18.7 | **Not changed:** code, tests, rules, images, the install script, and the legal texts. | Requested by Rob on November 20, 2026 |

### 17.19 v0.1.1 (November 2026)

**Why.** `v0.1.0` is released. v0.1.1 finishes the app before it is announced. Decided by Rob on November 20, 2026. Part A is the first part of v0.1.1.

#### Part A: objects by type and ID

Civis numbers jobs (Python, container, custom, and dbt scripts share one ID series) apart from notebooks, Services, and workflows, so a job and a notebook, Service, or workflow can have the same ID. The code keyed an object by its ID alone in several places, so two such objects were counted as one or mixed up (the 17.17.10 known limit). Decided by Rob on November 20, 2026: an object is identified by its type and its ID everywhere the stored rows allow it.

| # | Change | Status |
|---|---|---|
| 17.19.1 | **Resume.** Both sinks' `finished_object_ids` is `finished_object_keys`: `SELECT DISTINCT object_type, object_id FROM <schema>.objects WHERE run_id = <run ID>` (no `COUNT(*)`, no alias-qualified column), returned as (object type, object ID). `runner.py` skips only inventory items whose (object type, object ID) the run already saved, so a resumed scan no longer skips a notebook whose ID matches a finished script. | Decided by Rob on November 20, 2026 |
| 17.19.2 | **Findings dedupe.** `runner._dedupe_findings` keys on the object type, object ID, rule ID, file, line number, and source, so two findings that differ only in object type are both kept. | Decided by Rob on November 20, 2026 |
| 17.19.3 | **Workflow references.** References are job IDs. `Inventory.by_id()` is replaced by `jobs_by_id()` (job items only, `JOB_TYPES` in `scanner/inventory/base.py`) and `by_key()` ((object type, object ID) for every item). `build_inventory` maps references with `jobs_by_id()`, so a notebook, Service, or workflow with a job's ID never gets that job's workflows. No other scanner code used `by_id()`; tests that looked items up by ID use `tests/fake_civis.items_by_id`, which fails if two items share an ID. | Decided by Rob on November 20, 2026 |
| 17.19.4 | **Archived jobs run by workflows.** The `known` set in `_add_archived_jobs_run_by_workflows` adds only job items' IDs to the script lists' IDs, so a notebook, Service, or workflow with an archived job's ID no longer stops the `jobs.get` for that job. This narrows 17.6.3's implementation choice ("every inventoried item's ID"). | Implementation choice, for review |
| 17.19.5 | **CSV report.** `output.report_csv` groups findings by (object type, object ID), so each object's findings are listed under that object only. | Decided by Rob on November 20, 2026 |
| 17.19.6 | **Overview.** `views._object_impacts` counts affected and advisory objects by (object type, object ID) (`views.object_key`), as do the "By object type" counts and each top issue's object count. `template_findings_text` counts only findings whose object type is `custom_script`. The checklist progress counts the rows the Findings page shows (one per object type, object ID, and rule), each with the status of its (object ID, rule ID); its object count is by type and ID. | Decided by Rob on November 20, 2026 |
| 17.19.7 | **Support summary.** `summary.scan_counts` counts affected and advisory objects by (object type, object ID), the same as the Overview. Found in the search for other places. | Implementation choice, for review |
| 17.19.8 | **Scan history.** `history_impact_sql` groups by run ID, object type, and object ID: `SELECT run_id, SUM(affected) AS affected_objects, SUM(1 - affected) AS advisory_objects FROM (SELECT run_id, object_type, object_id, MAX(CASE WHEN impact = 'affected' THEN 1 ELSE 0 END) AS affected FROM <findings> WHERE run_id IN (<run IDs>) GROUP BY run_id, object_type, object_id) AS per_object GROUP BY run_id`. `history_fixed_sql` compares (object type, object ID, rule ID): `SELECT <newer> AS run_id, COUNT(1) AS fixed_pairs FROM (SELECT object_type, object_id, rule_id FROM <findings> WHERE run_id = <older> EXCEPT SELECT object_type, object_id, rule_id FROM <findings> WHERE run_id = <newer>) AS fixed_<n>`. Otherwise as 17.17.2: `COUNT(1)`, no `COUNT(*)`, no alias-qualified column, every run ID through `sql.run_id`, and the result column names unchanged. | Decided by Rob on November 20, 2026 |
| 17.19.9 | **Inventory.** Each row's findings count is for its own (object type, object ID). `views.template_info` looks up the backing script in `views.backing_scripts(objects)`, the scan's objects whose type is in `BACKING_TYPES` (all jobs), so a notebook, Service, or workflow with the backing script's ID is never used. Findings uses the same lookup. | Decided by Rob on November 20, 2026 |
| 17.19.10 | **Findings.** One row per (object type, object ID, rule ID). The form keeps its field names `s:<object ID>:<rule ID>` and `o:<object ID>:<rule ID>`, and `checklist_changes` is unchanged, so a save writes the same rows as before. When two rows share an object ID and a rule ID, only the first in the page's sort order (name, object ID, rule ID, then object type) has the status control; the other shows its status as text with the note "This object has the same ID as another object of a different type, so they share one checklist status." The page never sends two fields with the same name. | Decided by Rob on November 20, 2026 |
| 17.19.11 | **Owners filter.** `views.owners` lists the owners of objects that have findings, by (object type, object ID). | Decided by Rob on November 20, 2026 |
| 17.19.12 | **Names.** `finished_object_keys`, `Inventory.jobs_by_id` and `by_key`, `JOB_TYPES` (with `SCRIPT_TYPES` in `scanner/inventory/__init__.py` now the same tuple), `views.object_key`, `views.backing_scripts`, `views.SHARED_STATUS_NOTE`, and the object type as the last sort key on Findings. | Implementation choice, for review |
| 17.19.13 | **Known limit, not planned:** the checklist stays keyed by object ID and rule ID. `checklist_status` has no `object_type` column, and adding one needs ALTER TABLE, which the tool's SQL scope does not allow (`tests/test_sql_scope.py`). Two objects with the same ID and the same rule therefore share one checklist status, and the Findings page says so on the second row (17.19.10). The scanner's new "open" rows and its `existing` pairs, and the retention cleanup of older checklist rows, stay keyed the same way. | Decided by Rob on November 20, 2026 |
| 17.19.14 | **Replaces the 17.17.10 known limit and narrows 17.6.2:** there is one inventory item per object type and object ID, not per object ID. 17.6.2 and 17.17.10 stay as they are, as history. | Decided by Rob on November 20, 2026 |
| 17.19.15 | **Tests.** New `tests/test_shared_ids.py` adds made-up notebooks to a copy of the synthetic instance (the instance file is unchanged and still has no shared IDs): one with Python script 101's ID (workflow 604 runs job 101) and one with archived job 105's ID. Both objects get their own `objects` row and findings, the workflow is on the script only, the CSV lists each object's findings under it, a scan stopped after the script was saved and then resumed scans the notebook and not the script again, the archived job is still read, and the dedupe keeps findings that differ only in type. New `tests/test_shared_ids_app.py`: a Python script and a notebook with the same ID, one affected and one advisory, on the same rule, give one affected and one advisory object and two objects for that rule on the Overview, equal Scan history counts from both statements on SQLite and the reference, each object's own findings count on Inventory, the job as the backing script, both owners, and the support summary counts; on the preview with an added notebook, Findings shows two rows, one status control, the note on the other row, no field name twice, and a save writes one checklist row. `tests/test_history_counts.py`'s reference logic uses the object type, with named cases for shared IDs and random object types. The plain dry run's INVENTORY and RUN lines and CSV, and every preview state's status codes and shown text, are the same as before. | Implementation choice, for review |

#### Part B: return to the same page after F5

Civis's proxy cookie for the app expires a few minutes after the whole Civis page loads. After that, the progress pages show the stop line, and a click on any app link shows Civis's "Cookie expired." page in the frame. Only a reload of the whole Civis page (F5) fixes it, and F5 always opens the app on the Overview, so the user loses the page they were on.

| # | Change | Status |
|---|---|---|
| 17.19.16 | **Cause.** The proxy cookie lasts a few minutes from the whole-page load (17.9), and only F5 renews it. Civis then loads the app's frame at the Service's root, which is the Overview. | Decided by Rob on November 20, 2026 |
| 17.19.17 | **No reload button.** The app has no button that reloads the Civis page from inside the frame: Civis may not let the frame navigate the top page, the app has no reliable way to know its own Service page address, and a Civis address that changes only after "#" does not reload the page. Instead, the app remembers the page in the browser and goes back to it when Civis loads the Overview fresh after F5. | Decided by Rob on November 20, 2026 |
| 17.19.18 | **The script.** New `app/static/js/return-page.js`, loaded on every page from `base.html` (deferred, from the app itself, no inline script; the CSP is unchanged). It uses one `localStorage` entry on the app's own origin, key `pmsc-return-page`, value JSON `{"path": <path and query>, "saved": <milliseconds>}`. Every read and write is inside try/catch; when storage is missing, throws, or holds a value that does not parse, the script does nothing and the app behaves as v0.1.0 does. | Decided by Rob on November 20, 2026 |
| 17.19.19 | **Remembered pages.** The Overview, Scan history, Inventory, Findings, Setup, and the support summary, as GET pages. The script tag gives their paths from `url_for` in `data-return-overview` (the Overview) and `data-return-pages` (the others, separated by spaces), so nothing assumes the app is served at "/". Never a POST, a download, `/api/...`, or `/healthz`. | Decided by Rob on November 20, 2026 |
| 17.19.20 | **Saving.** Each remembered page saves its own path and query when it loads. A plain left click on a same-origin link to a remembered page (same tab, no modifier key, not a download, not a hash link) saves the link's path and query, so a click that lands on "Cookie expired." still has its target saved. A GET form sent to a remembered page (the Findings and Inventory filters, and the support summary's run choice) saves its target with the fields it sends. A saved value is at most 2,000 characters. | Decided by Rob on November 20, 2026 |
| 17.19.21 | **Saving, details.** The 2,000 characters are the stored JSON text. A longer value is not saved, and the entry is removed, so F5 opens the Overview rather than an earlier page. Nothing is saved while a form has unsaved changes (`data-dirty="true"`, the Findings checklist), because the browser asks before leaving and the viewer may stay; `busy.js` skips its cue the same way. A form's target is its action's path plus the form's fields (and the submit button's name and value, if it has a name), encoded as a browser encodes a GET form. | Implementation choice, for review |
| 17.19.22 | **Going back.** Only on a load of the Overview's own path, and only when `document.referrer` is empty or not on the app's origin (Civis loaded the frame; the app sends `Referrer-Policy: same-origin`, so a click inside the app always has an app referrer). If the saved entry is at most 30 minutes old, its path is one of the remembered pages other than the Overview, and it is a relative path on the app's origin (it starts with the app's root, has no scheme, no "//" at the start, and no backslash), `location.replace` goes to it. Otherwise the Overview stays. Query values are kept as saved. The Overview's own query, if Civis adds one, does not matter. A load reached through the in-app Overview link, the brand link, or a redirect after a POST never goes back. | Decided by Rob on November 20, 2026 |
| 17.19.23 | **Going back, details.** The app's root is the Overview's path (with a "/" added at the end if it has none). A path with whitespace or a control character is refused too, because a browser drops tabs and newlines from a URL, which could turn "/", a tab, "/host" into "//host". The path is also parsed against the page's address, and must keep the app's origin and come back unchanged. An entry saved in the future, or whose time is not a number, is refused. A referrer that does not parse counts as not on the app's origin. When the script goes back, it does not save the Overview first; the page it opens saves itself. When it stays, the Overview saves itself. | Implementation choice, for review |
| 17.19.24 | **The stop line** in `status-requests.js` becomes: "Progress stopped updating because the Civis session for this page expired. To see the latest progress, reload the whole Civis page with the browser's reload button (F5 on Windows). The app opens on this page again. Reloading only this frame does not help." `status-requests.js`, `run-scan.js`, and `scan-status.js` still use no browser storage. | Decided by Rob on November 20, 2026 |
| 17.19.25 | **Tests** (`tests/test_scripts_js.py`). The stand-in page gains `localStorage` (working, throwing, or missing, with a count of every use), `document.referrer`, `location.search`, a recording `location.replace`, and form fields for `FormData`. Each remembered page saves itself (with and without a query); a page that is not remembered saves nothing; a link click (including a click inside the link) and a GET form save their target; a new-tab, modified, middle-button, prevented, download, hash, `/api/...`, `/healthz`, or other-site link and a POST form save nothing; nothing is saved while the checklist has unsaved changes; a target over 2,000 characters is not kept; on the Overview with an empty or Civis referrer, with or without its own query, and a 5-minute-old entry for Findings with a query, `location.replace` is called once with exactly that path and query; a click that landed on "Cookie expired." is returned to; an entry exactly 30 minutes old still counts; nothing happens with an app referrer, an entry 31 minutes old or in the future, an entry for the Overview, `/api/scan-status`, `/download/1`, `/healthz`, or `/findings/save`, an absolute URL, `javascript:`, "//host/x", a backslash, a tab, a hash, a value over 2,000 characters, a missing or wrong-typed field, or JSON that does not parse; storage that throws or is missing does nothing and throws nothing; a page other than the Overview never navigates; the paths come from the script tag (an app served below "/"); without the script tag the script does nothing; and the script has one key, one `setItem`, no `sessionStorage`, and no HTML writes. The status-requests tests also check that `localStorage` is never used, in every storage mode. `tests/test_app.py`: every page (and the error pages) loads `return-page.js` once with the remembered paths, the paths follow the app root, the CSP is the same as in v0.1.0, and `Referrer-Policy` is `same-origin`. | Decided by Rob on November 20, 2026 |
| 17.19.26 | **Docs.** README "Run the first scan", the "If progress stops updating" paragraph: after F5, the app opens on the page you were on in the last 30 minutes, including the page clicked when "Cookie expired." showed, or the Overview if the browser does not let the app keep that note. SECURITY.md "Web app protections" (outside "By design"): the browser storage entry. CLAUDE.md "App flow" and the testing notes. TESTING.md is the record of the two live tests and keeps the old stop line where it quotes it. | Implementation choice, for review |
| 17.19.27 | **To check live after the update:** storage in Civis's frame, and the referrer Civis gives the frame. If the browser blocks storage in a cross-site frame, or Civis's referrer is on the app's origin, F5 opens the Overview, as in v0.1.0. | Decided by Rob on November 20, 2026 |

#### Part C: long names

A long object name with no spaces (common in real use: underscores, no spaces) made the Findings and Inventory tables far wider than the window, so on a desktop the Status column and its control were off to the right. Phone width gets no new layout (decided by Rob: no one is expected to use the app on a phone); tables keep scrolling inside their box there.

| # | Change | Status |
|---|---|---|
| 17.19.28 | **Cause.** Checked in the planning conversation with the v0.1.0 local preview and long made-up names (a 90-character object name with underscores and no spaces, a 33-character owner name, a 78-character file location) in headless Chromium: no page scrolled sideways as a whole at 390, 800, 1000, or 1280 px, but the Findings table was 1,894 px wide and the Inventory table 1,747 px at every window width, because the Object (or Name) column took the whole name's width. At 1280 px the Findings box was 1,138 px wide, so Impact, Confidence, How to fix, and Status were off to the right. Letting table cells wrap anywhere brought Inventory to its box's width at 1280 and 1000 px; Findings stayed wider, because `.findings-table` had `min-width: 1000px` and `.locations` had `white-space: nowrap`. | Decided by Rob on November 20, 2026 |
| 17.19.29 | **The CSS change** (`app/static/css/app.css` only, no template change and no inline style). In the Findings table and the Inventory table, cells may break long words anywhere (`overflow-wrap: anywhere`): names, owners, workflows, template and backing script text, images, and file locations. `.findings-table`'s `min-width: 1000px` and `.locations`' `white-space: nowrap` are removed. The column headers of those two tables wrap between words. The Object and Name columns have `min-width: 10em`, so a long name breaks into lines instead of a column a few characters wide. Short values stay on one line (`white-space: nowrap`): Impact and Confidence on Findings; Type, Default image, Last run, Findings, and Scan status on Inventory (the template line and the scan note under them still wrap). Badges were already `nowrap`. The Status control is one select, which never breaks; the shared-status note (17.19.10) and the "By <user>, <time>" line under it wrap like other text. | Decided by Rob on November 20, 2026 |
| 17.19.30 | **CSS details.** The Inventory table has no class, so its rules use `section[aria-label="Inventory"]`, and the short columns are chosen with `nth-child`; `tests/test_app.py` checks both tables' column order, so a column change fails a test. Rule IDs keep normal wrapping (they break only after a hyphen). "How to fix" has `min-width: 12em`: without it, at 1100 px with long names, the column shrank to 95 px. The Overview and Scan history tables hold no names, owners, workflows, or files (only counts, rule IDs, and run labels), so they keep `nowrap` and are unchanged. | Implementation choice, for review |
| 17.19.31 | **Target.** In the `long-names` state and the default state: at window widths 1280 and 1100 px, the Findings and Inventory tables fit their box (no sideways scroll inside the box) and the Status control is fully visible; no page scrolls sideways as a whole at 390, 800, 1100, or 1280 px; at 390 px tables may still scroll inside their box. | Decided by Rob on November 20, 2026 |
| 17.19.32 | **The `long-names` preview state** (`app/backends/local_backend.py`, `python -m app.local --state long-names`): the same data as the default state, with every object name replaced by a made-up 90-character name with underscores and no spaces (it starts with the object type and ID, so names stay distinct), every owner name by a made-up 33-character name, every workflow name by a made-up 60-character name, and every finding's file by a made-up 78-character path. Only made-up text. Checklist user names are unchanged. | Decided by Rob on November 20, 2026 |
| 17.19.33 | **Measurements** (November 20, 2026), headless Microsoft Edge 157 (Chromium) through the DevTools protocol, with the window width set by device metrics and a 15 px scrollbar (so the page is 15 px narrower than the window), on the local preview in both states, for the Overview, Scan history, Inventory, Findings (default and `status=all`), Setup, and the support summary. Numbers are `.table-wrap` clientWidth / scrollWidth. **Before (v0.1.0 CSS):** default state, Findings 1,023/1,225 at 1100 and 1,138/1,225 at 1280 (Status hidden at both), Inventory 1,023/1,023 and 1,138/1,138; `long-names`, Findings 1,023/1,964 and 1,138/1,964, Inventory 1,023/1,993 and 1,138/1,993 (Status hidden). **After, both states the same:** Findings 1,023/1,023 at 1100 and 1,138/1,138 at 1280, Status fully visible; Inventory 1,023/1,023 and 1,138/1,138. At 800 px, Findings 723/796 (833 with `status=all`) and Inventory 723/839 scroll inside their box; at 390 px, Findings 329/796 and Inventory 329/839. The document's scrollWidth equals the page width (375, 785, 1,085, 1,265) on every page at every width in both states, before and after. Column widths at 1100 px in `long-names`: Findings 214, 183, 166, 84, 95, 172, 110; Inventory 193, 125, 87, 95, 91, 99, 77, 126, 131. Not changed by this part: the Overview's "By object type" table scrolls inside its box by 41 px at 1100 px (659/700), the same as in v0.1.0. | Implementation choice, for review |
| 17.19.34 | **Tests** (`tests/test_app.py`): the CSS rules are present, the 1000 px minimum and the locations' `nowrap` are gone, badges stay `nowrap`, and no new rule touches the status select; both tables' column order matches the `nth-child` rules, in the default and `long-names` states; `long-names` renders every page with status 200, with 90-character names, 33-character owners, 60-character workflow names, and 78-character files, and the same counts as the default state; `long_names_row` keeps other columns, does not change its input, keeps workflows JSON that does not parse, and leaves other tables alone. The existing tests run in the new state: no "cancelled" in shown text and no live-test text (every state), Scan history's counts (every state), and every table and its `.sr-only` text inside a `.table-wrap` (`long-names` added to the list). The contrast test reads only the CSS and is unchanged. | Implementation choice, for review |
| 17.19.35 | **Docs.** CLAUDE.md "Local app preview" lists `long-names`, and the `tests/test_app.py` note names the new checks. `app/local.py`'s help text lists the state. TESTING.md is unchanged. | Decided by Rob on November 20, 2026 |

#### Part D: partly scanned reasons

In real use without a GitHub token, most custom scripts and most container scripts were partly scanned. The `objects` table stores each object's `scan_note`, but the support summary gave only counts by status, so an admin could not share why objects were partly scanned without sharing note text. Decided by Rob on November 20, 2026.

| # | Change | Status |
|---|---|---|
| 17.19.36 | **Cause.** Read from the code: the likely main reason is the no-token note. A custom script whose template runs a git-backed container script gets the template's docker command checked but not its repository, as a git-backed container script does, and is marked partial with `github.NO_TOKEN`. | Decided by Rob on November 20, 2026 |
| 17.19.37 | **The module.** New `common/coverage_reasons.py` (Python 3.12 and 3.14, no import from `scanner/` or `app/`): `REASONS`, an ordered tuple of `Reason(label, fragments)`, `LABELS`, and `reasons_for(note)`. Each label is lower case letters, digits, and underscores, and each fragment is fixed text from the scanner's notes, never a variable part (a count, a run or deployment ID, an HTTP status, or an exception class name). | Decided by Rob on November 20, 2026 |
| 17.19.38 | **The labels, in order.** Repository code and GitHub: `no_github_token`, `own_file_through_civis_only`, `civis_git_read_failed`, `git_tag_read_at_branch`, `github_not_found`, `github_token_rejected`, `github_forbidden`, `github_rate_limited`, `github_request_failed`, `github_archive_unreadable`, `github_archive_not_saved`, `repo_not_on_github`, `repo_address_unreadable`, `repo_path_file_not_found`, `repo_file_cap`, `repo_large_files_skipped`, `repo_too_large`, `repo_no_python_files`, `service_no_git_repo`, `dbt_no_git_repo`. Custom scripts: `custom_no_template_id`, `template_unreadable`, `template_backing_unreadable`, `template_backing_not_python`. Workflows: `workflow_saved_definition`, `workflow_definition_invalid_yaml`, `workflow_definition_unexpected_structure`. Notebooks: `notebook_no_link`, `notebook_link_failed`, `notebook_download_failed`. Logs: `run_log_unreadable`, `run_log_too_long`, `deployment_log_unreadable`, `deployment_log_too_long`, `only_log_checked`. Text rules: `parse_fallback`. The kind of Civis error (`describe_error`) and an unexpected error: `object_unreadable` (HTTP 401 or 403, fixed "cannot read" text), `object_not_found` (HTTP 404), `api_error` (any other status), `read_failed` (no status), `unexpected_error`. | Implementation choice, for review |
| 17.19.39 | **Changes from the suggested list.** Added `git_tag_read_at_branch` (a git reference that is a tag, read at the branch's newest commit), `workflow_definition_invalid_yaml` and `workflow_definition_unexpected_structure` (the two parse errors, in place of one `workflow_definition_unreadable`), and `unexpected_error` (scanner/runner.py). Left out `workflow_dynamic_tasks`: that note goes only to the `coverage` table, never to `scan_note`. The other coverage-only notes (the users list, a list that failed, "Runs job N, which could not be read.", "Not scanned.", and "Not fully scanned.") are left out the same way. | Implementation choice, for review |
| 17.19.40 | **Matching.** `reasons_for(note)` gives the labels whose fragment the note contains, in `REASONS` order; `["other"]` when the note is not empty and matches none; `[]` when it is empty. A note joined from several parts gets each part's label, and a note cut at 1,000 characters (`MAX_NOTE_CHARS`) still matches its leading parts. A note that says what could not be read (a run or deployment log, a template or its backing script, a notebook link) also gets the error kind from `describe_error`; a note from an object's own detail call gets only the error kind. | Implementation choice, for review |
| 17.19.41 | **The summary.** `app/summary.py` adds two sections right after `objects_by_type`, from the same objects rows: `  partly_scanned_reasons:` and `  not_scanned_reasons:`, each followed by lines `    <object_type> <label>: <count>`, one per object type and label with a count above 0, object types in `OBJECT_TYPES` order then "other", labels in `REASONS` order then "other". A section with no lines says ` none` after the colon. A count is the number of objects of that type and status whose note has that reason, so an object with two reasons counts under both. Objects with status "pending" count as not scanned, as `scan_counts` does. Every value goes through the allow list (`_label` against the object types and `summary.REASON_LABELS`, `_n` for counts). The note text never reaches the summary. | Decided by Rob on November 20, 2026 |
| 17.19.42 | **Stored scans.** The labels are worked out from notes already stored, so the summary works on every stored scan, with no scanner change and no new scan. | Decided by Rob on November 20, 2026 |
| 17.19.43 | **Tests.** New `tests/test_coverage_reasons.py`: every note the scanner can store, built from the scanner's own constants and functions with made-up values (counts, run ID, deployment ID, statuses 401, 403, 404, 500, and none, an exception class), maps to its expected labels and never to "other", and every label is reached; a note joined from several parts maps to each part's label; a note over 1,000 characters cut as the scanner cuts it maps its leading parts; an unknown note maps to `["other"]`, an empty one to `[]`; every label matches `^[a-z0-9_]+$` and is unique; the module imports nothing from `scanner/` or `app/`; a custom script on a git-backed container template without a token is partial with `no_github_token`; and the dry runs (with and without a token) and the preview store no note that maps to "other". It runs on both Python versions. `tests/test_summary.py`: the two sections with made-up rows (several types, two reasons in one note, an unknown note, pending objects, a scanned object with a note, an empty note), their order, " none", and no marker text; the marker test checks the new sections. | Implementation choice, for review |
| 17.19.44 | **Docs.** README "Before you start" (the list of what the scanner does not read without a token, and what a token adds) names custom scripts whose template runs a git-backed container script; README "Set up results storage and check the setup", step 5, says the summary counts partly scanned and not scanned objects by fixed reason. TESTING.md item 5.7, CLAUDE.md "App flow" and "Testing commands". | Implementation choice, for review |

#### Part E: labels and version

Rob read the four Civis web interface labels the README marked "(label to confirm)" on November 20, 2026.

| # | Change | Status |
|---|---|---|
| 17.19.45 | **Sharing a credential** ("Before you start", the GitHub token item): or share it with the Robot user (on the credential's page, click the three dots at the top right, then **Share**). | Decided by Rob on November 20, 2026 |
| 17.19.46 | **New Python script** ("Install", step 2): From the **Code** menu, under **Scripts**, click **Python**. | Decided by Rob on November 20, 2026 |
| 17.19.47 | **A credential's ID** ("Install" settings table, `RESULTS_CREDENTIAL`): open **Admin**, then **Credentials**: the ID is the first column of the list. | Decided by Rob on November 20, 2026 |
| 17.19.48 | **Sharing the job and the Service** ("Install", step 8): click the three dots at the top right, then **Share**. | Decided by Rob on November 20, 2026 |
| 17.19.49 | **README introduction.** The sentence about "(label to confirm)" is removed; the sentence before it stays. No README step number changed, so no app citation changed. | Decided by Rob on November 20, 2026 |
| 17.19.50 | **TESTING.md item 1.3.** One line under the table: "Confirmed after the retest (November 20, 2026): d, f, g, and h match the README." The table stays as written. | Decided by Rob on November 20, 2026 |
| 17.19.51 | **Version.** `common/version.py` `__version__` is `0.1.1`. A scan stopped on 0.1.0 is not resumed by 0.1.1 (the version check in `common/resume.decide`). The first build is tagged `v0.1.1-rc1` and goes on the kept install with update mode. | Decided by Rob on November 20, 2026 |
| 17.19.52 | **Custom scripts on templates the scanning user cannot read.** README "Run the first scan", the "Custom scripts and templates" paragraph, says what happens when the user the scan runs as cannot read a template's backing script (Civis answers HTTP 404), for example when the template is public and Civis or another organization owns the backing script: the scan checks each custom script's code preview (the code it runs, with its arguments filled in), and marks it partial with default image and impact unknown, because the image is set on the backing script. If the organization owns the backing script, sharing it with the Robot user lets the next scan read it. A live check of `v0.1.1-rc1` found that most partly scanned custom scripts came from public templates whose backing scripts returned HTTP 404. No code change: each object's note and the support summary's `template_backing_unreadable` label already tell these apart. | Decided by Rob on November 20, 2026 |
| 17.19.53 | **Release.** `v0.1.1` releases the code of `v0.1.1-rc1` (48a2853) with the docs in 17.19.52. No setting, parameter, environment variable, or table changed, and `install/` is unchanged since `v0.1.0`. | Decided by Rob on November 20, 2026 |

### 17.20 v0.1.2 (December 2026)

**Why.** Decided by Rob on December 10 and 15, 2026. Civis Support answered in December 2026: an object created with no image tag gets the newest tag available at creation and stays pinned to it; an object pinned to a patch tag stays on it; and existing objects saved on 9.1, 9.2, 5.1, or 5.2 keep running their current image after the February update, with no change made by Civis. Civis's help article "Public Civis Docker Images" says each image release creates or updates a major, minor, and patch tag, and the images' changelogs start a new major version for a backwards-incompatible change such as a new Python version, so the February images are expected to be new majors. Civis has not said which tags they will use. Civis Support also said public script templates do not use datascience-python or civis-jupyter-python3: Civis maintains them with proprietary code and images that are not public. Their backing scripts answer HTTP 404 to customer users, so their custom scripts showed "Image unknown". Two live checks passed on December 15, 2026 on v0.1.1 (Part C).

#### Part A: only blank and "latest" count as the default image

| # | Change | Status |
|---|---|---|
| 17.20.1 | **The rule.** `scanner/inventory/base.is_default_tag(image, tag)` is True only when the tag is None, blank after stripping, or "latest". `classify_image` keeps its known-image check, so a tag on an image that is not a known Civis default image changes nothing, and a Streamlit Service counts only with a blank or "latest" tag, as before. Decision 1.4 is restored; 17.8 Part C and 17.15 are superseded. Every numbered tag (major, minor, or patch, such as `9`, `9.2`, or `9.2.0`) is Advisory. The tag inside an image name (`datascience-python:9.1`) is still split off as before, then follows the same rule. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.2 | **Removed names.** `common/release.py`: `CURRENT_DEFAULT_TAGS`, `default_tag_forms`, `is_newer_minor`, `major_tag`, and `_MINOR_TAG` (used only by them). `app/views.py`: `default_tag_help` and `_or_list` (and its now unused `re` and `common.release` imports). `app/pages.py` no longer passes `tag_help`. Uses removed or rewritten: the import in `scanner/inventory/base.py`, the docstrings in `scanner/inventory/dbt.py` and `custom.py`, `findings.html`, `tests/test_default_tags.py`, and two tests in `tests/test_app.py`. No `install/` file changed, and no install-script test compared a constant with a removed name. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.3 | **Findings, "How to read this page".** Fixed text, no values from code: Affected in February: the object follows Civis's default image (a blank or "latest" tag). Advisory: a numbered, pinned, or custom image, or a public template, whose code and image Civis maintains. Image unknown: for example when the scan could not read the backing script of a template that is not public. The tag paragraph says only blank or "latest" counts, Civis saves the newest tag such as 9.2 on an object made with no tag, Civis Support confirmed that 9.1, 9.2, 5.1, 5.2, and patch tags keep their image, and a major tag is Advisory because Civis's image policy starts a new major version for a new Python version. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.4 | **Overview.** The Affected tile's note is "Have findings and follow Civis's default image (blank or "latest" tag)". The Inventory "Default image" column and its filter labels are unchanged. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.5 | **dbt (rule 13.5, unchanged).** A dbt script, and a custom script whose backing script is a dbt script, is inventoried only on a blank or "latest" tag; on any numbered tag it is not Python with language "dbt", shown on the Overview as "dbt on a custom or pinned image". Synthetic dbt script 233 (on 9.2) moves from inventoried to not Python. The dbt `INVENTORY` line does not change (`not_python=0`): that field counts the list-row checks only, and a dbt script's tag is checked after its detail call, so the API call count does not change either. The coverage count shows it (`dbt: 2`). | Decided by Rob on December 10 and 15, 2026 |
| 17.20.6 | **`default_image_only`.** `PY315-PINNED-PACKAGE-INSTALL` keeps it, so it now applies only on blank and "latest". Its YAML names no tag, so it did not change. In a dry run it matches objects 106, 231, 306, and 501; before v0.1.2 it also matched 209 (on 9), 233 (on 9.2), and 405 (on 5). | Decided by Rob on December 10 and 15, 2026 |
| 17.20.7 | **Synthetic objects on numbered tags.** 114 (9.1), 209 (9), 404 (5.2), and 405 (5) are Advisory. 116 (9.2) is template 36's backing script and is not listed itself; custom scripts 309 and 311 (archived, run by workflow 601) run on it and are Advisory. 233 (dbt, 9.2) is not Python. Their names still say "current default tag" or "major default tag": they are made-up names and were not changed. | Implementation choice, for review |
| 17.20.8 | **Tests.** `tests/test_default_tags.py` is rewritten: None, blank, spaces, and "latest" count for every image; 9.1, 9.2, 9, 9.3, 9.10, 9.1.1, 9.2.0, 9.0, 10, 10.0, 5, 5.1, 5.2, 5.3, and 5.2.1 and look-alike tags do not, through each object type's inventory code; tags on other images and Streamlit; the tag inside the image name; `default_image_only` (a container on 9.2 with a pinned `pip install` gets no `PY315-PINNED-PACKAGE-INSTALL` finding, one on a blank tag does); the synthetic objects; the preview; a dry run's `PY315-PINNED-PACKAGE-INSTALL` objects; and README "Affected and Advisory". The tests of the removed functions and the monkeypatched tag list are gone. Counts in `test_app`, `test_inventory`, `test_output_and_runs`, `test_resume`, and `test_shared_ids` changed with 233, and `test_app` checks the new help text and tile. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.9 | **README in the first commit.** README "Affected and Advisory" (17.20.21) is in the same commit as the rule, because its new test needs it and the old text named the removed tag list. | Implementation choice, for review |

#### Part B: custom scripts on public templates

| # | Change | Status |
|---|---|---|
| 17.20.10 | **The `public` field.** `TemplateCache._load` keeps the `public` field of `templates.get_scripts` (the civis 2.11 spec types it as a boolean, "If the template is public or not") with the cached result; `TemplateCache.is_public(template_id)` reads it. A template is public only when the field `is True`: a missing field, None, or a string is not. No Civis call is added. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.11 | **The public path.** In `custom_item`, only when the template was read, is public, and its backing script could not be read (the note that starts with `BACKING_UNREADABLE`, "The template's backing script could not be read."), the custom script is Advisory, `uses_default_image` False, with no image name or tag, partial, and `scan_note` `PUBLIC_TEMPLATE_NOTE`: "The template is public. Civis maintains its code and image, which are not available to customers. Scanned the code preview instead." The note has no HTTP status and no Civis text. Every other path is unchanged: a template that could not be read, a public template whose backing script is readable (classified by it), a backing script that is not a Python, container, or dbt script, and a template that is not public whose backing script could not be read (impact unknown). The archived custom script a workflow runs goes through the same code and the scan's one `TemplateCache`. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.12 | **The reason.** `common/coverage_reasons.py` adds `public_template` (fragment "The template is public. Civis maintains its code and image") right after `template_backing_unreadable`. `app/summary.py` takes its labels from that module, so `partly_scanned_reasons` counts it with no other change. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.13 | **Synthetic objects.** Template 37, "Example public template", `public` true, backing container script 998, which is not in the instance (like template 32's 999). Custom script 312, "Example custom script from a public template", built like 302, with a code preview that has one finding (`CV3-RENAME-USERS-LIST-ME`). The made-up archived custom script in `tests/test_inventory.py` that used ID 312 now uses 313. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.14 | **Tests.** `tests/test_inventory.py`: synthetic 312 (Advisory, not the default image, partial, the exact note, no status), a readable backing script, a template that is not public (False, None, "true", 1, missing), a backing script that is not Python and a template that cannot be read, the workflow's archived custom script on template 37, and one `templates.get_scripts` call per template. `tests/test_coverage_reasons.py`: the note maps to `public_template` only, is reached from `custom_item` for every error status, and sits right after `template_backing_unreadable`; the dry runs and the preview store no note that maps to "other". `tests/test_app.py`: the preview's Inventory, Findings, and support summary show 312 as Advisory and partly scanned, with template 37 and `custom_script public_template: 1`. | Decided by Rob on December 10 and 15, 2026 |

#### Part C: docs, the direct run, and the report

| # | Change | Status |
|---|---|---|
| 17.20.15 | **Live check: Run on the job's page.** On December 15, 2026, on v0.1.1, signed in as the Robot user, **Run** on the scanner job's page started a scan with no dialog and no unsaved-changes warning. The scan succeeded, and afterward Setup lines 1 to 5 passed (6 and 7 review, 8 to 10 pass, as before). | Decided by Rob on December 10 and 15, 2026 |
| 17.20.16 | **Live check: the report.** On December 15, 2026, on v0.1.1, **Publish** on the Service's page created a report, shared it with the default group, and started the stopped deployment. After the report's sharing was changed, the app opened with **View Report**, live progress kept updating for 15 minutes with no reload and no stop line, and a click on Findings after that loaded with no "Cookie expired." page. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.17 | **README "Who the job runs as".** Adds the December 15 check. The last bullet: start scans with **Run scan** in the app, or with **Run** on the scanner job's page while signed in as the Robot user; change nothing on the page and leave without saving; never **Run With Your Credentials**; do not schedule the job from its page. "Do not save the scanner job's page in Civis." and "Do not schedule the scanner job." stay in "Install". No other README sentence said not to start the job from its page. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.18 | **README "Open the app through a report".** A new section before "Set up results storage and check the setup", with four steps (Publish, share the report like the Service, View Report, Start Deployment), and a new "Install" step 11 that points to it. "If progress stops updating" now says it applies to the preview pane, and "Run the first scan" step 1 offers the report. No other step number changed, so app citations stay valid. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.19 | **Sharing the report.** SECURITY.md "Who can see the results" (outside "By design") says a report published for the Service is shared separately and must be shared with Civis admins only. README "Setup guidance for admins" has the same sentence. | Implementation choice, for review |
| 17.20.20 | **TESTING.md.** A new last section, "Checks for v0.1.2 (December 15, 2026, on v0.1.1)", records both checks as PASS, with no counts, IDs, or names. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.21 | **README "Affected and Advisory"** states the blank or `latest` rule, Civis Support's December 2026 answers, the help article "Public Civis Docker Images", and that a blank tag counts as Affected because Docker reads it as `latest`. **README "Custom scripts and templates"** says what happens on a public template and on one that is not public. | Decided by Rob on December 10 and 15, 2026 |
| 17.20.22 | **Version.** `common/version.py` `__version__` is `0.1.2`. A scan stopped on 0.1.1 is not resumed by 0.1.2 (the version check in `common/resume.decide`). | Decided by Rob on December 10 and 15, 2026 |
| 17.20.23 | **Release.** `v0.1.2` releases the code of `v0.1.2-rc1` (96092d4) with release docs only. On December 15, 2026, update mode moved the kept install to `v0.1.2-rc1` and changed only the scanner job's `repo_ref` and the Service's `git_repo_ref`. One scan on `v0.1.2-rc1` succeeded (TESTING.md "v0.1.2-rc1 on the kept install (December 15, 2026)"). No setting, parameter, environment variable, or table changed, and `install/` is unchanged since `v0.1.0`. | Decided by Rob on December 15, 2026 |

#### Dry run

`python -m scanner --dry-run` on the synthetic instance (with the synthetic GitHub token):

| | Before v0.1.2 | After Part A | After Part B |
|---|---|---|---|
| `INVENTORY type=custom_script` | `listed=8 kept=6` | `listed=8 kept=6` | `listed=9 kept=7` |
| `INVENTORY type=dbt_script` | `listed=4 kept=3 ... not_python=0` | the same | the same |
| `objects_total` | 39 | 38 | 39 |
| `api_calls` | 103 | 103 | 106 |
| Objects: affected, advisory, unknown | 28, 8, 3 | 21, 14, 3 | 21, 15, 3 |
| Findings: affected, advisory, unknown | 31, 11, 1 | 25, 13, 1 | 25, 14, 1 |

Part B adds three calls: `scripts.get_custom` for 312, `templates.get_scripts` for 37, and `scripts.get_containers` for 998 (answered 404).

#### What to expect on the first scan on v0.1.2

The first scan on v0.1.2 can move objects between Affected, Advisory, and Image unknown with no fix made: objects on numbered tags move from Affected to Advisory, and custom scripts on public templates move from Image unknown to Advisory. Scan history's "Fixed since last run" counts once the `PY315-PINNED-PACKAGE-INSTALL` findings on numbered tags and the findings on dbt scripts on numbered tags, which v0.1.2 no longer reports.

### 17.21 v0.1.3 (December 2026)

**Why.** Decided by Rob on December 18, 2026. A report-only code review on December 18, 2026 (no repository change) found one high and one medium finding, both reproduced with made-up data. They are fixed here. Its eight low findings are not part of v0.1.3 and are kept as a list in the planning notes.

| # | Change | Status |
|---|---|---|
| 17.21.1 | **Unquoted number tags.** A workflow definition is YAML, so a task's `docker_image_tag: 9.2` or `9` without quotes is a float or an int. `is_default_tag` and `normalize_image` called `.strip()` on it, the `AttributeError` left `workflow_item`, and every scan ended `FATAL error=AttributeError step=inventory_workflows`. `scanner/inventory/base.as_text` turns an image name or tag that is not text into text; `normalize_image` and `is_default_tag` call it, and `classify_image` accepts any value. A number tag is a numbered tag, so the task is Advisory. YAML reads `9.10` as the number 9.1; it is Advisory either way. A tag such as `9.2.0` is text in YAML and did not fail. | Decided by Rob on December 18, 2026 |
| 17.21.2 | **One workflow never stops the scan.** `scanner/inventory/workflows.parse_definition` catches any error from `yaml.safe_load` (a YAML error, a value PyYAML cannot build such as the date `2021-02-30`, which raises `ValueError`, or `RecursionError` from deep nesting) and gives the fixed note `INVALID_YAML`. It also catches any error while reading the tasks (`_read_tasks`; for example a list or a map as an action, which raises `TypeError`) and gives `UNEXPECTED_STRUCTURE`. Both notes are the texts used before, so `common/coverage_reasons.py` does not change. Nothing read from that definition is kept: no job or workflow references, no inline tasks. The workflow is not scanned with the note, as a definition that is not valid YAML was before, and the scan goes on. Errors outside `parse_definition` (the Civis calls) are unchanged. | Decided by Rob on December 18, 2026 |
| 17.21.3 | **Parser warnings.** `ast.parse` on scanned code with an invalid escape sequence (such as `"\d"` in a string with no raw prefix) made Python print `<unknown>:N: SyntaxWarning: "\d" is an invalid escape sequence. ...` to stderr, the run log, quoting those characters, outside `scanner/scan_log.py`. `scanner/__main__._quiet_parser_warnings`, called first in `_configure_logging` (live and dry runs), ignores `SyntaxWarning` and `DeprecationWarning` for the whole run, before any worker thread starts. A `warnings.catch_warnings()` block around each parse was not used, because it is not safe across threads. | Decided by Rob on December 18, 2026 |
| 17.21.4 | **Tests.** `tests/test_default_tags.py`: tags that are not text (9.2, 9, 9.1, 5, 5.2, 10, 10.0, True) are numbered tags, an image name that is not text is read as text, and a workflow whose two inline tasks are on an unquoted `9.2`, `9`, `5.2`, `10`, or `9.10` is Advisory. `tests/test_inventory.py`: a date PyYAML cannot build, nesting too deep, and a list or a map as an action each give their note and keep nothing read before the error; unquoted number tags are read; and an odd definition marks only its workflow not scanned. `tests/test_fatal.py`: a dry run with three odd workflows succeeds with no FATAL line, the one on `9.2` is scanned and Advisory, and the other two are not scanned with their notes. `tests/test_security.py`: in a subprocess, code with `"\d"` scanned as Python, as a notebook cell, and in `python3 -c` shell text, in the main thread and a worker thread, prints a `SyntaxWarning` without `_configure_logging` and nothing to stderr with it. Each new test fails on v0.1.2. | Decided by Rob on December 18, 2026 |
| 17.21.5 | **Version.** `common/version.py` `__version__` is `0.1.3`. A scan stopped on 0.1.2 is not resumed by 0.1.3 (the version check in `common/resume.decide`). No setting, parameter, environment variable, table, page, or `install/` file changes. A dry run gives the same counts as v0.1.2 (`objects_total=39`, `api_calls=106`). | Decided by Rob on December 18, 2026 |
| 17.21.6 | **Release.** `v0.1.3` releases the code of `v0.1.3-rc1` (16ddd89) with release docs only. On December 21, 2026, update mode moved the kept install from `v0.1.2` to `v0.1.3-rc1` and changed only the scanner job's `repo_ref` and the Service's `git_repo_ref`. One scan on `v0.1.3-rc1` succeeded, and its run log had no `SyntaxWarning` line (TESTING.md "v0.1.3-rc1 on the kept install (December 21, 2026)"). No setting, parameter, environment variable, or table changed, and `install/` is unchanged since `v0.1.0`. | Decided by Rob on December 21, 2026 |
