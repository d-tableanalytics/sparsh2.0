"""TPSC — Team Productivity Score Card.

A monthly scorecard per business vertical, consolidated into a company scorecard. The
structure (verticals, metrics, how they combine) is configuration owned by each company,
not code: see docs/TPSC_IMPLEMENTATION_PLAN.md.

Everything here is NEW. TPSC reads other modules (TPMS forms, Leadership) through source
adapters and never writes to their collections.
"""
import re
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

# ─────────────────────────────────────────────────────────────
# Collections
# ─────────────────────────────────────────────────────────────
# Versioned per-company configuration: verticals, metrics, score tree and rules travel
# together in ONE document per version, so a vertical renamed or retired later can never
# change how an earlier month reads.
COLL_TPSC_CONFIGS = "tpsc_configs"
# Global starting points a Sparsh admin maintains. Departments are stored by NAME because
# department ids are per company; applying a template maps names onto the target company.
COLL_TPSC_TEMPLATES = "tpsc_templates"
# One cell per (company, period, vertical, metric). vertical_id is None for company-scope
# metrics (common support functions), which carry one value for every vertical.
COLL_TPSC_VALUES = "tpsc_values"
# Lifecycle of a company's month: open -> published (locked) -> reopened.
COLL_TPSC_PERIODS = "tpsc_periods"
# Frozen copy of config + inputs + result at each publish. Never updated, only added to.
COLL_TPSC_SNAPSHOTS = "tpsc_snapshots"
# Who changed what, per company.
COLL_TPSC_AUDIT = "tpsc_audit"

# ─────────────────────────────────────────────────────────────
# Vocabulary
# ─────────────────────────────────────────────────────────────
CONFIG_DRAFT = "draft"
CONFIG_ACTIVE = "active"
CONFIG_SUPERSEDED = "superseded"
CONFIG_STATUSES = {CONFIG_DRAFT, CONFIG_ACTIVE, CONFIG_SUPERSEDED}

PERIOD_OPEN = "open"
PERIOD_PUBLISHED = "published"

# A cell's status. NA is a real answer ("not applicable / no score this month") and is
# never the same as 0: the concept note averages only the scores that exist.
VALUE_OK = "ok"
VALUE_NA = "na"
VALUE_PENDING = "pending"
VALUE_STATUSES = {VALUE_OK, VALUE_NA, VALUE_PENDING}

ORIGIN_MANUAL = "manual"
ORIGIN_AUTO = "auto"
ORIGIN_OVERRIDE = "override"

SCOPE_VERTICAL = "vertical"
SCOPE_COMPANY = "company"
METRIC_SCOPES = {SCOPE_VERTICAL, SCOPE_COMPANY}

VALUE_POINTS = "points"    # entered out of the metric's max (e.g. 18 of 20)
VALUE_PERCENT = "percent"  # entered as 0-100
VALUE_TYPES = {VALUE_POINTS, VALUE_PERCENT}

# Where a metric's value comes from. Phase 1 ships these three; later modules (ORM, DRM,
# training, IDF, TPMS calendar) add an adapter and are switched on per metric.
SOURCE_MANUAL = "manual"
SOURCE_COLA_FORMS = "cola_forms"
SOURCE_LEADERSHIP = "leadership"
SOURCE_TYPES = {SOURCE_MANUAL, SOURCE_COLA_FORMS, SOURCE_LEADERSHIP}

# How a node of the score tree combines its children.
METHOD_SUM_OVER_MAX = "sum_over_max"          # Σ value ÷ Σ max × 100
METHOD_AVERAGE = "average"                    # plain mean of available children
METHOD_WEIGHTED_AVERAGE = "weighted_average"  # mean weighted by node.weights
NODE_METHODS = {METHOD_SUM_OVER_MAX, METHOD_AVERAGE, METHOD_WEIGHTED_AVERAGE}

NA_SKIP = "skip"  # average only what is available (concept note)
NA_ZERO = "zero"  # count a missing child as 0 (what the sample vertical sheets did)
NA_POLICIES = {NA_SKIP, NA_ZERO}

# How the Company TPSC is formed from the verticals.
COMPANY_FLAT_ROWS = "flat_rows"                # mean of company ORM + every Other row
COMPANY_AVG_OF_VERTICALS = "avg_of_verticals"  # mean of the verticals' TPSC
COMPANY_RECOMPUTE = "recompute"                # run the tree on the company rows
COMPANY_METHODS = {COMPANY_FLAT_ROWS, COMPANY_AVG_OF_VERTICALS, COMPANY_RECOMPUTE}

LEADERSHIP_BOTH_MONTHS = "both_months"      # a 2-month cycle's score applies to both months
LEADERSHIP_CLOSING_MONTH = "closing_month"  # only to the cycle's closing month
LEADERSHIP_MONTH_MAPPINGS = {LEADERSHIP_BOTH_MONTHS, LEADERSHIP_CLOSING_MONTH}

HOD_VISIBILITY = {"none", "own_vertical", "all"}

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def valid_period(period: Optional[str]) -> bool:
    """TPSC stores months only in the canonical 'YYYY-MM' form."""
    return bool(period) and bool(_PERIOD_RE.match(str(period)))


# ─────────────────────────────────────────────────────────────
# Request bodies. Pydantic checks types and formats; the STRUCTURE (tree, references,
# scopes) is checked by tpsc_engine.validate_config, and company references (departments,
# people) by tpsc_config_service.company_checks.
# ─────────────────────────────────────────────────────────────
KEY_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"


