"""Only a blank or "latest" tag on a known Civis default image counts as the default image (decision 1.4,
restored in docs/PLAN.md 17.20).

Civis Support answered in December 2026: an object made with no tag gets the newest tag available at creation and
keeps it, an object on a patch tag stays on it, and objects saved on 9.1, 9.2, 5.1, or 5.2 keep their current image
after the February update. Civis's image policy starts a new major version for a change such as a new Python
version, so a major tag (9, 5) stays too. Every numbered tag is Advisory. Each object type is built through its own
inventory code from a small made-up instance. Made-up data only. No Civis calls.
"""

from __future__ import annotations

import pytest

from common.models import Impact, ObjectType
from common.rule_loader import load_rules
from scanner.engine import Engine
from scanner.inventory import build_inventory
from scanner.inventory.base import STREAMLIT_IMAGE, classify_image, is_default_tag
from tests.fake_civis import FakeClient, items_by_id

DATASCIENCE = "civisanalytics/datascience-python"
JUPYTER = "civisanalytics/civis-jupyter-python3"

# The tags that count as the default image, for every image: None, blank, spaces, and "latest".
DEFAULT = [None, "", "   ", "latest", " latest "]
# Numbered tags: majors, minors, and patches, old and new, for both images. All Advisory.
NUMBERED = ["9.1", "9.2", "9", "9.3", "9.10", "9.1.1", "9.2.0", "9.0", "10", "10.0",
            "5", "5.1", "5.2", "5.3", "5.2.1"]
# Look-alike tags: not blank or "latest", so pinned, as before.
LOOK_ALIKE = ["91", "8", "8.1", "9.x", "v9.3", "9.", "Latest", "LATEST", "latest1", "stable"]
PINNED = NUMBERED + LOOK_ALIKE


def _show(tag):
    return "None" if tag is None else repr(tag)


PERSON = {"id": 2, "name": "Example Analyst", "username": "example_analyst"}


def instance(tag: str | None, image: str = DATASCIENCE, notebook_tag: str | None = "", notebook_image: str = JUPYTER) -> dict:
    """One object of each type on ``tag``: a Python script, a container script, three custom scripts (Python,
    container, and dbt templates whose backing scripts are on the tag), a dbt script, a workflow with an inline
    Python task and an inline container task, a Streamlit Service, and a notebook on ``notebook_tag``."""
    def row(object_id, name, **fields):
        return {"id": object_id, "name": name, "archived": False, "hidden": False, "author": PERSON,
                "updated_at": "2026-10-01T00:00:00Z", **fields}

    yaml_tag = "null" if tag is None else f"'{tag}'"
    definition = (
        "version: '2.0'\nexample:\n  tasks:\n"
        "    inline_python:\n      action: civis.scripts.python3\n      input:\n"
        f"        docker_image_tag: {yaml_tag}\n        source: |\n          print('example')\n"
        "    inline_container:\n      action: civis.scripts.containers\n      input:\n"
        f"        docker_image_name: '{image}'\n        docker_image_tag: {yaml_tag}\n"
        "        docker_command: python run.py\n"
    )
    return {
        "users": [{"id": 2, "name": "Example Analyst", "username": "example_analyst", "active": True}],
        "python3": [
            row(1, "Example script", type="Python", docker_image_tag=tag, source="print('example')\n"),
            row(11, "Example Python backing script", type="Python", docker_image_tag=tag,
                source="print('example')\n", _listed=False),
        ],
        "containers": [
            row(2, "Example container", type="Container", docker_image_name=image, docker_image_tag=tag,
                docker_command="python run.py"),
            row(12, "Example container backing script", type="Container", docker_image_name=image,
                docker_image_tag=tag, docker_command="python run.py", _listed=False),
        ],
        "dbt": [
            row(4, "Example dbt project", type="Dbt", docker_image_tag=tag),
            row(13, "Example dbt backing script", type="Dbt", docker_image_tag=tag, _listed=False),
        ],
        "templates": {
            "21": {"id": 21, "name": "Example Python template", "script_id": 11, "script_type": "python3"},
            "22": {"id": 22, "name": "Example container template", "script_id": 12, "script_type": "container"},
            "23": {"id": 23, "name": "Example dbt template", "script_id": 13, "script_type": "dbt"},
        },
        "custom": [
            row(31, "Example custom on a Python template", type="Custom", backing_script_type="python3",
                from_template_id=21),
            row(32, "Example custom on a container template", type="Custom", backing_script_type="container",
                from_template_id=22),
            row(33, "Example custom on a dbt template", type="Custom", backing_script_type="dbt",
                from_template_id=23),
        ],
        "notebooks": [
            {"id": 5, "name": "Example notebook", "language": "python3", "archived": False, "hidden": False,
             "user": PERSON, "docker_image_name": notebook_image, "docker_image_tag": notebook_tag,
             "notebook_url": "https://example-notebooks.s3.amazonaws.com/notebook-5.ipynb", "git_repo_url": None},
        ],
        "services": [
            {"id": 7, "name": "Example Streamlit app", "type": "App", "archived": False, "hidden": False,
             "user": PERSON, "docker_image_name": STREAMLIT_IMAGE, "docker_image_tag": tag},
        ],
        "workflows": [
            {"id": 6, "name": "Example workflow", "archived": False, "hidden": False, "user": PERSON,
             "definition": definition},
        ],
    }


