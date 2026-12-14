"""TPSC — Team Productivity Score Card.

A monthly scorecard per business vertical, consolidated into a company scorecard. The
structure (verticals, metrics, how they combine) is configuration owned by each company,
not code: see docs/TPSC_IMPLEMENTATION_PLAN.md.

Everything here is NEW. TPSC reads other modules (TPMS forms, Leadership) through source
adapters and never writes to their collections.
"""
import re
from typing import Optional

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
# Indexes — provisioned at startup by app.db.mongodb._ensure_tpsc_collections
# ─────────────────────────────────────────────────────────────
TPSC_INDEXES = [
    (COLL_TPSC_CONFIGS, [("company_id", 1), ("version", 1)],
     {"unique": True, "name": "uniq_company_version"}),
    (COLL_TPSC_CONFIGS, [("company_id", 1), ("status", 1), ("effective_from", -1)],
     {"name": "company_status_effective"}),
    (COLL_TPSC_TEMPLATES, [("name", 1)], {"unique": True, "name": "uniq_name"}),
    (COLL_TPSC_VALUES, [("company_id", 1), ("period", 1), ("vertical_id", 1), ("metric_key", 1)],
     {"unique": True, "name": "uniq_company_period_vertical_metric"}),
    (COLL_TPSC_PERIODS, [("company_id", 1), ("period", 1)],
     {"unique": True, "name": "uniq_company_period"}),
    (COLL_TPSC_SNAPSHOTS, [("company_id", 1), ("period", 1), ("revision", 1)],
     {"unique": True, "name": "uniq_company_period_revision"}),
    (COLL_TPSC_AUDIT, [("company_id", 1), ("at", -1)], {"name": "company_at"}),
]
