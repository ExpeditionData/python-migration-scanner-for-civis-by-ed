"""Shared inventory helpers: field access, image classification, owners, errors.

An object counts as on a Civis default image only when the image is a known
Civis default image and its tag is blank or "latest" (decision 1.4, restored
in docs/PLAN.md 17.20). Every numbered tag is Advisory.

Code text read during inventory (script source, container commands, template
code previews, workflow definitions) is kept only in ``InventoryItem.code``,
which lives in memory for the length of the run and is never written out.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from common.models import CivisObject, CoverageCounts, CoverageItem, Impact, ObjectType, ScanStatus, list_failed_note
from common.urls import object_url

DATASCIENCE_IMAGE = "civisanalytics/datascience-python"
JUPYTER_IMAGE = "civisanalytics/civis-jupyter-python3"
STREAMLIT_IMAGE = "civisanalytics/civis-services-streamlit"
SHINY_IMAGE = "civisanalytics/civis-services-shiny"

# Civis default images covered by the February 2027 update.
DEFAULT_IMAGES = frozenset({DATASCIENCE_IMAGE, JUPYTER_IMAGE, STREAMLIT_IMAGE})

# What Civis uses when an object has no image name set.
IMPLIED_IMAGE = {
    ObjectType.PYTHON_SCRIPT: DATASCIENCE_IMAGE,  # Python scripts have no image name field.
    ObjectType.CONTAINER_SCRIPT: DATASCIENCE_IMAGE,
    ObjectType.NOTEBOOK: JUPYTER_IMAGE,
    ObjectType.SERVICE: SHINY_IMAGE,
}

# Civis images that never run Python. Objects on them are left out of the inventory.
NON_PYTHON_IMAGES = frozenset({SHINY_IMAGE})

_REGISTRY_PREFIXES = ("docker.io/", "index.docker.io/", "registry-1.docker.io/", "registry.hub.docker.com/")

LIST_PAGE_SIZE = 50
# Civis numbers these as jobs, in one ID series apart from notebooks, Services, and workflows, so a job and
# one of those can have the same ID (docs/PLAN.md 17.19).
JOB_TYPES = (ObjectType.PYTHON_SCRIPT, ObjectType.CONTAINER_SCRIPT, ObjectType.CUSTOM_SCRIPT, ObjectType.DBT_SCRIPT)


def field_of(obj: Any, key: str, default: Any = None) -> Any:
    """Read a field from a civis Response or a plain dict."""
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        value = obj.get(key, default)
    else:
        value = getattr(obj, key, default)
    return default if value is None else value


def as_text(value: Any) -> str | None:
    """An image name or tag as text. A workflow definition is YAML, so an unquoted tag such as ``9.2`` or ``9``
    arrives as a number; it is read as text so one such value never stops the scan (docs/PLAN.md 17.21)."""
    if value is None or isinstance(value, str):
        return value
    return str(value)


def normalize_image(name: Any, tag: Any) -> tuple[str | None, str | None]:
    """Lower-case the image name, drop the Docker Hub registry prefix, and split off a tag. A name or tag that is
    not text (an unquoted YAML number) is read as text first (``as_text``)."""
    name, tag = as_text(name), as_text(tag)
    if not name or not name.strip():
        return None, tag
    name = name.strip().lower()
    for prefix in _REGISTRY_PREFIXES:
        if name.startswith(prefix):
            name = name[len(prefix):]
    last = name.rsplit("/", 1)[-1]
    if ":" in last and not (tag and tag.strip()):
        name, tag = name.rsplit(":", 1)
    return name, tag


def is_default_tag(image: str | None, tag: Any) -> bool:
    """True when ``tag`` follows Civis's default image: None, blank after stripping, or "latest" (decision 1.4,
    restored in docs/PLAN.md 17.20).

    Every numbered tag, a major (9), minor (9.2), or patch (9.2.0) tag, is pinned. Civis Support confirmed in
    December 2026 that an object made with no tag gets the newest tag available at creation and keeps it, and that
    objects saved on 9.1, 9.2, 5.1, or 5.2 keep their image after February. Civis's image policy starts a new
    major version for a change such as a new Python version, so a major tag stays too. ``image`` is not used: the
    caller checks that the image is a known Civis default image. A tag that is not text (an unquoted YAML number such
    as 9.2) is read as text, so it is a numbered tag (docs/PLAN.md 17.21)."""
    tag = as_text(tag)
    return tag is None or tag.strip() in ("", "latest")


@dataclass(frozen=True)
class ImageClass:
    name: str | None
    tag: str | None
    uses_default_image: bool | None
    impact: Impact


def classify_image(object_type: ObjectType, name: Any, tag: Any) -> ImageClass:
    """Apply the approved default-image rule.

    A known Civis default image with a blank or "latest" tag counts as the
    default image (is_default_tag; decision 1.4, restored in docs/PLAN.md
    17.20). Every numbered tag, including a major tag such as 9 or 5, is
    Advisory. A tag on an image that is not a known Civis default image
    changes nothing. For Services, only the Streamlit image counts
    (decision 12), with the same blank or "latest" rule.
    """
    name, tag = normalize_image(name, tag)
    effective = name or IMPLIED_IMAGE.get(object_type)
    if object_type is ObjectType.PYTHON_SCRIPT:
        effective = DATASCIENCE_IMAGE
    if effective is None:
        return ImageClass(None, tag, None, Impact.UNKNOWN)
    if object_type is ObjectType.SERVICE:
        uses_default = effective == STREAMLIT_IMAGE and is_default_tag(effective, tag)
    else:
        uses_default = effective in DEFAULT_IMAGES and is_default_tag(effective, tag)
    return ImageClass(effective, tag or None, uses_default, Impact.AFFECTED if uses_default else Impact.ADVISORY)


@dataclass
class UserInfo:
    name: str | None
    active: bool | None


@dataclass
class InventoryItem:
    obj: CivisObject
    # In-memory only. Keys used: source, docker_command, code_preview,
    # backing_source, backing_docker_command, inline_tasks, deployment_id,
    # git_ref_type, git_branch. Never written to tables, outputs, or logs. A
    # notebook's link is not kept here (docs/PLAN.md 17.9).
    code: dict[str, Any] = field(default_factory=dict)


class ListFailed(Exception):
    """A list call failed after civis's retries (docs/PLAN.md 17.12). Carries the rows read before the failure
    and the original error. Its own text is only the error's type name, never the message."""

    def __init__(self, rows: list, error: BaseException):
        super().__init__(type(error).__name__)
        self.rows = rows
        self.error = error