def inventoried(data: dict) -> dict:
    inventory = build_inventory(FakeClient(data))
    return {item.obj.object_id: item.obj for item in inventory.items}, inventory


def impacts(objects: dict, ids) -> dict:
    return {i: (objects[i].impact, objects[i].uses_default_image) for i in ids if i in objects}


# --- The rule ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tag", DEFAULT, ids=_show)
def test_blank_and_latest_are_the_default_tag(tag):
    for image in (DATASCIENCE, JUPYTER, STREAMLIT_IMAGE, None):
        assert is_default_tag(image, tag), image


@pytest.mark.parametrize("tag", PINNED, ids=_show)
def test_every_numbered_and_look_alike_tag_is_pinned(tag):
    for image in (DATASCIENCE, JUPYTER, STREAMLIT_IMAGE, None):
        assert not is_default_tag(image, tag), image


@pytest.mark.parametrize("object_type", [ObjectType.PYTHON_SCRIPT, ObjectType.CONTAINER_SCRIPT])
@pytest.mark.parametrize("tag", DEFAULT, ids=_show)
def test_classify_datascience_default_tags(object_type, tag):
    image = classify_image(object_type, DATASCIENCE, tag)
    assert (image.impact, image.uses_default_image) == (Impact.AFFECTED, True)


@pytest.mark.parametrize("object_type", [ObjectType.PYTHON_SCRIPT, ObjectType.CONTAINER_SCRIPT])
@pytest.mark.parametrize("tag", PINNED, ids=_show)
def test_classify_datascience_numbered_tags(object_type, tag):
    image = classify_image(object_type, DATASCIENCE, tag)
    assert (image.impact, image.uses_default_image) == (Impact.ADVISORY, False)


@pytest.mark.parametrize("tag", DEFAULT, ids=_show)
def test_classify_notebook_default_tags(tag):
    for name in (JUPYTER, None, ""):  # A notebook with no image name runs on civis-jupyter-python3.
        image = classify_image(ObjectType.NOTEBOOK, name, tag)
        assert (image.impact, image.uses_default_image) == (Impact.AFFECTED, True), name


@pytest.mark.parametrize("tag", PINNED, ids=_show)
def test_classify_notebook_numbered_tags(tag):
    for name in (JUPYTER, None, ""):
        image = classify_image(ObjectType.NOTEBOOK, name, tag)
        assert (image.impact, image.uses_default_image) == (Impact.ADVISORY, False), name


