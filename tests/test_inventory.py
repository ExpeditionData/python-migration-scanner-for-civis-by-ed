"""Inventory tests against a synthetic Civis instance (tests/fixtures/civis_api/synthetic_instance.json)."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from common.models import Impact, ObjectType, ScanStatus, WorkflowRef
from scanner.inventory import build_inventory
from scanner.inventory.base import classify_image, normalize_image, schedule_summary
from scanner.inventory.users import USERS_ACTIVE_NOTE, USERS_NONE_NOTE, load_users, scanning_user
from scanner.inventory.workflows import INVALID_YAML, SAVED_COPY_NOTE, UNEXPECTED_STRUCTURE, parse_definition
from scanner.retrieval.civis_git import TAG_READ_AT_BRANCH, CivisGitFiles
from tests.fake_civis import FIXTURES, FakeAPIError, FakeClient, items_by_id


# A scan on this day with the default 400-day LOOKBACK_DAYS, as the runner passes it (docs/PLAN.md 17.6).
SCAN_START = datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc)
CUTOFF = SCAN_START - timedelta(days=400)


@pytest.fixture(scope="module")
def built():
    client = FakeClient.from_fixture("synthetic_instance.json")
    return client, build_inventory(client, cutoff=CUTOFF)


def obj(built, object_id):
    _, inventory = built
    return items_by_id(inventory)[object_id].obj


def item(built, object_id):
    _, inventory = built
    return items_by_id(inventory)[object_id]


def test_inventoried_ids_by_type(built):
    _, inventory = built
    ids = {}
    for it in inventory.items:
        ids.setdefault(it.obj.object_type, set()).add(it.obj.object_id)
    assert ids == {
        ObjectType.PYTHON_SCRIPT: {101, 102, 105, 106, 107, 108, 109, 110, 111, 112, 114},
        ObjectType.CONTAINER_SCRIPT: {201, 202, 203, 204, 205, 206, 208, 209, 212},
        ObjectType.CUSTOM_SCRIPT: {301, 302, 304, 306, 309, 311, 312},  # 311 is archived, run by 601.
        ObjectType.DBT_SCRIPT: {231},  # 233 is saved on 9.2, a numbered tag, so it is not Python (PLAN 17.20).
        ObjectType.NOTEBOOK: {401, 403, 404, 405},
        ObjectType.SERVICE: {501, 502, 503},
        ObjectType.WORKFLOW: {601, 603, 605, 606},
    }


def test_counts_cover_archived_and_non_python(built):
    _, inventory = built
    c = inventory.counts
    assert c[ObjectType.PYTHON_SCRIPT].found == 11
    assert not hasattr(c[ObjectType.PYTHON_SCRIPT], "hidden_skipped")  # Hidden objects are not counted (PLAN 17.5).
    assert c[ObjectType.PYTHON_SCRIPT].archived_included == 1
    assert c[ObjectType.CUSTOM_SCRIPT].not_python == {"sql": 1, "dbt": 1}
    assert c[ObjectType.NOTEBOOK].not_python == {"r": 1}
    assert c[ObjectType.SERVICE].not_python == {"r": 2}
    assert c[ObjectType.PYTHON_SCRIPT].not_python == {}
    assert c[ObjectType.DBT_SCRIPT].not_python == {"dbt": 2}  # The pinned dbt script and 233 on 9.2.
    assert c[ObjectType.WORKFLOW].found == 5


def test_archived_jobs_are_skipped_unless_an_active_workflow_runs_them(built):
    _, inventory = built
    assert 104 not in items_by_id(inventory)  # Archived and only used by an archived workflow.
    archived = obj(built, 105)
    assert archived.archived is True
    assert archived.workflow_ids == [601]
    assert archived.impact is Impact.AFFECTED


def test_workflow_ids_are_attached_to_jobs(built):
    assert obj(built, 201).workflow_ids == [601]
    assert obj(built, 101).workflow_ids == [604]
    assert obj(built, 102).workflow_ids == []


def test_workflow_names_are_recorded_on_jobs_and_rows(built):
    # Workflow 604 only orchestrates other jobs, so it is not inventoried itself,
    # but its name still appears on the job it runs.
    assert obj(built, 101).workflows == [WorkflowRef(604, "Example orchestration only")]
    row = obj(built, 105).to_row()
    assert json.loads(row["workflows"]) == [{"id": 601, "name": "Example daily pipeline"}]
    assert obj(built, 102).to_row()["workflows"] is None


def test_workflows_are_copied_onto_findings(built):
    from scanner.engine import Engine

    engine = Engine()
    job = item(built, 101)
    findings = engine.to_findings(job.obj, engine.scan_python(job.code["source"], "inline source").matches)
    assert findings and all(f.workflows == (WorkflowRef(604, "Example orchestration only"),) for f in findings)
    assert json.loads(findings[0].to_row()["workflows"]) == [{"id": 604, "name": "Example orchestration only"}]


def test_standalone_dbt_scripts_follow_the_image_rule(built):
    dbt = obj(built, 231)
    assert (dbt.uses_default_image, dbt.impact, dbt.git_path) == (True, Impact.AFFECTED, "warehouse")
    assert dbt.url.endswith("/spa/#/scripts/dbt/231")
    _, inventory = built
    assert 232 not in items_by_id(inventory)


def test_dbt_templates_follow_the_backing_image(built):
    dbt = obj(built, 306)
    assert (dbt.uses_default_image, dbt.impact) == (True, Impact.AFFECTED)
    assert (dbt.backing_script_id, dbt.git_repo, dbt.git_ref, dbt.git_path) == (
        221, "github.com/example-org/example-dbt.git", "main", "warehouse"
    )
    _, inventory = built
    assert 307 not in items_by_id(inventory)  # dbt on a pinned image: counted as not Python.


@pytest.mark.parametrize(
    "object_id, uses_default, impact",
    [
        (101, True, Impact.AFFECTED),  # Python script, blank tag
        (102, False, Impact.ADVISORY),  # Python script, pinned tag
        (106, True, Impact.AFFECTED),  # Python script, "latest"
        (201, True, Impact.AFFECTED),  # datascience-python, blank tag
        (202, False, Impact.ADVISORY),  # custom image
        (203, False, Impact.ADVISORY),  # datascience-python pinned
        (204, True, Impact.AFFECTED),  # docker.io prefix and mixed case, "latest"
        (301, True, Impact.AFFECTED),  # custom script on a default-image container template
        (302, None, Impact.UNKNOWN),  # backing script unreadable
        (304, False, Impact.ADVISORY),  # custom script on a pinned Python template
        (401, True, Impact.AFFECTED),  # notebook with no image set
        (403, False, Impact.ADVISORY),  # notebook pinned
        (501, True, Impact.AFFECTED),  # Streamlit on blank tag
        (502, False, Impact.ADVISORY),  # Streamlit pinned
        (503, False, Impact.ADVISORY),  # Flask Service is never "affected"
        (601, True, Impact.AFFECTED),  # workflow with an inline Python task
    ],
)
def test_default_image_rule(built, object_id, uses_default, impact):
    o = obj(built, object_id)
    assert (o.uses_default_image, o.impact) == (uses_default, impact)


def test_image_names_are_normalized(built):
    assert obj(built, 204).docker_image_name == "civisanalytics/datascience-python"
    assert obj(built, 101).docker_image_name == "civisanalytics/datascience-python"
    assert obj(built, 401).docker_image_name == "civisanalytics/civis-jupyter-python3"


def _users_allowed(errors: dict | None = None) -> FakeClient:
    """The synthetic instance with users.list allowed for every account_status, or with ``errors``."""
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    data["users_list_errors"] = errors or {}
    return FakeClient(data)


def test_owners_from_the_active_list_by_default(built):
    """The default synthetic instance refuses account_status "all", as Civis did in the live test."""
    _, inventory = built
    active = obj(built, 101)
    former = obj(built, 102)
    assert (active.owner_id, active.owner_name, active.owner_active) == (2, "Example Analyst", True)
    # Not in the active list: unknown, never False. The name still comes from the object's own owner field.
    assert (former.owner_id, former.owner_name, former.owner_active) == (3, "Example Former Analyst", None)
    assert obj(built, 403).owner_active is None
    assert inventory.users_source == "active"
    assert inventory.users_note == USERS_ACTIVE_NOTE.format(cause=" (HTTP 404)")


def test_owners_include_deactivated_users_when_all_can_be_listed():
    inventory = build_inventory(_users_allowed())
    by_id = items_by_id(inventory)
    assert (by_id[101].obj.owner_active, by_id[102].obj.owner_active, by_id[403].obj.owner_active) == (True, False, False)
    assert by_id[102].obj.owner_name == "Example Former Analyst"
    assert (inventory.users_source, inventory.users_note) == ("all", None)


def test_owners_unknown_when_no_user_list_can_be_read():
    inventory = build_inventory(_users_allowed({"all": 403, "active": 503}))
    by_id = items_by_id(inventory)
    assert {by_id[i].obj.owner_active for i in (101, 102, 403)} == {None}
    assert (by_id[101].obj.owner_name, by_id[102].obj.owner_name) == ("Example Analyst", "Example Former Analyst")
    assert inventory.users_source == "none"
    assert inventory.users_note == USERS_NONE_NOTE.format(cause=" (HTTP 503)")


def test_schedule_and_last_run(built):
    o = obj(built, 101)
    assert o.scheduled is True
    assert o.schedule == "days 1,2,3,4,5; hours 6; minutes 30"
    assert (o.last_run_id, o.last_run_at, o.last_run_state) == (9001, "2026-09-30T06:41:00Z", "succeeded")
    assert obj(built, 502).scheduled is True and obj(built, 502).schedule == "always_on"
    assert obj(built, 501).scheduled is False
    assert obj(built, 501).last_run_id == 7001


def test_git_settings(built):
    git = obj(built, 106)
    assert (git.git_repo, git.git_ref, git.git_path) == ("https://github.com/example-org/example-etl.git", "main", "jobs/load.py")
    assert (obj(built, 202).git_repo, obj(built, 202).git_ref) == ("github.com/example-org/example-etl.git", "v1.2.0")
    assert obj(built, 201).git_repo is None
    assert (obj(built, 403).git_ref, obj(built, 403).git_path) == ("main", "analysis.ipynb")
    assert obj(built, 501).git_path == "app"


def test_unreadable_objects_are_listed_with_a_reason(built):
    _, inventory = built
    private = obj(built, 107)
    assert private.scan_status is ScanStatus.NOT_SCANNED
    assert "HTTP 403" in private.scan_note
    reasons = {(c.object_type, c.object_id): c.reason for c in inventory.coverage}
    assert "HTTP 403" in reasons[(ObjectType.PYTHON_SCRIPT, 107)]
    assert "not valid YAML" in reasons[(ObjectType.WORKFLOW, 603)]
    assert any("job 888" in r for (t, i), r in reasons.items() if (t, i) == (ObjectType.WORKFLOW, 601))


# Definitions that made parse_definition raise before v0.1.3, which stopped the whole scan (docs/PLAN.md 17.21).
# Each one starts with a task that would be kept, to check that nothing read from the definition is kept.
_FIRST_TASK = "version: '2.0'\nexample:\n  tasks:\n    first:\n      action: civis.run_job\n      input:\n        job_id: 101\n"
ODD_DEFINITIONS = {
    "a date PyYAML cannot build": (_FIRST_TASK + "    second:\n      action: civis.run_job\n      input:\n"
                                   "        job_id: 2021-02-30\n", INVALID_YAML),
    "nesting too deep": ("version: '2.0'\nexample: " + "[" * 20000 + "]" * 20000 + "\n", INVALID_YAML),
    "a list as the action": (_FIRST_TASK + "    second:\n      action: [civis.run_job, civis.run_workflow]\n",
                             UNEXPECTED_STRUCTURE),
    "a map as the action": (_FIRST_TASK + "    second:\n      action: {name: civis.scripts.python3}\n",
                            UNEXPECTED_STRUCTURE),
}


@pytest.mark.parametrize("case", list(ODD_DEFINITIONS))
def test_an_odd_definition_gives_a_fixed_note_and_keeps_nothing(case):
    text, note = ODD_DEFINITIONS[case]
    parsed = parse_definition(text)
    assert parsed.error == note
    assert (parsed.job_ids, parsed.workflow_ids, parsed.inline_tasks, parsed.dynamic_references) == (set(), set(), [], 0)


def test_unquoted_number_tags_in_a_definition_are_read():
    text = ("version: '2.0'\nexample:\n  tasks:\n"
            "    inline_python:\n      action: civis.scripts.python3\n      input:\n"
            "        docker_image_tag: 9.2\n        source: print('example')\n"
            "    inline_container:\n      action: civis.scripts.containers\n      input:\n"
            "        docker_image_name: civisanalytics/datascience-python\n        docker_image_tag: 9\n"
            "        docker_command: python run.py\n")
    parsed = parse_definition(text)
    assert parsed.error is None
    assert [(t.task, t.uses_default_image) for t in parsed.inline_tasks] == [("inline_python", False),
                                                                           ("inline_container", False)]


def test_an_odd_definition_marks_only_its_workflow_not_scanned():
    data = json.loads((FIXTURES / "synthetic_instance.json").read_text(encoding="utf-8"))
    user = data["workflows"][0]["user"]
    for offset, case in enumerate(ODD_DEFINITIONS):
        data["workflows"].append({"id": 650 + offset, "name": "Example odd workflow", "archived": False,
                                  "hidden": False, "valid": True, "user": user,
                                  "definition": ODD_DEFINITIONS[case][0]})
    inventory = build_inventory(FakeClient(data), cutoff=CUTOFF)
    workflows = {i.obj.object_id: i.obj for i in inventory.items if i.obj.object_type is ObjectType.WORKFLOW}
    for offset, case in enumerate(ODD_DEFINITIONS):
        odd = workflows[650 + offset]
        assert (odd.scan_status, odd.scan_note) == (ScanStatus.NOT_SCANNED, ODD_DEFINITIONS[case][1]), case
    assert workflows[601].scan_status is not ScanStatus.NOT_SCANNED


def test_dynamic_workflow_references_are_reported(built):
    _, inventory = built
    notes = [c.reason for c in inventory.coverage if c.object_id == 601]
    assert any("expression" in n for n in notes)


def test_custom_script_fallback_to_code_preview(built):
    locked = item(built, 302)
    assert locked.obj.scan_status is ScanStatus.PARTIAL
    assert "backing script could not be read" in locked.obj.scan_note
    assert "code preview" in locked.obj.scan_note
    assert "feature_flags" in locked.code["code_preview"]
    container_backed = item(built, 301)
    assert container_backed.obj.backing_script_id == 211
    assert container_backed.code["backing_docker_command"] == "python template.py"
    assert "backing_source" in item(built, 304).code


# --- Custom scripts on public templates (docs/PLAN.md 17.20) -----------------------------------------------


def _with_template_37(**fields) -> dict:
    """The synthetic instance with template 37 changed (its backing script 998 is missing, so it answers 404)."""
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    template = data["templates"]["37"]
    for key, value in fields.items():
        if value is _DROP:
            template.pop(key, None)
        else:
            template[key] = value
    return data


_DROP = object()


def _assert_public_template_item(o):
    from scanner.inventory.custom import PUBLIC_TEMPLATE_NOTE

    assert o.object_type is ObjectType.CUSTOM_SCRIPT and o.template_id == 37
    assert (o.impact, o.uses_default_image, o.scan_status) == (Impact.ADVISORY, False, ScanStatus.PARTIAL)
    assert (o.docker_image_name, o.docker_image_tag, o.backing_script_id) == (None, None, None)
    assert o.scan_note == PUBLIC_TEMPLATE_NOTE
    assert "HTTP" not in o.scan_note and "404" not in o.scan_note and "998" not in o.scan_note


def test_a_custom_script_on_a_public_template_with_an_unreadable_backing_script_is_advisory(built):
    client, _ = built
    _assert_public_template_item(obj(built, 312))
    assert "list_me" in item(built, 312).code["code_preview"]  # The code preview is scanned instead.
    assert [a for a, _ in client.called("templates.get_scripts")].count((37,)) == 1
    assert [a for a, _ in client.called("scripts.get_containers")].count((998,)) == 1  # Answered 404.


def test_a_public_template_with_a_readable_backing_script_is_classified_by_it():
    inventory = build_inventory(FakeClient(_with_template_37(script_id=211)))  # 211: datascience-python, blank.
    o = items_by_id(inventory)[312].obj
    assert (o.impact, o.uses_default_image, o.backing_script_id) == (Impact.AFFECTED, True, 211)
    assert o.scan_note is None or "public" not in o.scan_note


@pytest.mark.parametrize("public", [False, None, "true", 1, _DROP], ids=["false", "none", "string", "one", "missing"])
def test_a_template_that_is_not_public_keeps_impact_unknown(public):
    inventory = build_inventory(FakeClient(_with_template_37(public=public)))
    o = items_by_id(inventory)[312].obj
    assert (o.impact, o.uses_default_image, o.scan_status) == (Impact.UNKNOWN, None, ScanStatus.PARTIAL)
    assert o.scan_note.startswith("The template's backing script could not be read. ")
    assert o.scan_note.endswith(" Scanned the code preview instead.") and "(HTTP 404)" in o.scan_note


def test_other_public_template_paths_are_unchanged():
    # A backing script that is not a Python, container, or dbt script: today's note and impact unknown.
    inventory = build_inventory(FakeClient(_with_template_37(script_type="sql")))
    o = items_by_id(inventory)[312].obj
    assert (o.impact, o.uses_default_image) == (Impact.UNKNOWN, None)
    assert o.scan_note.startswith("The template's backing script is not a Python, container, or dbt script.")
    # A template that could not be read: its public field is never seen.
    data = _with_template_37()
    del data["templates"]["37"]
    o = items_by_id(build_inventory(FakeClient(data)))[312].obj
    assert (o.impact, o.uses_default_image) == (Impact.UNKNOWN, None)
    assert o.scan_note.startswith("The template could not be read.")


def test_an_archived_custom_script_on_a_public_template_run_by_a_workflow_is_the_same():
    """The workflow's archived custom script goes through custom_item with the scan's one TemplateCache."""
    data = _with_archived_jobs([(
        "custom",
        {"id": 313, "name": "Example archived custom on a public template", "type": "Custom",
         "backing_script_type": "container", "archived": True, "hidden": False, "from_template_id": 37,
         "author": ANALYST, "code_preview": "print('preview')"},
        {"id": 313, "name": "Example archived custom on a public template", "type": "JobTypes::ContainerDocker",
         "from_template_id": 37, "archived": True, "hidden": False},
    )])
    client = FakeClient(data)
    inventory = build_inventory(client)
    archived = items_by_id(inventory)[313].obj
    assert archived.archived is True and archived.workflow_ids == [609]
    _assert_public_template_item(archived)
    _assert_public_template_item(items_by_id(inventory)[312].obj)
    # One templates.get_scripts call for template 37, for listed 312 and archived 313.
    assert [a for a, _ in client.called("templates.get_scripts")].count((37,)) == 1


def test_code_is_kept_in_memory_only(built):
    assert "list_me" in item(built, 101).code["source"]
    assert item(built, 201).code["docker_command"].startswith("pip install civis")
    assert "notebook_url" not in item(built, 401).code  # Asked for right before the download (docs/PLAN.md 17.9).
    assert item(built, 501).code["deployment_id"] == 7001
    inline = item(built, 601).code["inline_tasks"]
    assert [t.action for t in inline] == ["civis.scripts.python3", "civis.scripts.containers"]
    for it in built[1].items:
        row = it.obj.to_row()
        assert not set(row) & {"code", "source", "docker_command", "code_preview", "notebook_url", "definition"}
        assert "list_me" not in repr(row)
        assert "Signature=" not in repr(row)


def test_api_usage(built):
    client, _ = built
    names = {name for name, _, _ in client.calls}
    assert "scripts.get_python3_git" in names and "scripts.list_python3_git" not in names
    assert client.called("users.list")[0][1]["account_status"] == "all"
    for name, _, kwargs in client.calls:
        if name != "users.list" and (name.endswith(".list") or name.endswith(".list_custom")):
            assert kwargs["archived"] == "false" and kwargs["iterator"] is True and kwargs["limit"] == 50
    # Hidden objects are skipped and not counted: no call asks for hidden rows (docs/PLAN.md 17.5).
    assert not [n for n, _, k in client.calls if "hidden" in k]


def test_hidden_objects_are_skipped(built):
    _, inventory = built
    assert 103 not in items_by_id(inventory)  # Hidden in the synthetic instance.


def test_templates_are_read_once_per_template():
    data = FakeClient.from_fixture("synthetic_instance.json").data
    data = copy.deepcopy(data)
    twin = copy.deepcopy(next(c for c in data["custom"] if c["id"] == 301))
    twin["id"] = 305
    data["custom"].append(twin)
    client = FakeClient(data)
    build_inventory(client)
    assert [a for a, _ in client.called("templates.get_scripts")].count((31,)) == 1


def test_users_and_scanning_user():
    client = _users_allowed()
    lookup = load_users(client)
    assert (lookup.source, lookup.status, lookup.note()) == ("all", None, None)
    assert lookup.users[3].active is False and lookup.users[3].name == "Example Former Analyst"
    assert [k["account_status"] for _, k in client.called("users.list")] == ["all"]
    assert scanning_user(client) == (1, "example_robot")
    assert client.called("users.get_me")


@pytest.mark.parametrize("status", [403, 404])
def test_users_fall_back_to_the_active_list(status):
    client = _users_allowed({"all": status, "inactive": status})
    lookup = load_users(client)
    assert (lookup.source, lookup.status) == ("active", status)
    assert sorted(lookup.users) == [1, 2] and all(u.active is True for u in lookup.users.values())
    assert [(k["account_status"], k["limit"], k["iterator"]) for _, k in client.called("users.list")] == [
        ("all", 1000, True), ("active", 1000, True)]
    assert lookup.note() == USERS_ACTIVE_NOTE.format(cause=f" (HTTP {status})")


def test_the_default_synthetic_users_list_refuses_all_and_inactive():
    client = FakeClient.from_fixture("synthetic_instance.json")
    for account_status in ("all", "inactive"):
        with pytest.raises(FakeAPIError) as raised:
            list(client.users.list(account_status=account_status, iterator=True, limit=1000))
        assert raised.value.status_code == 404
    assert [u["id"] for u in client.users.list(account_status="active", iterator=True, limit=1000)] == [1, 2]
    assert [u["id"] for u in client.users.list(iterator=True, limit=50)] == [1, 2]


def test_no_user_lookup_when_the_active_list_also_fails():
    lookup = load_users(_users_allowed({"all": 404, "active": 503}))
    assert (lookup.source, lookup.status, lookup.users) == ("none", 503, {})
    assert lookup.note() == USERS_NONE_NOTE.format(cause=" (HTTP 503)")


def test_no_user_lookup_note_without_a_status():
    class Broken:
        def list(self, **kwargs):
            if kwargs["account_status"] == "all":
                raise FakeAPIError(404)
            raise ConnectionError("made-up connection failure")

    client = type("C", (), {"users": Broken()})()
    lookup = load_users(client)
    assert (lookup.source, lookup.status) == ("none", None)
    assert lookup.note() == USERS_NONE_NOTE.format(cause="")
    assert "made-up" not in lookup.note()


def test_other_failures_of_the_all_list_are_raised():
    with pytest.raises(FakeAPIError) as raised:
        load_users(_users_allowed({"all": 500}))
    assert raised.value.status_code == 500


@pytest.mark.parametrize(
    "name, tag, expected",
    [
        ("civisanalytics/datascience-python:9", None, ("civisanalytics/datascience-python", "9")),
        ("Index.Docker.IO/civisanalytics/datascience-python", "", ("civisanalytics/datascience-python", "")),
        ("registry.example.test:5000/team/image", "1.0", ("registry.example.test:5000/team/image", "1.0")),
        ("", "1.0", (None, "1.0")),
    ],
)
def test_normalize_image(name, tag, expected):
    assert normalize_image(name, tag) == expected


def test_classify_image_rules():
    assert classify_image(ObjectType.CONTAINER_SCRIPT, None, None).uses_default_image is True
    # Only a blank or "latest" tag counts as the default image; a major tag is Advisory (docs/PLAN.md 17.20;
    # tests/test_default_tags.py has the full rule).
    assert classify_image(ObjectType.CONTAINER_SCRIPT, "civisanalytics/datascience-python", "latest").uses_default_image is True
    assert classify_image(ObjectType.CONTAINER_SCRIPT, "civisanalytics/datascience-python", "9").uses_default_image is False
    assert classify_image(ObjectType.CONTAINER_SCRIPT, "civisanalytics/datascience-python", "8").uses_default_image is False
    assert classify_image(ObjectType.SERVICE, "civisanalytics/civis-services-flask", "latest").impact is Impact.ADVISORY
    assert classify_image(ObjectType.SERVICE, None, None).name == "civisanalytics/civis-services-shiny"


def test_schedule_summary_unscheduled():
    assert schedule_summary({"scheduled": False}) == (False, None)
    assert schedule_summary(None) == (False, None)


def test_parse_definition_handles_workbooks_and_bad_input():
    text = (
        "version: '2.0'\n"
        "workflows:\n"
        "  inner:\n"
        "    tasks:\n"
        "      a:\n"
        "        action: civis.run_job\n"
        "        input: {job_id: 12}\n"
        "      b:\n"
        "        action: civis.scripts.container\n"
        "        input: {docker_command: 'python x.py', docker_image_name: 'example/image', docker_image_tag: '2'}\n"
    )
    parsed = parse_definition(text)
    assert parsed.job_ids == {12}
    assert parsed.inline_tasks[0].uses_default_image is False
    assert parse_definition("").job_ids == set()
    assert parse_definition("- just\n- a list\n").error
    assert parse_definition("a: [unclosed").error

# --- Git-backed workflows -------------------------------------------------------------------

WORKFLOW_SHA = "c3d4e5f60718293a4b5c6d7e8f9012345678a1b2"  # pragma: allowlist secret  gitleaks:allow (a made-up commit SHA)
GIT_DEFINITION = (
    "version: '2.0'\ndaily:\n  tasks:\n    from_git:\n      action: civis.scripts.python3\n"
    "      input:\n        source: |\n          import civis.ml\n    load:\n      action: civis.run_job\n"
    "      input:\n        job_id: 102\n"
)


def git_workflow_data(workflow_id: int = 601, **entry) -> dict:
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    data.setdefault("workflows_git", {})[str(workflow_id)] = {
        "git_ref": "main", "git_branch": "main", "git_path": "workflows/daily.yml", "git_ref_type": "branch",
        "pull_from_git": False, "git_repo": {"id": 78, "repo_url": "https://github.com/example-org/example-workflows.git"},
    }
    data.setdefault("civis_git", {})[f"workflows/{workflow_id}"] = {
        "commits": [{"commit_hash": WORKFLOW_SHA, "author_name": "Example Analyst", "date": "2026-10-02T09:00:00Z",
                     "message": "Example change"}],
        "files": {WORKFLOW_SHA: GIT_DEFINITION},
        **entry,
    }
    return data


def git_inventory(data):
    client = FakeClient(data)
    reader = CivisGitFiles(client)
    return client, build_inventory(client, civis_git=reader), reader


def test_git_backed_workflow_is_parsed_from_its_git_file():
    client, inventory, reader = git_inventory(git_workflow_data())
    workflow = items_by_id(inventory)[601]
    assert [t.task for t in workflow.code["inline_tasks"]] == ["from_git"]
    assert "civis.ml" in workflow.code["inline_tasks"][0].source
    assert (workflow.obj.git_repo, workflow.obj.git_ref, workflow.obj.git_path) == (
        "https://github.com/example-org/example-workflows.git", "main", "workflows/daily.yml")
    assert workflow.obj.scan_status is not ScanStatus.PARTIAL and workflow.obj.scan_note is None
    by_id = items_by_id(inventory)
    assert by_id[102].obj.workflow_ids == [601]  # Job references come from the git file too,
    assert 601 not in by_id[201].obj.workflow_ids  # not from the saved definition.
    assert (reader.reads, reader.failures) == (2, 1)  # 601 and 605 are read; 606 fails (synthetic instance).


def test_git_backed_workflow_falls_back_to_its_saved_definition():
    _, inventory, reader = git_inventory(git_workflow_data(file_error=403))
    workflow = items_by_id(inventory)[601]
    assert [t.task for t in workflow.code["inline_tasks"]] == ["inline_step", "inline_container_step"]
    assert workflow.obj.scan_status is ScanStatus.PARTIAL
    assert workflow.obj.scan_note == (
        "The workflow's own file could not be read through Civis (HTTP 403). " + SAVED_COPY_NOTE
    )
    assert items_by_id(inventory)[201].obj.workflow_ids == [601]
    assert (reader.reads, reader.failures) == (1, 2)  # 605 is read; 606 fails (synthetic instance).


def test_git_backed_workflow_that_only_runs_jobs_reports_a_failed_read_in_coverage():
    _, inventory, _ = git_inventory(git_workflow_data(604, commits_error=404))
    assert 604 not in items_by_id(inventory)
    notes = [c.reason for c in inventory.coverage if (c.object_type, c.object_id) == (ObjectType.WORKFLOW, 604)]
    assert notes == ["The workflow's own file could not be read through Civis (HTTP 404). " + SAVED_COPY_NOTE]


def test_get_git_is_called_once_per_active_workflow():
    client, _, _ = git_inventory(git_workflow_data())
    active = [w["id"] for w in client.data["workflows"] if not w.get("archived")]
    assert sorted(a[0] for a, _ in client.called("workflows.get_git")) == sorted(active)
    assert sorted(a[0] for a, _ in client.called("workflows.list_git_commits")) == [601, 605, 606]
    assert ((601, WORKFLOW_SHA), {}) in client.called("workflows.get_git_commits")
    plain = FakeClient.from_fixture("synthetic_instance.json")
    build_inventory(plain)
    assert not plain.called("workflows.get_git")  # Without a reader, no git calls.


def test_synthetic_git_backed_objects():
    client, inventory, reader = git_inventory(copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data))
    by_id = items_by_id(inventory)
    assert [t.task for t in by_id[605].code["inline_tasks"]] == ["from_git"]  # Not the saved "old_step".
    assert by_id[109].obj.workflow_ids == [605]
    assert by_id[606].obj.scan_status is ScanStatus.PARTIAL and SAVED_COPY_NOTE in by_id[606].obj.scan_note
    assert [t.task for t in by_id[606].code["inline_tasks"]] == ["wait_step"]
    refs = {
        i: (by_id[i].obj.git_ref, by_id[i].code["git_ref_type"], by_id[i].code["git_branch"])
        for i in (109, 110, 111, 112)
    }
    assert refs == {109: ("5ca1ab1", "branch", "main"), 110: ("v2.0.0", "tag", "main"),
                    111: ("main", "branch", "main"), 112: ("main", "branch", "main")}
    assert (reader.reads, reader.failures) == (1, 1)  # Inventory reads only workflows.


def test_git_backed_workflow_on_a_tag_is_partial_with_a_note():
    data = git_workflow_data()
    data["workflows_git"]["601"].update({"git_ref": "v1.0.0", "git_ref_type": "tag"})
    _, inventory, _ = git_inventory(data)
    workflow = items_by_id(inventory)[601]
    assert [t.task for t in workflow.code["inline_tasks"]] == ["from_git"]
    assert workflow.obj.scan_status is ScanStatus.PARTIAL
    assert workflow.obj.scan_note == TAG_READ_AT_BRANCH.format(item="workflow")


# --- Template copies (docs/PLAN.md 17.6, Part A) ----------------------------------------------------


def test_template_copies_are_skipped_in_their_own_list_and_counted(built):
    """A Python, container, or dbt list row with from_template_id set, whose ID the custom list also returned,
    is that custom script. It is skipped there and inventoried once, as a custom script."""
    _, inventory = built
    c = inventory.counts
    assert c[ObjectType.CONTAINER_SCRIPT].template_copies == 2  # 301 and 302.
    assert c[ObjectType.PYTHON_SCRIPT].template_copies == 1  # 304.
    assert c[ObjectType.DBT_SCRIPT].template_copies == 1  # 306.
    assert c[ObjectType.CUSTOM_SCRIPT].template_copies == 0
    by_id = items_by_id(inventory)
    for object_id in (301, 302, 304, 306):
        assert by_id[object_id].obj.object_type is ObjectType.CUSTOM_SCRIPT


def test_a_copy_the_custom_list_did_not_return_is_kept_under_its_own_type(built):
    copy_208 = obj(built, 208)
    assert copy_208.object_type is ObjectType.CONTAINER_SCRIPT and copy_208.impact is Impact.AFFECTED


def test_template_copies_cost_no_detail_call(built):
    client, _ = built
    assert not {301, 302} & {a[0] for a, _ in client.called("scripts.get_containers")}
    assert 304 not in {a[0] for a, _ in client.called("scripts.get_python3")}
    assert 306 not in {a[0] for a, _ in client.called("scripts.get_dbt")}
    assert [a[0] for a, _ in client.called("scripts.get_custom")].count(301) == 1


def test_every_object_id_is_inventoried_once(built):
    """Inventory.by_id, the checkpoints, resume, the objects and findings rows, and checklist pairs all key
    objects by ID, so an instance with template copies must give one item per ID."""
    _, inventory = built
    ids = [it.obj.object_id for it in inventory.items]
    assert len(ids) == len(set(ids)) == len(items_by_id(inventory))


def test_every_listed_script_id_is_known_to_workflow_references():
    """A workflow that runs a template copy or a custom script that is not Python calls no jobs.get for it, and
    the custom script gets the workflow's name."""
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    data["workflows"].append({
        "id": 607, "name": "Example template runner", "archived": False, "hidden": False, "valid": True,
        "user": {"id": 2, "name": "Example Analyst", "username": "example_analyst"},
        "definition": "version: '2.0'\nrunner:\n  tasks:\n    copy:\n      action: civis.run_job\n      input:\n"
                      "        job_id: 301\n    sql:\n      action: civis.run_job\n      input:\n        job_id: 303\n",
    })
    client = FakeClient(data)
    inventory = build_inventory(client)
    assert not {301, 303} & {a[0] for a, _ in client.called("jobs.get")}
    assert items_by_id(inventory)[301].obj.workflow_ids == [607]
    assert items_by_id(inventory)[301].obj.object_type is ObjectType.CUSTOM_SCRIPT


