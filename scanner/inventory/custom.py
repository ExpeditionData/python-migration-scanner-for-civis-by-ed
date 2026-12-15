"""Custom scripts created from templates.

Endpoints (docs/PLAN.md section 2): scripts.list_custom, scripts.get_custom,
templates.get_scripts, then the backing script's get_python3, get_containers,
or get_dbt. Custom scripts have no image fields; they run on their backing
script's image. If the backing script is unreadable, the custom script's
code_preview is scanned instead (decision 5) and the impact is "unknown".

Public templates (docs/PLAN.md 17.20): Civis maintains their code and images,
which are not available to customers, and Civis Support said in December 2026
that they do not use datascience-python or civis-jupyter-python3. Their backing
scripts answer HTTP 404 to customer users. When the template's ``public`` field
is True and its backing script could not be read, the custom script is
Advisory, not on the default image, partial, with PUBLIC_TEMPLATE_NOTE. A public
template whose backing script is readable is classified by its backing script.

dbt templates: Civis runs dbt inside a Python container, so a dbt-backed custom
script is inventoried like a container script when its backing script runs on
a Civis default Python image. Otherwise it is counted as not Python. The dbt
script API returns only an image tag, so it is checked as a datascience-python
tag: only a blank or "latest" tag is treated as the Civis default image
(docs/PLAN.md 17.20). On any numbered tag, such as 9.2, it is counted as not
Python.
"""

from __future__ import annotations

from typing import Any

from common.models import Impact, ObjectType, ScanStatus
from scanner.inventory.base import (
    InventoryContext,
    InventoryItem,
    apply_common,
    apply_image,
    base_object,
    classify_image,
    field_of,
    mark_not_scanned,
)

PYTHON_BACKING_TYPES = {"python3", "python", "container", "containers"}
DBT_BACKING_TYPES = {"dbt"}

_NOT_PYTHON = object()  # Returned by custom_item for scripts that cannot run Python.

# The start of the note when a template's backing script could not be read (the HTTP status follows).
BACKING_UNREADABLE = "The template's backing script could not be read."
# A fixed note with no HTTP status and no text from Civis, so these objects count only under the support summary's
# public_template reason (common/coverage_reasons.py).
PUBLIC_TEMPLATE_NOTE = ("The template is public. Civis maintains its code and image, which are not available to "
                        "customers. Scanned the code preview instead.")


class TemplateCache:
    """Many custom scripts share a template, so each template is read once. The template's ``public`` field
    (templates.get_scripts, a boolean) is kept with the cached result; it costs no extra call."""

    def __init__(self, ctx: InventoryContext):
        self.ctx = ctx
        self._cache: dict[int, tuple[str | None, Any, str | None]] = {}
        self._public: dict[int, bool] = {}

    def backing(self, template_id: int) -> tuple[str | None, Any, str | None]:
        """Returns (backing script type, backing script detail, reason it could not be read)."""
        if template_id not in self._cache:
            self._cache[template_id] = self._load(template_id)
        return self._cache[template_id]

    def is_public(self, template_id: int) -> bool:
        """True only when the template was read and its ``public`` field is True. A missing field, None, or any
        other value (such as the string "true") is not public."""
        self.backing(template_id)
        return self._public.get(template_id, False)

    def _load(self, template_id: int) -> tuple[str | None, Any, str | None]:
        client = self.ctx.client
        template, reason = self.ctx.fetch(client.templates.get_scripts, template_id)
        if template is None:
            return None, None, f"The template could not be read. {reason}"
        self._public[template_id] = field_of(template, "public") is True
        script_id = field_of(template, "script_id")
        script_type = (field_of(template, "script_type") or "").lower()
        if "python" in script_type:
            method = client.scripts.get_python3
        elif "container" in script_type:
            method = client.scripts.get_containers
        elif "dbt" in script_type:
            method = client.scripts.get_dbt
        else:
            return script_type, None, "The template's backing script is not a Python, container, or dbt script."
        detail, reason = self.ctx.fetch(method, script_id)
        if detail is None:
            return script_type, None, f"{BACKING_UNREADABLE} {reason}"
        return script_type, detail, None