def test_an_image_name_with_the_tag_inside_it():
    """The tag is still split off the image name as before; the split tag then follows the blank or "latest"
    rule."""
    for object_type in (ObjectType.CONTAINER_SCRIPT, ObjectType.PYTHON_SCRIPT):
        for name in (f"{DATASCIENCE}:latest", f"docker.io/CivisAnalytics/datascience-python:latest"):
            assert classify_image(object_type, name, None).impact is Impact.AFFECTED, (object_type, name)
            assert classify_image(object_type, name, "").uses_default_image is True
        for name in (f"{DATASCIENCE}:9.1", f"{DATASCIENCE}:9", f"{DATASCIENCE}:9.1.1",
                     f"docker.io/CivisAnalytics/datascience-python:9.2"):
            image = classify_image(object_type, name, None)
            assert (image.impact, image.uses_default_image) == (Impact.ADVISORY, False), (object_type, name)
    assert classify_image(ObjectType.NOTEBOOK, f"{JUPYTER}:latest", None).impact is Impact.AFFECTED
    for name in (f"{JUPYTER}:5.1", f"{JUPYTER}:5", f"{JUPYTER}:5.2.1"):
        assert classify_image(ObjectType.NOTEBOOK, name, "  ").impact is Impact.ADVISORY, name
    # A tag given on its own wins over one inside the name, as before.
    assert classify_image(ObjectType.CONTAINER_SCRIPT, f"{DATASCIENCE}:latest", "9.2").impact is Impact.ADVISORY


def test_tags_on_an_image_that_is_not_a_civis_default_image_change_nothing():
    for tag in DEFAULT + PINNED:
        other = classify_image(ObjectType.CONTAINER_SCRIPT, "example-org/custom-etl", tag)
        assert (other.impact, other.uses_default_image) == (Impact.ADVISORY, False), tag
        flask = classify_image(ObjectType.SERVICE, "civisanalytics/civis-services-flask", tag)
        assert (flask.impact, flask.uses_default_image) == (Impact.ADVISORY, False), tag
        # A Service on the datascience-python image is not a Streamlit Service (decision 12).
        assert classify_image(ObjectType.SERVICE, DATASCIENCE, tag).impact is Impact.ADVISORY, tag


def test_a_streamlit_service_keeps_blank_and_latest_only():
    for tag in DEFAULT:
        service = classify_image(ObjectType.SERVICE, STREAMLIT_IMAGE, tag)
        assert (service.impact, service.uses_default_image) == (Impact.AFFECTED, True), tag
    for tag in PINNED + ["2.0.1"]:
        service = classify_image(ObjectType.SERVICE, STREAMLIT_IMAGE, tag)
        assert (service.impact, service.uses_default_image) == (Impact.ADVISORY, False), tag


# --- Every object type, through its own inventory code ---------------------------------------------------------

# Python script, container script, custom scripts on Python and container templates, and the workflow.
RUNS_ON_TAG = (1, 2, 31, 32, 6)


@pytest.mark.parametrize("tag", DEFAULT, ids=_show)
def test_every_object_type_on_a_default_tag_is_affected(tag):
    objects, inventory = inventoried(instance(tag, notebook_tag=tag))
    ids = RUNS_ON_TAG + (4, 33, 5, 7)
    assert impacts(objects, ids) == {i: (Impact.AFFECTED, True) for i in ids}
    # dbt and dbt-backed custom scripts on a blank or "latest" tag run on the default image, so they are inventoried.
    assert objects[4].object_type is ObjectType.DBT_SCRIPT and objects[33].object_type is ObjectType.CUSTOM_SCRIPT
    assert inventory.count(ObjectType.DBT_SCRIPT).not_python == {}
    assert inventory.count(ObjectType.CUSTOM_SCRIPT).not_python == {}