# --- LOOKBACK_DAYS in inventory (docs/PLAN.md 17.6, Part B) -----------------------------------------


@pytest.mark.parametrize("row, inside", [
    ({"last_run": {"finished_at": "2026-01-01T00:00:00Z"}}, True),
    ({"last_run": {"started_at": "2026-01-01T00:00:00Z"}}, True),  # No finish time: the start time is used.
    ({"last_run": {"created_at": "2026-01-01T00:00:00.000Z"}}, True),  # Neither: the run's creation time.
    ({"last_run": {"finished_at": "2024-01-01T00:00:00Z", "started_at": "2026-01-01T00:00:00Z"}}, False),
    ({"updated_at": "2026-01-01T00:00:00Z"}, True),  # Changed, never ran.
    ({"updated_at": "2024-01-01T00:00:00Z", "last_run": {"finished_at": "2026-09-30T06:41:00Z"}}, True),
    ({"updated_at": "2024-01-01T00:00:00Z", "last_run": None}, False),
    ({}, False),  # Neither time: outside the window.
    ({"updated_at": "not a time", "last_run": {"finished_at": ""}}, False),
    ({"updated_at": CUTOFF.strftime("%Y-%m-%dT%H:%M:%SZ")}, True),  # Exactly at the cutoff.
])
def test_the_window_uses_the_last_run_time_or_updated_at(row, inside):
    from scanner.inventory.base import in_window

    assert in_window(row, CUTOFF) is inside