def list_custom_scripts(ctx: InventoryContext) -> list:
    return ctx.list_all(ctx.client.scripts.list_custom)


def row_not_python(row: Any) -> str | None:
    """The backing script type of a list row whose template cannot run Python (SQL, R, or JavaScript), checked
    on the list row so it costs no detail call. None for a row that may run Python."""
    backing_type = (field_of(row, "backing_script_type") or "").lower()
    if backing_type and backing_type not in PYTHON_BACKING_TYPES | DBT_BACKING_TYPES:
        return backing_type
    return None


def is_not_python(item: Any) -> bool:
    """True when custom_item found a dbt-backed script that does not run on a Civis default Python image."""
    return item is _NOT_PYTHON


def custom_item(ctx: InventoryContext, row: Any, templates: TemplateCache | None = None):
    """Build one item from a list row, or from a job referenced by a workflow.

    Returns _NOT_PYTHON for a dbt-backed script that does not run on a Civis
    default Python image.
    """
    templates = templates or TemplateCache(ctx)
    obj = base_object(row, ObjectType.CUSTOM_SCRIPT)
    item = InventoryItem(obj)
    detail, reason = ctx.fetch(ctx.client.scripts.get_custom, obj.object_id)
    if detail is None:
        mark_not_scanned(obj, reason, ctx.inventory)
        return item
    apply_common(ctx, obj, detail)
    obj.template_id = field_of(detail, "from_template_id")
    item.code["code_preview"] = field_of(detail, "code_preview", "")

    problem = "The custom script has no template ID."
    backing_type, backing = None, None
    if obj.template_id is not None:
        backing_type, backing, problem = templates.backing(obj.template_id)
    if backing is None and obj.template_id is not None and templates.is_public(obj.template_id) \
            and problem.startswith(BACKING_UNREADABLE):
        obj.docker_image_name = None
        obj.docker_image_tag = None
        obj.uses_default_image = False
        obj.impact = Impact.ADVISORY
        obj.scan_status = ScanStatus.PARTIAL
        obj.scan_note = PUBLIC_TEMPLATE_NOTE
        return item
    if backing is None:
        obj.uses_default_image = None
        obj.impact = Impact.UNKNOWN
        obj.scan_status = ScanStatus.PARTIAL
        obj.scan_note = f"{problem} Scanned the code preview instead."
        return item

    obj.backing_script_id = field_of(backing, "id")
    backing_type = backing_type or ""
    if "dbt" in backing_type:
        # Only the tag is available; the image name is implied.
        image = classify_image(ObjectType.PYTHON_SCRIPT, None, field_of(backing, "docker_image_tag"))
        if not image.uses_default_image:
            return _NOT_PYTHON
        apply_image(obj, image)
        obj.git_repo = field_of(backing, "repo_http_uri")
        obj.git_ref = field_of(backing, "repo_ref") if obj.git_repo else None
        obj.git_path = field_of(field_of(backing, "dbt_project"), "project_dir") if obj.git_repo else None
    elif "python" in backing_type:
        apply_image(obj, classify_image(ObjectType.PYTHON_SCRIPT, None, field_of(backing, "docker_image_tag")))
        item.code["backing_source"] = field_of(backing, "source", "")
    else:
        apply_image(
            obj,
            classify_image(
                ObjectType.CONTAINER_SCRIPT,
                field_of(backing, "docker_image_name"),
                field_of(backing, "docker_image_tag"),
            ),
        )
        item.code["backing_docker_command"] = field_of(backing, "docker_command", "")
        obj.git_repo = field_of(backing, "repo_http_uri")
        obj.git_ref = field_of(backing, "repo_ref") if obj.git_repo else None
    return item