@pytest.mark.parametrize("tag", PINNED, ids=_show)
def test_every_object_type_on_a_numbered_tag_is_advisory(tag):
    objects, inventory = inventoried(instance(tag, notebook_tag=tag))
    ids = RUNS_ON_TAG + (5, 7)
    assert impacts(objects, ids) == {i: (Impact.ADVISORY, False) for i in ids}
    # dbt off the default image is counted as not Python (rule 13.5), on every numbered tag.
    assert 4 not in objects and 33 not in objects
    assert inventory.count(ObjectType.DBT_SCRIPT).not_python == {"dbt": 1}
    assert inventory.count(ObjectType.CUSTOM_SCRIPT).not_python == {"dbt": 1}


@pytest.mark.parametrize("tag", DEFAULT, ids=_show)
def test_a_notebook_on_a_default_tag_is_affected(tag):
    objects, _ = inventoried(instance("9.1.1", notebook_tag=tag))
    assert impacts(objects, [5]) == {5: (Impact.AFFECTED, True)}


@pytest.mark.parametrize("tag", PINNED, ids=_show)
def test_a_notebook_on_a_numbered_tag_is_advisory(tag):
    objects, _ = inventoried(instance("", notebook_tag=tag))
    assert impacts(objects, [5]) == {5: (Impact.ADVISORY, False)}


def test_image_names_with_the_tag_inside_them_through_inventory():
    # The container script, the custom script on the container template, the workflow's container task, and the
    # notebook carry an image name; the Python script, its template, and dbt have only a tag (blank here).
    objects, _ = inventoried(instance("", image=f"{DATASCIENCE}:latest", notebook_image=f"{JUPYTER}:latest"))
    assert impacts(objects, (2, 32, 6, 5)) == {i: (Impact.AFFECTED, True) for i in (2, 32, 6, 5)}
    assert objects[2].docker_image_tag == "latest" and objects[5].docker_image_tag == "latest"
    objects, _ = inventoried(instance("", image=f"{DATASCIENCE}:9.1", notebook_image=f"{JUPYTER}:5.1"))
    # The workflow's inline Python task has a blank tag, so the workflow is still Affected.
    assert impacts(objects, (2, 32, 5)) == {i: (Impact.ADVISORY, False) for i in (2, 32, 5)}
    assert impacts(objects, [6]) == {6: (Impact.AFFECTED, True)}
    assert objects[2].docker_image_tag == "9.1" and objects[5].docker_image_tag == "5.1"


def test_a_workflow_is_affected_only_when_one_inline_task_is_on_a_default_tag():
    data = instance("9.1.1")
    data["workflows"][0]["definition"] = data["workflows"][0]["definition"].replace(
        "docker_image_tag: '9.1.1'\n        source", "docker_image_tag: 'latest'\n        source", 1)
    objects, _ = inventoried(data)
    assert impacts(objects, [6]) == {6: (Impact.AFFECTED, True)}
    data = instance("9.1.1")
    data["workflows"][0]["definition"] = data["workflows"][0]["definition"].replace(
        "docker_image_tag: '9.1.1'\n        source", "docker_image_tag: '9'\n        source", 1)
    objects, _ = inventoried(data)
    assert impacts(objects, [6]) == {6: (Impact.ADVISORY, False)}


# --- A tag that is not text (docs/PLAN.md 17.21) ---------------------------------------------------------------

# A workflow definition is YAML, so an unquoted tag such as 9.2 or 9 arrives as a number.
NOT_TEXT = [9.2, 9, 9.1, 5, 5.2, 10, 10.0, True]


@pytest.mark.parametrize("tag", NOT_TEXT, ids=_show)
def test_a_tag_that_is_not_text_is_a_numbered_tag(tag):
    assert is_default_tag(DATASCIENCE, tag) is False
    for object_type in (ObjectType.PYTHON_SCRIPT, ObjectType.CONTAINER_SCRIPT):
        image = classify_image(object_type, DATASCIENCE, tag)
        assert (image.impact, image.uses_default_image, image.tag) == (Impact.ADVISORY, False, str(tag))