def test_scripts_outside_the_window_are_counted_and_not_read(built):
    client, inventory = built
    c = inventory.counts
    assert (c[ObjectType.PYTHON_SCRIPT].outside_window, c[ObjectType.CONTAINER_SCRIPT].outside_window,
            c[ObjectType.CUSTOM_SCRIPT].outside_window, c[ObjectType.DBT_SCRIPT].outside_window) == (1, 1, 1, 0)
    by_id = items_by_id(inventory)
    assert not {113, 207, 308} & set(by_id)
    detail_ids = {a[0] for name, a, _ in client.calls if name.startswith("scripts.get_")}
    assert not {113, 207, 308} & detail_ids
    # 101 was last updated in 2024 but ran in September 2026: updated_at does not change on a run, so it is kept.
    assert 101 in by_id


def test_notebooks_services_and_workflows_are_always_kept(built):
    """Their list rows have no reliable last-use time, so the window does not apply to them."""
    _, inventory = built
    c = inventory.counts
    assert all(c[t].outside_window == 0 for t in (ObjectType.NOTEBOOK, ObjectType.SERVICE, ObjectType.WORKFLOW))
    assert {401, 403, 501, 502, 503, 601} <= set(items_by_id(inventory))


def test_without_a_cutoff_every_script_is_kept():
    inventory = build_inventory(FakeClient.from_fixture("synthetic_instance.json"))
    assert {113, 207, 308} <= set(items_by_id(inventory))
    assert all(counts.outside_window == 0 for counts in inventory.counts.values())


