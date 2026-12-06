"""Pydantic models for runbook procedures, and validation of the raw data.

`Procedure` mirrors the existing JSON schema exactly (same 10 field names and
types). Validation is strict: unknown fields, missing fields and wrong types
are errors, so a bad data file stops the API at startup instead of serving
partial or malformed procedures.
"""

from collections import Counter
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


# A string that must contain something other than whitespace. The value is
# returned unchanged (not stripped) so the API never rewrites content.
NonBlankStr = Annotated[str, AfterValidator(_not_blank)]

TBD_NOTE = (
    'The literal value "TBD" means the owner has not defined this yet. '
    "Clients must treat it as undefined and escalate rather than guess."
)

# rb-03 from the README; used as the documented example in /api/docs.
PROCEDURE_EXAMPLE: dict[str, Any] = {
    "id": "rb-03",
    "title": "Multicast Packets Dropping on One Port",
    "category": "Multicast, Timing & Hardware",
    "severity": "Medium",
    "symptom": (
        "Multicast traffic through one switch port is dropped. A downstream system "
        "or monitor goes blind and the port's discard counter climbs steadily."
    ),
    "keywords": ["multicast", "port", "discards", "buffer", "dropped packets", "monitoring gap"],
    "checks": [
        "Check input discards and errors on the port. Note whether they are increasing.",
        "Check whether only multicast through that port is affected and other traffic is fine.",
        "Compare the hardware model and software version with the vendor's known-issue list "
        "for stuck buffers or input drops.",
        "Check whether the same traffic arrives cleanly through another path.",
    ],
    "resolution": [
        "If the port carries only this traffic and a redundant path exists, the on-call engineer "
        "may shut the interface so traffic uses the other path.",
        "Confirm the downstream system or monitor recovers.",
        "Open a vendor case citing the known issue.",
        "Follow-up: schedule the software upgrade the vendor names as the fix.",
    ],
    "escalate_if": [
        "There is no redundant path for the traffic.",
        "Discards continue after the port is shut or on other ports.",
        "Include: switch, port, counter values over time, hardware model and software version.",
    ],
    "escalate_to": "On-call network engineer",
}


class Procedure(BaseModel):
    """One runbook procedure: how to recognize an issue, check it, fix it, or escalate it."""

    # extra="forbid": unknown fields are errors. strict=True: no type coercion
    # (a number is not silently turned into a string, a string is not a list).
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        json_schema_extra={"examples": [PROCEDURE_EXAMPLE]},
    )

    id: str = Field(
        pattern=r"^rb-\d+$",
        description="Stable unique id, format `rb-NN`. Never reused; links depend on it.",
        examples=["rb-03"],
    )
    title: NonBlankStr = Field(description="Short name describing the symptom.")
    category: NonBlankStr = Field(
        description="Grouping used for filtering. See GET /api/v1/categories for the current list."
    )
    severity: NonBlankStr = Field(
        description=f"Impact level, currently `Critical`, `High` or `Medium`. {TBD_NOTE}"
    )
    symptom: NonBlankStr = Field(description="What the operator sees when this issue occurs.")
    keywords: list[str] = Field(
        description="Lowercase search terms people are likely to type. Not displayed."
    )
    checks: list[str] = Field(
        description="Things to confirm before acting, in order. Read-only diagnostics."
    )
    resolution: list[str] = Field(
        description=(
            "Steps to resolve, in order. The list ends with one or more steps starting "
            "with `Follow-up:` (actions after service is restored)."
        )
    )
    escalate_if: list[str] = Field(
        description=(
            "Stop and escalate when any of these is true. The last item starts with "
            f"`Include:` and lists what to hand over. {TBD_NOTE}"
        )
    )
    escalate_to: NonBlankStr = Field(
        description=f"Who to escalate to, e.g. `On-call network engineer`. {TBD_NOTE}"
    )


SUMMARY_FIELDS = ("id", "title", "category", "severity", "symptom")


