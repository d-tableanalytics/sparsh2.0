"""TPSC default structure — the concept note expressed as configuration.

This is a starting point, not a rule: a company's admin or MD changes any of it. Department
metrics are company-specific (they come from the company's own department master), so the
default carries none; `add_department_metric` appends one and wires it into the Other node.

KPI maxima are a PLACEHOLDER that totals the sample sheet's 90 — the per-KPI split has not
been confirmed by the client (see docs/TPSC_IMPLEMENTATION_PLAN.md §8).
"""
import copy
import re
from typing import List, Optional

from app.models.tpsc import (
    COMPANY_FLAT_ROWS, LEADERSHIP_BOTH_MONTHS, METHOD_AVERAGE, METHOD_SUM_OVER_MAX,
    METHOD_WEIGHTED_AVERAGE, NA_SKIP, NA_ZERO, SCOPE_COMPANY, SCOPE_VERTICAL, SOURCE_COLA_FORMS,
    SOURCE_LEADERSHIP, SOURCE_MANUAL, VALUE_PERCENT, VALUE_POINTS,
)

NODE_KPI, NODE_COLA, NODE_ORM, NODE_OTHER, NODE_TPSC = "kpi", "cola", "orm", "other", "tpsc"


def _metric(key, label, *, scope=SCOPE_VERTICAL, value_type=VALUE_PERCENT, max_=100.0,
            source=SOURCE_MANUAL, params=None, order=0, required=False):
    return {
        "key": key, "label": label, "scope": scope, "department_id": None,
        "applies_to": "all", "value_type": value_type, "max": float(max_), "weight": 1.0,
        "cap": True, "source": {"type": source, "params": params or {}},
        "entry_user_ids": [], "required": required, "order": order, "active": True,
    }


DEFAULT_METRICS: List[dict] = [
    # Organisational KPI — points out of each KPI's max; Σ max = 90 (placeholder split).
    _metric("kpi_csi", "Customer Satisfaction Index", value_type=VALUE_POINTS, max_=10, order=10),
    _metric("kpi_cost", "Cost Adherence Index (EBITDA)", value_type=VALUE_POINTS, max_=20, order=20),
    _metric("kpi_tei", "Team Engagement Index", value_type=VALUE_POINTS, max_=10, order=30),
    _metric("kpi_revenue", "Revenue Targeted Vs Achieved", value_type=VALUE_POINTS, max_=20, order=40),
    _metric("kpi_process", "Process Score", value_type=VALUE_POINTS, max_=30, order=50),
    # COLA / OD — each 0-100.
    _metric("cola_leadership", "Leadership Score", source=SOURCE_LEADERSHIP, order=60),
    _metric("cola_culture", "Culture Score", source=SOURCE_COLA_FORMS,
            params={"form_type": "culture"}, order=70),
    _metric("cola_ownership", "Ownership Score", source=SOURCE_COLA_FORMS,
            params={"form_type": "ownership"}, order=80),
    _metric("cola_accountability", "Accountability Score", source=SOURCE_COLA_FORMS,
            params={"form_type": "accountability"}, order=90),
    # Team, departmental and support scores — each 0-100.
    _metric("team_development", "Team Development Score (Training) %", order=100),
    _metric("drm_accounts", "Accounts DRM Score (Common)", scope=SCOPE_COMPANY, order=900),
    _metric("drm_hr", "HR DRM Score (Common)", scope=SCOPE_COMPANY, order=910),
    _metric("drm_it", "IT DRM Score (Common)", scope=SCOPE_COMPANY, order=920),
]

DEFAULT_NODES: List[dict] = [
    {"key": NODE_KPI, "label": "KPI Score", "method": METHOD_SUM_OVER_MAX,
     "children": ["kpi_csi", "kpi_cost", "kpi_tei", "kpi_revenue", "kpi_process"],
     # "Total of 5 KPI scores ÷ 90": the denominator is the full weightage even when a KPI
     # has no score, which is also how the sample sheet computes it (CBL Jun 49.7/90).
     "weights": {}, "na_policy": NA_ZERO},
    {"key": NODE_COLA, "label": "COLA / OD Score", "method": METHOD_AVERAGE,
     "children": ["cola_leadership", "cola_culture", "cola_ownership", "cola_accountability"],
     "weights": {}, "na_policy": NA_SKIP},
    {"key": NODE_ORM, "label": "ORM Score", "method": METHOD_WEIGHTED_AVERAGE,
     "children": [NODE_KPI, NODE_COLA], "weights": {NODE_KPI: 1, NODE_COLA: 1},
     "na_policy": NA_SKIP},
    {"key": NODE_OTHER, "label": "Other Score", "method": METHOD_AVERAGE,
     "children": ["team_development", "drm_accounts", "drm_hr", "drm_it"],
     "weights": {}, "na_policy": NA_SKIP},
    {"key": NODE_TPSC, "label": "Team Productivity Score", "method": METHOD_WEIGHTED_AVERAGE,
     "children": [NODE_ORM, NODE_OTHER], "weights": {NODE_ORM: 1, NODE_OTHER: 1},
     "na_policy": NA_SKIP},
]

DEFAULT_RULES: dict = {
    "root": NODE_TPSC,
    "company_method": COMPANY_FLAT_ROWS,
    # Company TPSC under flat_rows = mean of the company ORM row and every Other row.
    "flat_rows": [{"key": NODE_ORM, "expand": False}, {"key": NODE_OTHER, "expand": True}],
    "leadership": {"month_mapping": LEADERSHIP_BOTH_MONTHS, "min_leaders": 3},
    "bands": [{"min": 85, "label": "Excellent"}],
    "decimals": 2,
    "hod_visibility": "none",
    "client_can_configure": True,
}


def default_structure() -> dict:
    """A fresh copy of the default metrics, nodes and rules (no verticals)."""
    return {
        "verticals": [],
        "metrics": copy.deepcopy(DEFAULT_METRICS),
        "nodes": copy.deepcopy(DEFAULT_NODES),
        "rules": copy.deepcopy(DEFAULT_RULES),
    }


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")


def add_department_metric(config: dict, label: str, applies_to, *,
                          department_id: Optional[str] = None, key: Optional[str] = None,
                          node_key: str = NODE_OTHER, order: Optional[int] = None) -> dict:
    """Append a department score metric (0-100, manual) and wire it into `node_key`.

    The metric is placed before the common support-function metrics in that node, matching
    the sheet's order. Returns the metric.
    """
    key = key or f"dept_{slug(label)}"
    if any(m.get("key") == key for m in config.get("metrics") or []):
        raise ValueError(f"Metric key '{key}' already exists")
    existing = [m for m in config["metrics"] if m["key"].startswith("dept_")]
    metric = _metric(key, label, order=order if order is not None else 200 + 10 * len(existing))
    metric["applies_to"] = applies_to
    metric["department_id"] = department_id
    config["metrics"].append(metric)

    node = next(n for n in config["nodes"] if n["key"] == node_key)
    commons = [i for i, c in enumerate(node["children"]) if c.startswith("drm_")]
    node["children"].insert(commons[0] if commons else len(node["children"]), key)
    return metric
