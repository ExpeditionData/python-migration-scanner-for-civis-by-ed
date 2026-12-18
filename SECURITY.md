# Security and privacy

This page is for Civis Platform customers deciding whether to run
Python Migration Scanner for Civis Platform by Expedition Data in their own
Civis environment. It explains what the tool reads, what it stores, where data
goes, and how to set it up safely.

**By design, this tool:**

- Reads Civis objects and does not modify them. The web app starts runs of the scanner job you created.
  - Code: every Civis API call goes through [scanner/ratelimit.py](scanner/ratelimit.py) (scanner) or [app/backends/civis_backend.py](app/backends/civis_backend.py) (web app). Test: `test_civis_writes_are_limited_to_the_scanner_job_and_the_results_schema` in [tests/test_security.py](tests/test_security.py) lists every write call in the code.
- Writes only to the schema you specify and to its own job run outputs
  - Code: [scanner/output.py](scanner/output.py) (result tables and the CSV run output) and the checklist save in [app/backends/civis_backend.py](app/backends/civis_backend.py). Tests: the same test, and `test_no_code_runs_grant_statements` in [tests/test_security.py](tests/test_security.py).
- Makes network calls only to the Civis API, to Civis file storage through the time-limited links the Civis API provides (to download notebook files), and, if you provide a token, to GitHub
  - Code: the host allow lists in [scanner/retrieval/http.py](scanner/retrieval/http.py). Tests: `test_only_safe_http_sends_http_requests_and_only_to_the_allowed_hosts` in [tests/test_security.py](tests/test_security.py), and the host tests in [tests/test_retrieval.py](tests/test_retrieval.py).
- Sends no telemetry and no data to Expedition Data LLC
  - Tests: the same network test, and `test_every_page_has_the_logo_link_and_only_local_sources` in [tests/test_app.py](tests/test_app.py) (the only Expedition Data addresses are two links a viewer can click).
- Reports object IDs, rule IDs, file names, and line numbers, not code contents
  - Code: the `findings` table in [common/schema.py](common/schema.py) and the scanner's log in [scanner/scan_log.py](scanner/scan_log.py). Tests: `test_code_and_notebook_output_text_never_reach_findings` and `test_log_with_password_and_email_leaves_no_trace` in [tests/test_security.py](tests/test_security.py), and `test_no_log_or_code_text_in_results` in [tests/test_retrieval.py](tests/test_retrieval.py).

These statements describe intended behavior. The full source code is available for your review. See [LICENSE](LICENSE) for the warranty disclaimer.

## Where the tool runs and what it contacts

The tool has two parts, and both are designed to run inside your Civis
environment:

- **The scanner** runs as a Civis container script.
- **The web app** runs as a Civis Service.

An admin creates and updates both with the install script, run by hand as a
Civis Python script (see "The install script" below).

By design, the tool sends no data to Expedition Data LLC or to any other third
party. It has no telemetry, no usage tracking, and no external logging.

Its outbound calls are designed to be reads from:

1. **The Civis API**, to list objects and read their settings, code, and run logs.
2. **Civis file storage**, to download notebook files through the time-limited
   links the Civis API provides.
3. **Your own GitHub repositories**, to read the rest of each git-backed
   object's repository. This happens only if you attach a GitHub token.

For git-backed Python scripts and workflows, the Civis API also returns the
file set in Civis. Civis reads that file from the repository itself, so the
tool does not contact GitHub for those files, and it needs no token for them
([scanner/retrieval/civis_git.py](scanner/retrieval/civis_git.py)). The file
is handled like other code: in memory only
(`test_git_files_read_through_civis_never_reach_any_output` in
[tests/test_security.py](tests/test_security.py)).

The web app also shows two links to the Expedition Data website. They open only
when a viewer clicks them, and they send no referrer.

By design, the tool writes to two places, both inside Civis:

- **The schema you name**, where it saves its result tables. If the schema
  does not exist, the web app creates it, and its five tables, when an admin
  clicks **Set up results storage**.