def test_a_workflow_reference_to_a_script_outside_the_window_calls_no_jobs_get():
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    data["workflows"].append({
        "id": 608, "name": "Example yearly runner", "archived": False, "hidden": False, "valid": True,
        "user": {"id": 2, "name": "Example Analyst", "username": "example_analyst"},
        "definition": "version: '2.0'\nyearly:\n  tasks:\n    old:\n      action: civis.run_job\n      input:\n"
                      "        job_id: 113\n",
    })
    client = FakeClient(data)
    inventory = build_inventory(client, cutoff=CUTOFF)
    assert 113 not in {a[0] for a, _ in client.called("jobs.get")}
    assert 113 not in items_by_id(inventory)
    # Archived jobs that active workflows run are still found and read.
    assert items_by_id(inventory)[105].obj.archived is True


def test_there_is_no_early_stop_on_sorted_lists():
    """The lists come back newest updated_at first, but a script that ran recently can have an old updated_at, so
    every page is read and every row is checked."""
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    old_but_ran = {
        "id": 117, "name": "Example yearly job", "type": "Python", "archived": False, "hidden": False,
        "author": {"id": 2, "name": "Example Analyst", "username": "example_analyst"},
        "updated_at": "2023-01-01T00:00:00Z",
        "last_run": {"id": 9014, "state": "succeeded", "finished_at": "2026-01-02T00:00:00Z"},
        "docker_image_tag": "", "source": "print('yearly')\n",
    }
    data["python3"].append(old_but_ran)  # Last in the list, after rows outside the window.
    inventory = build_inventory(FakeClient(data), cutoff=CUTOFF)
    assert items_by_id(inventory)[117].obj.name == "Example yearly job"