def test_an_image_name_that_is_not_text_is_read_as_text():
    image = classify_image(ObjectType.CONTAINER_SCRIPT, 12345, None)
    assert (image.name, image.impact, image.uses_default_image) == ("12345", Impact.ADVISORY, False)


@pytest.mark.parametrize("yaml_tag", ["9.2", "9", "5.2", "10", "9.10"])
def test_a_workflow_with_an_unquoted_number_tag_is_advisory(yaml_tag):
    data = instance(None)
    definition = data["workflows"][0]["definition"]
    assert definition.count("docker_image_tag: null") == 2
    data["workflows"][0]["definition"] = definition.replace("docker_image_tag: null", f"docker_image_tag: {yaml_tag}")
    objects, _ = inventoried(data)
    assert impacts(objects, [6]) == {6: (Impact.ADVISORY, False)}
    assert objects[6].scan_note in (None, "")


# --- Rules that apply only on the default image ----------------------------------------------------------------

PINNED_COMMAND = "pip install pandas==2.2.3 && python run.py"


def _pinned_install_findings(tag):
    data = instance(tag)
    data["containers"][0]["docker_command"] = PINNED_COMMAND
    objects, _ = inventoried(data)
    obj = objects[2]
    engine = Engine()
    findings = engine.to_findings(obj, engine.scan_shell(PINNED_COMMAND, "docker_command").matches)
    return obj, [f for f in findings if f.rule_id == "PY315-PINNED-PACKAGE-INSTALL"]


def test_default_image_only_rules_apply_only_on_blank_and_latest():
    """PY315-PINNED-PACKAGE-INSTALL asks to confirm pinned versions support Python 3.15, which only an object that
    follows Civis's default image gets in February."""
    assert [rule.id for rule in load_rules() if rule.default_image_only] == ["PY315-PINNED-PACKAGE-INSTALL"]
    for tag in DEFAULT:
        obj, pinned = _pinned_install_findings(tag)
        assert (obj.impact, obj.uses_default_image) == (Impact.AFFECTED, True), tag
        assert pinned and all(f.impact is Impact.ADVISORY for f in pinned), tag  # The rule sets its own impact.
    for tag in NUMBERED:
        obj, pinned = _pinned_install_findings(tag)
        assert (obj.impact, obj.uses_default_image) == (Impact.ADVISORY, False), tag
        assert pinned == [], tag


def test_a_container_saved_on_9_2_gets_no_pinned_install_finding():
    """The retest's case: a container script made with no tag after Civis moved its default showed
    datascience-python 9.2, and its docker command installs a pinned package. Civis keeps it on 9.2 after
    February, so it is Advisory and PY315-PINNED-PACKAGE-INSTALL does not apply. The same container on a blank tag
    gets the finding."""
    obj, pinned = _pinned_install_findings("9.2")
    assert (obj.object_type, obj.docker_image_name, obj.docker_image_tag) == (ObjectType.CONTAINER_SCRIPT, DATASCIENCE,
                                                                              "9.2")
    assert (obj.impact, obj.uses_default_image) == (Impact.ADVISORY, False) and pinned == []
    obj, pinned = _pinned_install_findings("")
    assert (obj.impact, obj.uses_default_image) == (Impact.AFFECTED, True) and len(pinned) == 1


# --- The synthetic instance, the dry run, and the preview ------------------------------------------------------

# Synthetic objects on numbered tags (scanner/synthetic/synthetic_instance.json). 116 is template 36's backing
# script, not listed itself; custom scripts 309 and 311 (archived, run by workflow 601) run on it. 233 is a dbt
# script, so on a numbered tag it is not Python (rule 13.5).
ON_NUMBERED_TAGS = {114: "9.1", 209: "9", 309: "9.2", 311: "9.2", 404: "5.2", 405: "5"}
ON_PATCH_TAGS = {102: "8.4.0", 108: "9.1.1", 203: "9.1.1", 403: "5.1.1"}