- **The scanner job's own run outputs**, where it saves a CSV copy of the report.

The web app starts runs of the scanner job you created, through the Civis API.

Both parts run on pinned Civis Docker images and are designed to install
nothing at run time, so they do not contact PyPI or any other package index
while they run ([start_service.sh](start_service.sh) and
[tests/test_deploy.py](tests/test_deploy.py)).

## What the tool reads and changes

**Reads:**

- Python scripts, container scripts, custom scripts, notebooks, Services, and
  workflows that the scanning user can see.
- Their code, settings, and the most recent run log.
- The scanner job's own run. When a scan starts and the newest scan in the
  result tables stopped partway, the scanner reads that scan's last run of
  the scanner job (`scripts.get_containers_runs`) and keeps only its state and
  end time, to decide whether to resume it (docs/USER_GUIDE.md, "Resuming
  a stopped scan").

**Changes:** the tool is designed to be read-only on every Civis object. It
does not edit, archive, share, or delete your scripts, notebooks, Services, or
workflows. The only job it runs is the scanner job you created, when someone
clicks **Run scan** in the web app.

**Writes:** the tool is designed to write only these:

- the results schema you name, and the five tables it creates in it
- rows in those five tables
- runs of the scanner job, started from the web app
- the CSV run output attached to each scanner run

Resuming a stopped scan adds no write: the scanner decides by itself, and the
web app starts the scanner job the same way as for any scan, without changing
the job's parameters.

The web app is designed to start a run only when the job's repository,
command, and image are this tool's. The web app and the scanner are designed
to refuse a results schema that holds any other table or view.

It is designed not to create, edit, share, archive, or delete any other Civis
object, including the scanner job's settings and the Service. Every SQL
statement it sends is designed to be one of `CREATE SCHEMA IF NOT EXISTS`,
`CREATE TABLE IF NOT EXISTS`, `SELECT`, `INSERT`, or `DELETE` (the last only
for `RETENTION_DAYS`), naming only the results schema, or reading
`pg_catalog.pg_namespace`, `pg_catalog.pg_tables`, and `pg_catalog.pg_views`
to check that the schema and its tables exist and that it holds nothing else (`test_app_statements_stay_in_the_results_schema` and
`test_scanner_sink_statements_stay_in_the_results_schema` in
[tests/test_sql_scope.py](tests/test_sql_scope.py)).

**Sees:** what the Civis user the scan runs as can see, and no more. We
recommend running it as your Robot user.

## The install script

The install script ([install/civis_install.py](install/civis_install.py)) is
the one exception to the read-only rule above. It is not part of the scanner
or the web app. An admin reads it, sets its values, and runs it by hand as a
Civis Python script, once to install and once per update, the same way they
would follow setup steps by hand. The scanner and the web app are designed
never to import it (`test_scanner_app_and_common_never_import_the_install_script`
in [tests/test_install_boundary.py](tests/test_install_boundary.py)), and stay
read-only as described above.

What it is designed to do:

- **Create the two objects.** In install mode, it creates the scanner job and
  the Service.
- **Change only listed fields.** In update mode, it changes only the fields
  the README lists under "What the install script sets", on the two objects
  whose IDs the admin gives. It keeps the scanner job's `RESULTS_DB` and
  `RESULTS_SCHEMA` exactly as they are and checks them after the update.
- **Nothing else.** It does not delete, archive, or share anything, and does
  not start a scanner run or a Service deployment.

How it is built so it cannot touch anything else in your Civis:

- **Four write calls.** Its only write calls are `scripts.post_containers`,
  `scripts.patch_containers`, `services.post`, and `services.patch`. Every
  other call is a read: the running user, the results credential, the
  database lookup, the GitHub credential's type, and the two objects. It
  sends no SQL, calls nothing in `civis.io`, reads no table, file, run log, or
  other script, and does not read a credential's secret
  (`test_only_the_four_write_calls_and_the_listed_reads`,
  `test_the_script_names_only_the_listed_calls`, and
  `test_the_source_sends_no_sql_and_never_names_civis_io` in
  [tests/test_install_script.py](tests/test_install_script.py)).
- **Identity checks before a change.** A change goes only to an object that
  passed the identity check in the same run, read fresh right before the
  change. The scanner job must be owned by the running user, use the
  `civisanalytics/datascience-python` image, and have exactly this tool's
  command. The Service must be owned by the running user, use the
  `civisanalytics/civis-services-flask` image, and either use this
  repository or have a `SCANNER_JOB_ID` equal to the scanner job's ID. In
  install mode, a change goes only to an object the same run just created
  (`test_every_patch_goes_to_a_checked_or_just_created_object`).
- **Stops before any write.** Every check runs before the first write. A
  failed check stops the script, names the check with a fixed label, and
  says "Nothing changed."
  (`test_a_failed_check_stops_before_any_write_and_says_nothing_changed`).
- **Prints no content.** It prints only pass or fail, field names, fixed
  labels, and error types. The IDs of the objects it creates print on one
  line that starts with `KEEP IN CIVIS:`
  (`test_no_printed_line_holds_a_marker_or_a_message`).

## What Civis records when the tool runs

Civis creates records for any use of its API, including this tool's. They are
new records; the tool is designed not to change existing objects.

- **Query records.** Civis saves each SQL statement the tool sends (result
  table reads and writes, the checklist save, and the setup and Setup page
  checks) as a hidden query record owned by the Civis user it runs as.
- **Import records.** Each table write adds hidden import records and files.
- **Scanner runs.** Each scan adds a run on the scanner job, with the CSV file
  attached to it.

## Sensitive content in code, logs, and notebooks

Code, run logs, and notebook outputs often contain passwords, API keys, and
personal data about donors, members, or voters. The tool is designed to treat
all of it as sensitive.

- **Memory only.** By design, this content is processed in memory. Code
  checked out from git goes into a temporary folder that only the scanner's
  user can open, and the scanner deletes the folder when the scan ends,
  including when the scan fails ([scanner/retrieval/tempdir.py](scanner/retrieval/tempdir.py)).
- **Locations only.** For each finding, the tool records the object ID, the
  rule ID, the file name, and the line number. It does not record the code on
  that line, the log text, or the notebook output.
- **Not in outputs.** The tool is designed so that no text from your code,
  logs, or notebooks is written to the result tables, the CSV report, the
  scanner's own log, or error messages ([tests/test_security.py](tests/test_security.py)).
- **Errors.** When a file cannot be parsed, the tool logs the object ID and the
  type of error, such as `SyntaxError`, not the text that failed.
- **The scanner's own log.** It is designed to contain only progress counts,
  object IDs, rule IDs, and error types. The scanner writes it only through
  [scanner/scan_log.py](scanner/scan_log.py), which accepts no free text.

## Credentials

- **Civis API key.** Civis provides the scanner job and the Service with an API
  key automatically. The tool is designed not to print, log, or store it. As a
  second layer, every log line passes through a filter
  ([common/redact.py](common/redact.py)) that removes:
  - the API key
  - attached credential passwords
  - GitHub tokens
  - common secret patterns, such as `password=`, bearer tokens, credentials
    inside URLs, and signed URL parameters
- **GitHub token (optional).** The normal setup has no token. Without one, the
  tool reads the file set in Civis for each git-backed Python script and
  workflow through the Civis API, as described above, and does not read the
  rest of the repository. Git-backed container scripts, Services, and dbt
  scripts are marked for manual review: "partial" if their most recent run log
  was read, "not scanned" if not. A token lets the tool read the whole
  repository from GitHub. If you add one:
  - Use a **fine-grained** GitHub token, not a classic token.
  - Give it **read-only "Contents"** permission and no other permissions.
  - Limit it to **only the repositories** your Civis objects use. This limits
    which private repositories it can read. GitHub gives every fine-grained
    token read access to all public repositories, whatever repositories it is
    limited to, so with a token attached the scan also downloads public
    repositories that your Civis objects use, and those objects are scanned
    from GitHub.
  - Set an **expiration date**.
  - Store it as a Civis Custom credential and set its ID in the install
    script, which checks its type and attaches it to the **scanner job only**.
    Never attach it to the Service. The web app does not need it and does not
    read it (`test_app_never_reads_a_github_token` in
    [tests/test_security.py](tests/test_security.py)).
- **Database credential.** The scanner writes results with the Civis database
  credential you choose in its Database parameter, and the web app reads the
  same choice from the scanner job and uses it to read results. The tool is
  designed not to print, log, or store it.

## Who can see the results

The results list the names, owners, and links of every object the scanning user
can see, including private objects. Treat them as internal and confidential.

- **Use a dedicated schema.** Write results to a schema used only for this tool.
- **Who owns the schema.** When the web app creates the results schema, or a
  database admin creates it with `AUTHORIZATION`, the database user behind the
  scanner job's `RESULTS_DB` credential owns it. Other database users have no
  access by default, apart from superusers, so admins read results through the
  app. To query the tables directly, use that credential, or ask a database
  admin to grant read access.
- **The tool does not change permissions.** It does not run `GRANT` statements
  (`test_no_code_runs_grant_statements` in
  [tests/test_security.py](tests/test_security.py)). You decide who can read
  the schema.
- **Share the web app with Civis admins only.** Anyone who can open the app sees
  everything the scanning user can see. The app's landing page says this too.
  A report published for the Service (with **Publish** on the Service's page)
  is shared separately from the Service, so share it with Civis admins only
  too.
- **Share the scanner job with Civis admins only.** Each scan saves the full
  report as a CSV file on the job's run, so anyone who can read the job can
  download it.
- **Downloading results is your choice.** The app's "Download CSV" button saves
  the full report to the viewer's computer. At that point the data is outside
  Civis, under your organization's own policies. Whether admins use the button
  is your admin team's choice.

## Keeping and deleting results

- **Default: keep everything.** Every scan adds new rows, tagged with a run ID,
  so you can track progress across rescans. By default, no rows are deleted.
- **Automatic deletion.** Set the scanner job's `RETENTION_DAYS` parameter to a
  number of days, and each scan deletes older runs from all five result tables
  ([common/retention.py](common/retention.py)).
  - The most recent run is not deleted.
  - Checklist history is kept where it matters: an old checklist row is deleted
    only if a newer row exists for the same object and rule, so the status your
    team set is kept.
- **Manual deletion.** To delete one run yourself, run these statements in the
  schema you chose. Replace `results_schema` and `<run_id>`, and run them in this
  order:

```sql
DELETE FROM results_schema.findings WHERE run_id IN ('<run_id>');
DELETE FROM results_schema.coverage WHERE run_id IN ('<run_id>');
DELETE FROM results_schema.objects WHERE run_id IN ('<run_id>');
DELETE FROM results_schema.checklist_status USING results_schema.checklist_status AS newer
  WHERE results_schema.checklist_status.run_id IN ('<run_id>')
  AND newer.object_id = results_schema.checklist_status.object_id
  AND newer.rule_id = results_schema.checklist_status.rule_id
  AND newer.changed_at > results_schema.checklist_status.changed_at;
DELETE FROM results_schema.scan_runs WHERE run_id IN ('<run_id>');
```

  To remove everything, follow [README](README.md#remove-the-tool) "Remove the
  tool".

## Web app protections

These are described in [app/security.py](app/security.py) and tested in
[tests/test_security.py](tests/test_security.py) and
[tests/test_app.py](tests/test_app.py).

- **Displaying names safely.** Object names, user names, and file paths come
  from Civis and can contain anything, including HTML or script.
  - Every page is designed to escape them, so they show as plain text.
  - JSON sent to the browser escapes `<`, `>`, `&`, and `'`.
  - Links are allowed only if they start with `https://` or `http://`.
- **Content Security Policy.** The app is designed to load scripts, styles, and
  fonts only from itself:
  - It has no inline script or style, and no content delivery network (CDN).
  - Every front-end file is bundled with the app, so it works on locked-down
    networks.
  - Responses also send `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
- **Framing.** Civis Platform shows Services inside a frame on
  `platform.civisanalytics.com`. The app is designed to allow framing only by
  itself and by that address, so other websites cannot embed it. You can change the list with
  the `CIVIS_FRAME_ANCESTORS` setting.
  - **Troubleshooting aid.** By default, the app is designed to enforce the
    rule. If the app does not show inside Civis, you can set
    `CIVIS_FRAME_ANCESTORS_REPORT_ONLY` to `true`. The browser then reports a
    wrong framing rule as a console warning instead of showing a blank page.
    Every other protection on this list stays on, and no report is sent
    anywhere. Set it back to `false` (or remove it) once the app shows
    correctly inside Civis. While it is on, other websites could embed the app.
- **Request forgery protection.** Every form submission needs a token tied to
  the viewer's Civis user ID, and the app is designed to refuse requests from
  other websites. The app sets no cookies of its own.
- **Browser storage.** The app keeps one entry in the browser's local storage
  for the app's own address: the path and query of the last app page and when
  it was saved. A query can hold filter values the viewer chose, such as an
  owner name. The entry is designed to be used only to return to that page
  after the whole Civis page is reloaded, not to be sent anywhere, and to be
  replaced by the next page. Code: [app/static/js/return-page.js](app/static/js/return-page.js).
  Tests: the `return-page.js` tests in [tests/test_scripts_js.py](tests/test_scripts_js.py).
- **Debug mode is off.** The app is designed to refuse to start if Flask debug
  mode is turned on.
- **Local preview uses made-up data.** The developer preview
  (`python -m app.local`) is designed to read made-up dry-run files, listen
  only on the developer's own computer, and refuse to start if a Civis API key
  is set.
- **Who is viewing.** The app identifies the viewer from the headers Civis adds
  to each request. It is designed to record that user name only on checklist
  changes.
- **Safe database writes.** Every value written to the database is designed to
  be checked and escaped, including the viewer's user name. Schema and table
  names are checked against a strict pattern before use.

## Software supply chain

- **Pinned images.** The scanner and the app run on exact, pinned Civis public
  Docker images. The README lists each image's tag and digest, so you can
  confirm the image has not changed.
- **No installs at run time.** Neither part is designed to download packages
  while it runs.
- **Secret scanning.** Our practice is to check every commit to this repository
  for secrets, both automatically (gitleaks or detect-secrets) and by review.
- **Synthetic test data.** Our practice is to use made-up data only in unit
  tests and to keep customer object names, user names, code, and results out
  of the repository.

## How we build and test it

- **No customer data in development.** Our practice is not to run the scanner
  or the app against a customer's Civis environment from a developer's
  computer, and not to call a customer's Civis API from outside Civis.
- **Live testing inside Civis.** Our practice is to do live testing only by
  running the scanner job and the Service inside a customer's own Civis
  environment, with that customer's agreement.
- **No customer results when we help.** Our practice is not to read customer
  scan results, run logs, or code during development, or when we help with a
  problem. If we need information to look into a problem, we ask for counts or
  error messages with customer details removed.

## Limits

- **Access.** The scanner sees only what the Civis user the scan runs as can
  see. Objects that user can list but cannot read are recorded in the coverage
  table as "not scanned," with the reason. Objects that user cannot see at all
  are not scanned and do not appear in the results.
- **Platform security.** The security of Civis Platform itself, including its
  authentication, storage, and network, is the responsibility of Civis
  Analytics and your organization.
- **Disclaimer.** See the disclaimer at the top of the [README](README.md). The
  app and every report show the same text, from
  [common/disclaimer.py](common/disclaimer.py).

## Reporting a security issue

Please report security issues privately through GitHub's private vulnerability
reporting: on this repository's page, open the **Security** tab and choose
**Report a vulnerability**. Do not open a public GitHub issue. Reports go
privately to Expedition Data LLC.