# --- Inventory counts and progress (docs/PLAN.md 17.6, Part C) ------------------------------------------


@pytest.fixture
def scanner_log():
    import io
    import logging

    from scanner import scan_log

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = scan_log.configure()
    logger.addHandler(handler)
    yield stream
    logger.removeHandler(handler)


def test_one_inventory_line_per_listed_type_before_any_detail_call(scanner_log):
    client = FakeClient.from_fixture("synthetic_instance.json")
    build_inventory(client, cutoff=CUTOFF)
    lines = scanner_log.getvalue().splitlines()
    inventory_lines = [line for line in lines if line.startswith("INVENTORY ")]
    assert inventory_lines == [
        "INVENTORY type=python_script listed=12 kept=10 outside_window=1 template_copies=1 not_python=0",
        "INVENTORY type=container_script listed=12 kept=9 outside_window=1 template_copies=2 not_python=0",
        "INVENTORY type=custom_script listed=9 kept=7 outside_window=1 template_copies=0 not_python=1",
        "INVENTORY type=dbt_script listed=4 kept=3 outside_window=0 template_copies=1 not_python=0",
        "INVENTORY type=notebook listed=5 kept=4 outside_window=0 template_copies=0 not_python=1",
        "INVENTORY type=service listed=5 kept=5 outside_window=0 template_copies=0 not_python=0",
        "INVENTORY type=workflow listed=5 kept=5 outside_window=0 template_copies=0 not_python=0",
    ]
    # Every list is read before the first detail call.
    lists = {"scripts.list", "scripts.list_custom", "notebooks.list", "services.list", "workflows.list"}
    names = [name for name, _, _ in client.calls if not name.startswith("users.")]
    last_list = max(i for i, n in enumerate(names) if n in lists)
    first_detail = min(i for i, n in enumerate(names) if n not in lists)
    assert last_list < first_detail and names.count("workflows.list") == 1
    assert lines.index(inventory_lines[-1]) < lines.index("PROGRESS phase=inventory objects_done=0 objects_total=43")