class SourceIn(BaseModel):
    type: str = SOURCE_MANUAL
    params: Dict[str, Any] = Field(default_factory=dict)


class VerticalIn(BaseModel):
    id: Optional[str] = Field(default=None, max_length=64)  # kept across versions; new -> generated
    code: str = Field(..., min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=1, max_length=120)
    order: int = 0
    active: bool = True
    department_ids: List[str] = Field(default_factory=list)


class MetricIn(BaseModel):
    key: str = Field(..., pattern=KEY_PATTERN)
    label: str = Field(..., min_length=1, max_length=160)
    scope: str = SCOPE_VERTICAL
    department_id: Optional[str] = None
    applies_to: Union[str, List[str]] = "all"
    value_type: str = VALUE_PERCENT
    max: float = Field(default=100.0, gt=0)
    weight: float = Field(default=1.0, ge=0)
    cap: bool = True
    source: SourceIn = Field(default_factory=SourceIn)
    entry_user_ids: List[str] = Field(default_factory=list)
    required: bool = False
    order: int = 0
    active: bool = True


class NodeIn(BaseModel):
    key: str = Field(..., pattern=KEY_PATTERN)
    label: str = Field(..., min_length=1, max_length=160)
    method: str
    children: List[str] = Field(default_factory=list)
    weights: Dict[str, float] = Field(default_factory=dict)
    na_policy: str = NA_SKIP


class FlatRowIn(BaseModel):
    key: str
    expand: bool = False


class BandIn(BaseModel):
    min: float
    label: str = Field(..., min_length=1, max_length=60)


class LeadershipRulesIn(BaseModel):
    month_mapping: str = LEADERSHIP_BOTH_MONTHS
    min_leaders: int = 3


class RulesIn(BaseModel):
    root: str = "tpsc"
    company_method: str = COMPANY_FLAT_ROWS
    flat_rows: List[FlatRowIn] = Field(default_factory=list)
    leadership: LeadershipRulesIn = Field(default_factory=LeadershipRulesIn)
    bands: List[BandIn] = Field(default_factory=list)
    decimals: int = 2
    hod_visibility: str = "none"
    client_can_configure: bool = True


class ConfigDraftIn(BaseModel):
    verticals: List[VerticalIn] = Field(default_factory=list)
    metrics: List[MetricIn] = Field(default_factory=list)
    nodes: List[NodeIn] = Field(default_factory=list)
    rules: RulesIn = Field(default_factory=RulesIn)
    note: Optional[str] = Field(default=None, max_length=500)
    # Optimistic concurrency: the draft's `updated_at` as last read. A mismatch is a 409.
    expected_updated_at: Optional[str] = None


class NewDraftIn(BaseModel):
    source: str = Field(default="active", pattern=r"^(active|default)$")
    replace: bool = False


class ActivateIn(BaseModel):
    effective_from: str
    note: Optional[str] = Field(default=None, max_length=500)


class CopyFromIn(BaseModel):
    source_company_id: str
    replace: bool = False


class TemplateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    # Build the template from this company's active configuration; without it, from the
    # built-in default structure.
    source_company_id: Optional[str] = None


class TemplateUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)


class ApplyTemplateIn(BaseModel):
    template_id: str
    replace: bool = False


class CellIn(BaseModel):
    vertical_id: Optional[str] = None  # None for a company-scope metric
    metric_key: str = Field(..., pattern=KEY_PATTERN)
    value: Optional[float] = None
    status: str = VALUE_OK
    note: Optional[str] = Field(default=None, max_length=500)
    # The cell's `updated_at` as last read; a mismatch means someone else changed it (409).
    expected_updated_at: Optional[str] = None


class EntriesIn(BaseModel):
    period: str
    cells: List[CellIn] = Field(..., min_length=1, max_length=2000)


class PublishIn(BaseModel):
    # Publishing with required cells still pending needs both of these.
    allow_incomplete: bool = False
    reason: Optional[str] = Field(default=None, max_length=500)


class ReopenIn(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500)


# ─────────────────────────────────────────────────────────────
# Indexes — provisioned at startup by app.db.mongodb._ensure_tpsc_collections
# ─────────────────────────────────────────────────────────────
TPSC_INDEXES = [
    (COLL_TPSC_CONFIGS, [("company_id", 1), ("version", 1)],
     {"unique": True, "name": "uniq_company_version"}),
    (COLL_TPSC_CONFIGS, [("company_id", 1), ("status", 1), ("effective_from", -1)],
     {"name": "company_status_effective"}),
    # At most ONE draft per company, enforced by the database: two people starting a draft
    # at the same moment get one draft and one 409, never two drafts.
    (COLL_TPSC_CONFIGS, [("company_id", 1)],
     {"unique": True, "name": "uniq_company_draft",
      "partialFilterExpression": {"status": CONFIG_DRAFT}}),
    (COLL_TPSC_TEMPLATES, [("name", 1)], {"unique": True, "name": "uniq_name"}),
    (COLL_TPSC_VALUES, [("company_id", 1), ("period", 1), ("vertical_id", 1), ("metric_key", 1)],
     {"unique": True, "name": "uniq_company_period_vertical_metric"}),
    (COLL_TPSC_PERIODS, [("company_id", 1), ("period", 1)],
     {"unique": True, "name": "uniq_company_period"}),
    (COLL_TPSC_SNAPSHOTS, [("company_id", 1), ("period", 1), ("revision", 1)],
     {"unique": True, "name": "uniq_company_period_revision"}),
    (COLL_TPSC_AUDIT, [("company_id", 1), ("at", -1)], {"name": "company_at"}),
]