class ProcedureSummary(BaseModel):
    """The fields needed to list and choose a procedure. Fetch the full
    procedure (checks, resolution, escalation) with GET /api/v1/procedures/{id}."""

    model_config = ConfigDict(
        json_schema_extra={"examples": [{k: PROCEDURE_EXAMPLE[k] for k in SUMMARY_FIELDS}]}
    )

    id: str = Field(description="Procedure id; pass it to GET /api/v1/procedures/{id}.")
    title: str = Field(description="Short name describing the symptom.")
    category: str = Field(description="Grouping used for filtering.")
    severity: str = Field(description=f"Impact level. {TBD_NOTE}")
    symptom: str = Field(description="What the operator sees when this issue occurs.")

    @classmethod
    def from_procedure(cls, procedure: "Procedure") -> "ProcedureSummary":
        return cls.model_validate(procedure.model_dump(include=set(SUMMARY_FIELDS)))


class ProcedurePage(BaseModel):
    """One page of procedure search results."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [{k: PROCEDURE_EXAMPLE[k] for k in SUMMARY_FIELDS}],
                    "total": 1,
                    "limit": 20,
                    "offset": 0,
                }
            ]
        }
    )

    items: list[ProcedureSummary] = Field(
        description="Matching procedures for this page. Best match first when `q` is given, otherwise id order."
    )
    total: int = Field(ge=0, description="Number of matching procedures across all pages.")
    limit: int = Field(description="Page size used for this response.")
    offset: int = Field(description="Number of matching procedures skipped before this page.")


class Health(BaseModel):
    """Service status, including which data source is in use and whether it is reachable.
    Never includes connection details."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"status": "ok", "procedures": 19, "version": "1.0.0", "repository": "json", "database": "not_used"},
                {"status": "ok", "procedures": 19, "version": "1.0.0", "repository": "oracle", "database": "ok"},
            ]
        }
    )

    status: str = Field(description='"ok", or "unavailable" (HTTP 503) when the database cannot be reached.')
    procedures: int | None = Field(description="Number of procedures available, or null if the database is unreachable.")
    version: str = Field(description="API version.")
    repository: str = Field(description='Data source in use: "json" or "oracle".')
    database: str = Field(
        description='Database reachability: "not_used" (json repository), "ok" or "unreachable".'
    )


class ErrorBody(BaseModel):
    code: str = Field(
        description=(
            "Stable machine-readable code: `procedure_not_found`, `not_found`, "
            "`method_not_allowed`, `validation_error`, `database_unavailable`, `http_error` "
            "or `internal_error`."
        )
    )
    message: str = Field(description="Human-readable explanation.")
    details: Any = Field(
        default=None, description="Extra context, e.g. the invalid parameters for `validation_error`."
    )


class ErrorResponse(BaseModel):
    """Every error response from the API has this shape."""

    error: ErrorBody


class CategoryCount(BaseModel):
    """A category and how many procedures it holds."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "BGP & Routing", "count": 4}]})

    name: str = Field(description="Category name, usable as the `category` filter on GET /procedures.")
    count: int = Field(ge=0, description="Number of procedures in this category.")


class ProcedureDataError(Exception):
    """The procedure data is invalid. `problems` lists every issue found."""

    def __init__(self, source: str, problems: list[str]):
        self.source = source
        self.problems = problems
        lines = "\n".join(f"  - {p}" for p in problems)
        super().__init__(f"Invalid procedure data in {source} ({len(problems)} problem(s)):\n{lines}")


def parse_procedures(raw: Any, source: str = "procedure data") -> list[Procedure]:
    """Validate raw decoded JSON and return Procedures.

    Collects every problem across all records (not just the first) and raises
    one ProcedureDataError listing them, so a single run shows everything to fix.
    """
    if not isinstance(raw, list):
        raise ProcedureDataError(source, [f"top level must be a JSON array, got {type(raw).__name__}"])

    procedures: list[Procedure] = []
    problems: list[str] = []
    for index, record in enumerate(raw):
        label = f"record {index}"
        if isinstance(record, dict) and isinstance(record.get("id"), str):
            label += f" ({record['id']})"
        try:
            procedures.append(Procedure.model_validate(record))
        except ValidationError as exc:
            for err in exc.errors():
                field = ".".join(str(part) for part in err["loc"]) or "(record)"
                problems.append(f"{label}: {field}: {err['msg']}")

    counts = Counter(p.id for p in procedures)
    for proc_id, n in sorted(counts.items()):
        if n > 1:
            problems.append(f"duplicate id {proc_id!r} appears {n} times")

    if problems:
        raise ProcedureDataError(source, problems)
    return procedures