def test_inventory_progress_every_50_objects_or_30_seconds(scanner_log):
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    for index in range(120):
        data["python3"].append({
            "id": 70000 + index, "name": f"Example generated script {index}", "type": "Python", "archived": False,
            "hidden": False, "updated_at": "2026-10-01T00:00:00Z", "docker_image_tag": "", "source": "",
        })
    build_inventory(FakeClient(data), cutoff=CUTOFF, clock=lambda: 0.0)
    progress = [line for line in scanner_log.getvalue().splitlines() if line.startswith("PROGRESS phase=inventory")]
    assert progress == [f"PROGRESS phase=inventory objects_done={n} objects_total=163" for n in (0, 50, 100, 150, 163)]

    scanner_log.truncate(0)
    scanner_log.seek(0)
    ticks = iter(range(0, 100_000, 31))  # Each check of the clock is 31 seconds after the last.
    build_inventory(FakeClient.from_fixture("synthetic_instance.json"), cutoff=CUTOFF, clock=lambda: next(ticks))
    progress = [line for line in scanner_log.getvalue().splitlines() if line.startswith("PROGRESS phase=inventory")]
    assert len(progress) == 1 + 43 + 1 and progress[-1] == "PROGRESS phase=inventory objects_done=43 objects_total=43"


def test_the_inventory_line_takes_counts_only():
    from scanner import scan_log

    with pytest.raises(ValueError):
        scan_log.inventory(ObjectType.PYTHON_SCRIPT, listed=1, kept=1, outside_window=0, template_copies=0)
    with pytest.raises(ValueError):
        scan_log.inventory(ObjectType.PYTHON_SCRIPT, listed=-1, kept=0, outside_window=0, template_copies=0,
                           not_python=0)
    with pytest.raises(ValueError):
        scan_log.inventory("Example name", listed=1, kept=1, outside_window=0, template_copies=0, not_python=0)