def test_the_synthetic_objects_on_numbered_tags_are_advisory():
    data = FakeClient.from_fixture("synthetic_instance.json").data
    tags = {row["id"]: row.get("docker_image_tag") for key in ("python3", "containers", "dbt", "notebooks")
            for row in data[key]}
    assert (tags[116], tags[233]) == ("9.2", "9.2")
    inventory = build_inventory(FakeClient.from_fixture("synthetic_instance.json"))
    objects = items_by_id(inventory)
    for object_id, tag in {**ON_NUMBERED_TAGS, **ON_PATCH_TAGS}.items():
        obj = objects[object_id].obj
        assert (obj.impact, obj.uses_default_image, obj.docker_image_tag) == (Impact.ADVISORY, False, tag), object_id
    assert (objects[309].obj.backing_script_id, objects[311].obj.backing_script_id) == (116, 116)
    assert 116 not in objects and 233 not in objects
    assert inventory.counts[ObjectType.DBT_SCRIPT].not_python == {"dbt": 2}  # 232 on 1.2.3 and 233 on 9.2.


def test_the_preview_shows_the_objects_on_numbered_tags_as_advisory(tmp_path):
    import sqlite3
    from datetime import datetime, timezone

    from scanner.synthetic.preview import build_preview

    build_preview(tmp_path, now=datetime(2026, 10, 14, 15, 0, tzinfo=timezone.utc))
    conn = sqlite3.connect(tmp_path / "results.sqlite")
    ids = tuple(ON_NUMBERED_TAGS) + (233,)
    marks = ",".join("?" * len(ids))
    rows = set(conn.execute(f"SELECT DISTINCT object_id, impact FROM objects WHERE object_id IN ({marks})",
                            ids).fetchall())
    # In every scan of the preview. 311 runs only in the scans where workflow 601 is active; 233 is never stored.
    assert {object_id for object_id, _ in rows} >= set(ON_NUMBERED_TAGS) - {311}
    assert rows <= {(object_id, "advisory") for object_id in ON_NUMBERED_TAGS}
    pinned_install = {r[0] for r in conn.execute(
        "SELECT object_id FROM findings WHERE rule_id = 'PY315-PINNED-PACKAGE-INSTALL'")}
    assert pinned_install and not pinned_install & {209, 233, 405}  # Numbered tags get no default-image-only rule.


def test_the_dry_run_matches_the_pinned_install_rule_only_on_blank_and_latest(tmp_path):
    import sqlite3
    from datetime import datetime, timezone

    from scanner.__main__ import dry_run

    dry_run(tmp_path, now=datetime(2026, 10, 13, 12, 0, tzinfo=timezone.utc))
    conn = sqlite3.connect(tmp_path / "results.sqlite")
    pinned_install = {r[0] for r in conn.execute(
        "SELECT object_id FROM findings WHERE rule_id = 'PY315-PINNED-PACKAGE-INSTALL'")}
    # 209 (on 9) and 405 (on 5) no longer match, and dbt script 233 (on 9.2) is not Python.
    assert pinned_install == {106, 231, 306, 501}


def test_the_user_guide_says_blank_and_latest_are_affected():
    """docs/USER_GUIDE.md "Affected and Advisory" states the rule the scanner applies."""
    from pathlib import Path

    guide = (Path(__file__).resolve().parent.parent / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    start = guide.index("\n### Affected and Advisory\n")
    section = " ".join(guide[start:guide.index("\n#", start + 1)].split())
    assert ('A finding is "Affected in February" when its object runs on a Civis default image with a blank or '
            "`latest` tag.") in section
    assert "Every numbered tag, such as `9.2`, `9`, or `9.2.0`, is Advisory." in section