_ERROR_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")


@dataclass(frozen=True)
class ListFailure:
    """One type's list that stopped partway: the rows read, the error's type name, and its HTTP status."""

    object_type: ObjectType
    rows_read: int
    error_name: str
    status: int | None

    @classmethod
    def of(cls, object_type: ObjectType, failed: ListFailed) -> "ListFailure":
        name = type(failed.error).__name__
        status = getattr(failed.error, "status_code", None)
        return cls(object_type, len(failed.rows), name if _ERROR_NAME.match(name) else "Exception",
                   status if isinstance(status, int) and not isinstance(status, bool) else None)

    def note(self) -> str:
        """The fixed coverage note (row_kind "list_failed"). No text from Civis or the exception."""
        return list_failed_note(self.object_type, self.rows_read, self.status, self.error_name)


@dataclass
class Inventory:
    items: list[InventoryItem] = field(default_factory=list)
    counts: dict[ObjectType, CoverageCounts] = field(default_factory=dict)
    coverage: list[CoverageItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Which user list owner active status came from (scanner/inventory/users.py): all, active, or none,
    # and the fixed coverage note when it is not "all".
    users_source: str = "all"
    users_note: str | None = None
    # Lists that stopped partway; the scan went on with the rows read (docs/PLAN.md 17.12).
    list_failures: list[ListFailure] = field(default_factory=list)

    def count(self, object_type: ObjectType) -> CoverageCounts:
        if object_type not in self.counts:
            self.counts[object_type] = CoverageCounts(object_type)
        return self.counts[object_type]

    def jobs_by_id(self) -> dict[int, InventoryItem]:
        """The job items (Python, container, custom, and dbt scripts) by ID. Jobs share one ID series in Civis,
        apart from notebooks, Services, and workflows, so a job ID never maps to one of those (docs/PLAN.md
        17.19). Workflow references are job IDs."""
        return {item.obj.object_id: item for item in self.items if item.obj.object_type in JOB_TYPES}

    def by_key(self) -> dict[tuple[ObjectType, int], InventoryItem]:
        """Every item by (object type, object ID)."""
        return {(item.obj.object_type, item.obj.object_id): item for item in self.items}


class InventoryContext:
    """Holds the client, the user lookup, and the inventory being built."""

    def __init__(self, client: Any, users: dict[int, UserInfo], inventory: Inventory, civis_git: Any = None):
        self.client = client
        self.users = users
        self.inventory = inventory
        self.civis_git = civis_git  # scanner.retrieval.civis_git.CivisGitFiles, or None to read no git files.

    def list_all(self, method: Callable, **kwargs) -> list:
        """List every non-archived, non-hidden row, following pages.

        Hidden objects (workflow-created copies and Civis's own query and import
        jobs) are not in these lists, so they are skipped. They are not counted
        either: in the first live test the hidden custom script list failed with
        HTTP 503 after more than a minute per request, and civis-python's lock
        holds every other API call while one request waits (docs/PLAN.md 17.5).

        Rows are kept as the iterator gives them. If the list fails partway (after civis's retries), ListFailed
        carries the rows read so far and the original error (docs/PLAN.md 17.12)."""
        kwargs.setdefault("archived", "false")
        rows: list = []
        try:
            for row in method(iterator=True, limit=LIST_PAGE_SIZE, **kwargs):
                rows.append(row)
        except Exception as exc:
            raise ListFailed(rows, exc) from None
        return rows

    def fetch(self, method: Callable, *args) -> tuple[Any, str | None]:
        """Call a detail endpoint. Returns (response, None) or (None, reason)."""
        try:
            return method(*args), None
        except Exception as exc:  # The scan must continue past one unreadable object.
            return None, describe_error(exc)

    def owner(self, person: Any) -> tuple[int | None, str | None, bool | None]:
        owner_id = field_of(person, "id")
        info = self.users.get(owner_id) if owner_id is not None else None
        name = field_of(person, "name") or field_of(person, "username") or (info.name if info else None)
        return owner_id, name, info.active if info else None


def describe_error(exc: Exception) -> str:
    """A short reason for coverage. Never includes the error message text."""
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        return f"The scanning user cannot read this object (HTTP {status})."
    if status == 404:
        return "The object was not found when its details were requested (HTTP 404)."
    if status is not None:
        return f"The Civis API returned an error (HTTP {status})."
    return f"Reading this object failed ({type(exc).__name__})."


def schedule_summary(schedule: Any) -> tuple[bool, str | None]:
    """Short text for a script or workflow schedule, or a Service runtime plan."""
    if schedule is None:
        return False, None
    plan = field_of(schedule, "runtime_plan")
    if plan:
        return plan.lower().replace(" ", "_") not in ("on_demand", "ondemand"), plan
    if not field_of(schedule, "scheduled", False):
        return False, None
    parts = []
    for key, label in (
        ("scheduled_days", "days"),
        ("scheduled_days_of_month", "days of month"),
        ("scheduled_hours", "hours"),
        ("scheduled_minutes", "minutes"),
    ):
        values = field_of(schedule, key) or []
        if values:
            parts.append(f"{label} {','.join(str(v) for v in values)}")
    per_hour = field_of(schedule, "scheduled_runs_per_hour")
    if per_hour:
        parts.append(f"{per_hour} runs per hour")
    return True, "; ".join(parts) or "scheduled"


def last_run_fields(last_run: Any) -> tuple[int | None, str | None, str | None]:
    if last_run is None:
        return None, None, None
    when = field_of(last_run, "finished_at") or field_of(last_run, "started_at") or field_of(last_run, "created_at")
    return field_of(last_run, "id"), when, field_of(last_run, "state")


def parse_time(value: Any) -> datetime | None:
    """A Civis time (ISO 8601 text) as an aware datetime. None when missing or not a time."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def in_window(row: Any, cutoff: datetime) -> bool:
    """True when a script's list row shows a run or a change at or after ``cutoff``: its last run time
    (finished, else started, else created, as last_run_fields) or its updated_at. A row with neither time is
    outside the window. updated_at does not change when a script runs, so both times are checked."""
    _, last_run_at, _ = last_run_fields(field_of(row, "last_run"))
    times = (parse_time(last_run_at), parse_time(field_of(row, "updated_at")))
    return any(when is not None and when >= cutoff for when in times)


def mark_not_scanned(obj: CivisObject, reason: str, inventory: Inventory) -> None:
    obj.scan_status = ScanStatus.NOT_SCANNED
    obj.scan_note = reason
    inventory.coverage.append(CoverageItem(obj.object_type, obj.object_id, reason))


def base_object(row: Any, object_type: ObjectType) -> CivisObject:
    object_id = field_of(row, "id")
    return CivisObject(
        object_id=object_id,
        object_type=object_type,
        name=field_of(row, "name", ""),
        url=object_url(object_type, object_id),
        archived=bool(field_of(row, "archived", False)),
        hidden=bool(field_of(row, "hidden", False)),
    )


def apply_common(ctx: InventoryContext, obj: CivisObject, detail: Any, owner_field: str = "author") -> None:
    """Name, archived and hidden flags, owner, schedule, and last run from a detail response."""
    obj.name = field_of(detail, "name", obj.name)
    obj.archived = bool(field_of(detail, "archived", obj.archived))
    obj.hidden = bool(field_of(detail, "hidden", obj.hidden))
    obj.owner_id, obj.owner_name, obj.owner_active = ctx.owner(field_of(detail, owner_field))
    obj.scheduled, obj.schedule = schedule_summary(field_of(detail, "schedule"))
    obj.last_run_id, obj.last_run_at, obj.last_run_state = last_run_fields(field_of(detail, "last_run"))


def apply_image(obj: CivisObject, image: ImageClass) -> None:
    obj.docker_image_name = image.name
    obj.docker_image_tag = image.tag
    obj.uses_default_image = image.uses_default_image
    obj.impact = image.impact