# --- Archived custom scripts run by workflows (docs/PLAN.md 17.8, Part D) -----------------------------------


ANALYST = {"id": 2, "name": "Example Analyst", "username": "example_analyst"}


def _with_archived_jobs(jobs: list[tuple[str, dict, dict]]) -> dict:
    """The synthetic instance plus archived jobs (list key, script row, jobs.get response) that a new active
    workflow, 609, runs."""
    data = copy.deepcopy(FakeClient.from_fixture("synthetic_instance.json").data)
    tasks = ""
    for key, row, job in jobs:
        data[key].append(row)
        data["jobs"][str(row["id"])] = job
        tasks += f"    run_{row['id']}:\n      action: civis.run_job\n      input:\n        job_id: {row['id']}\n"
    data["workflows"].append({"id": 609, "name": "Example archive runner", "archived": False, "hidden": False,
                              "valid": True, "user": ANALYST, "definition": f"version: '2.0'\nold:\n  tasks:\n{tasks}"})
    return data


def test_an_archived_custom_script_run_by_a_workflow_is_a_custom_script(built):
    """Synthetic 311: archived, run by workflow 601, its jobs.get type contains "python", and fromTemplateId is set.
    The old order read the type first and built it as a Python script, so its template's code was never read."""
    client, inventory = built
    archived = item(built, 311)
    assert archived.obj.object_type is ObjectType.CUSTOM_SCRIPT
    assert archived.obj.archived is True and archived.obj.workflow_ids == [601]
    assert (archived.obj.template_id, archived.obj.backing_script_id) == (36, 116)
    assert "list_me" in archived.code["backing_source"]  # The template's backing script, read the same way.
    assert (archived.obj.impact, archived.obj.uses_default_image) == (Impact.ADVISORY, False)  # Backing on 9.1.
    custom = inventory.counts[ObjectType.CUSTOM_SCRIPT]
    assert custom.archived_included == 1 and inventory.counts[ObjectType.PYTHON_SCRIPT].archived_included == 1
    customs = [i for i in inventory.items if i.obj.object_type is ObjectType.CUSTOM_SCRIPT]
    assert custom.found == len(customs) == 7  # Six listed custom scripts read, plus 311.
    # One TemplateCache for the scan: template 36 is read once, for listed 309 and archived 311.
    assert [a for a, _ in client.called("templates.get_scripts")].count((36,)) == 1
    assert [a for a, _ in client.called("scripts.get_python3")].count((116,)) == 1
    assert client.called("scripts.get_custom").count(((311,), {})) == 1


def test_an_archived_custom_script_on_a_container_template_works_the_same_way():
    data = _with_archived_jobs([(
        "custom",
        {"id": 313, "name": "Example archived custom on a container template", "type": "Custom",
         "backing_script_type": "container", "archived": True, "hidden": False, "from_template_id": 31,
         "author": ANALYST, "code_preview": "print('preview')"},
        {"id": 313, "name": "Example archived custom on a container template", "type": "JobTypes::ContainerDocker",
         "from_template_id": 31, "archived": True, "hidden": False},
    )])
    inventory = build_inventory(FakeClient(data))
    archived = items_by_id(inventory)[313]
    assert archived.obj.object_type is ObjectType.CUSTOM_SCRIPT and archived.obj.archived is True
    assert archived.obj.workflow_ids == [609] and archived.obj.backing_script_id == 211
    assert archived.code["backing_docker_command"] == "python template.py"
    assert inventory.counts[ObjectType.CUSTOM_SCRIPT].archived_included == 2  # 311 and 313.
    assert inventory.counts[ObjectType.CONTAINER_SCRIPT].archived_included == 0


def test_archived_python_container_and_dbt_jobs_are_unchanged():
    data = _with_archived_jobs([
        ("containers",
         {"id": 210, "name": "Example archived container", "type": "Container", "archived": True, "hidden": False,
          "author": ANALYST, "docker_image_name": "civisanalytics/datascience-python", "docker_image_tag": "",
          "docker_command": "python run.py"},
         {"id": 210, "name": "Example archived container", "type": "JobTypes::ContainerDocker", "archived": True,
          "hidden": False}),
        ("dbt",
         {"id": 234, "name": "Example archived dbt project", "type": "Dbt", "archived": True, "hidden": False,
          "author": ANALYST, "docker_image_tag": "latest"},
         {"id": 234, "name": "Example archived dbt project", "type": "JobTypes::Dbt", "archived": True,
          "hidden": False}),
    ])
    inventory = build_inventory(FakeClient(data))
    by_id = items_by_id(inventory)
    kinds = {i: by_id[i].obj.object_type for i in (105, 210, 234)}
    assert kinds == {105: ObjectType.PYTHON_SCRIPT, 210: ObjectType.CONTAINER_SCRIPT, 234: ObjectType.DBT_SCRIPT}
    assert all(by_id[i].obj.archived for i in kinds)
    counts = inventory.counts
    assert [counts[t].archived_included for t in (ObjectType.PYTHON_SCRIPT, ObjectType.CONTAINER_SCRIPT,
                                                  ObjectType.DBT_SCRIPT)] == [1, 1, 1]


@pytest.mark.parametrize("job, kind", [
    ({"type": "JobTypes::PythonDocker", "from_template_id": 36}, ObjectType.CUSTOM_SCRIPT),
    ({"type": "JobTypes::ContainerDocker", "from_template_id": 31}, ObjectType.CUSTOM_SCRIPT),
    ({"type": "JobTypes::Dbt", "from_template_id": 34}, ObjectType.CUSTOM_SCRIPT),
    ({"type": "JobTypes::CustomScript"}, ObjectType.CUSTOM_SCRIPT),
    ({"type": "JobTypes::PythonDocker"}, ObjectType.PYTHON_SCRIPT),
    ({"type": "JobTypes::PythonDocker", "from_template_id": None}, ObjectType.PYTHON_SCRIPT),
    ({"type": "JobTypes::ContainerDocker"}, ObjectType.CONTAINER_SCRIPT),
    ({"type": "JobTypes::Dbt"}, ObjectType.DBT_SCRIPT),
    ({"type": "JobTypes::Query"}, None),
    ({}, None),
])
def test_job_kind_checks_the_template_id_first(job, kind):
    from scanner.inventory import _job_kind

    assert _job_kind(job) is kind
