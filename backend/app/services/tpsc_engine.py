"""TPSC calculation engine — pure, deterministic, no I/O.

    compute(config, values, period=None) -> result
    validate_config(config) -> {"errors": [...], "warnings": [...]}

The score structure is a tree held in configuration (config["nodes"]); leaves are metrics.
For every vertical the tree is evaluated bottom-up over the metrics that apply to it, then
each row is consolidated into a company row, and the Company TPSC is formed by the rule in
config["rules"]["company_method"].

Rules that matter (all from the concept note unless a node says otherwise):

  * NA is not 0. A metric without an OK value is unavailable; under the `skip` policy a
    node averages only what is available. Under `zero` a gap counts as 0 — the KPI node
    uses it by default, because the concept note divides by the fixed total weightage (90)
    whatever is missing. A node with nothing available is NA under either policy.
  * A metric that does not apply to a vertical is NOT_APPLICABLE and is left out of that
    vertical entirely (neither available nor expected).
  * A node with applicable children but none available is NA with a reason — never 0.
  * Company row = mean of the verticals' available values for that row. Company-scope
    metrics (common support functions) carry one company value, used for every vertical.

Arithmetic is Decimal throughout; values are rounded only on output.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from app.models.tpsc import (
    COMPANY_AVG_OF_VERTICALS, COMPANY_FLAT_ROWS, COMPANY_METHODS, COMPANY_RECOMPUTE,
    HOD_VISIBILITY, LEADERSHIP_MONTH_MAPPINGS, METHOD_AVERAGE, METHOD_SUM_OVER_MAX,
    METHOD_WEIGHTED_AVERAGE, METRIC_SCOPES, NA_POLICIES, NA_SKIP, NA_ZERO, NODE_METHODS,
    SCOPE_COMPANY, SOURCE_TYPES, VALUE_OK, VALUE_NA, VALUE_PENDING, VALUE_POINTS, VALUE_TYPES,
)

# Result statuses
OK = "ok"
NA = "na"
NOT_APPLICABLE = "not_applicable"

# NA reasons
R_PENDING = "pending"          # no value entered / fetched yet
R_MARKED_NA = "marked_na"      # explicitly marked not applicable / no score this month
R_NO_DATA = "no_data"          # a node whose applicable children are all unavailable
R_ZERO_MAX = "zero_max"        # sum_over_max with a zero denominator
R_ZERO_WEIGHT = "zero_weight"  # weighted_average whose available weights sum to 0

HUNDRED = Decimal(100)
ZERO = Decimal(0)


# ─────────────────────────────────────────────────────────────
# Small helpers
# ─────────────────────────────────────────────────────────────
def _dec(v) -> Optional[Decimal]:
    """A finite Decimal, or None for anything that is not a number (text, bool, NaN)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v)) if not isinstance(v, Decimal) else v
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() else None


def _round(d: Optional[Decimal], decimals: int) -> Optional[float]:
    if d is None:
        return None
    q = Decimal(1).scaleb(-int(decimals))
    return float(d.quantize(q, rounding=ROUND_HALF_UP))


def _mean(values: List[Decimal]) -> Optional[Decimal]:
    return sum(values, ZERO) / Decimal(len(values)) if values else None


def _result(value=None, status=OK, reason=None, available=0, expected=0, pct=None, points=None):
    return {"value": value, "pct": pct, "points": points, "status": status, "reason": reason,
            "available": available, "expected": expected}


def band_for(value: Optional[float], bands: List[dict]) -> Optional[str]:
    """The label of the highest band whose `min` the value reaches."""
    if value is None:
        return None
    for b in sorted(bands or [], key=lambda x: float(x.get("min", 0)), reverse=True):
        try:
            if value >= float(b.get("min", 0)):
                return b.get("label")
        except (TypeError, ValueError):
            continue
    return None


# ─────────────────────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────────────────────
def validate_config(config: dict) -> dict:
    """Structural checks. Errors make the configuration unusable; warnings do not."""
    errors: List[str] = []
    warnings: List[str] = []
    config = config or {}
    verticals = config.get("verticals") or []
    metrics = config.get("metrics") or []
    nodes = config.get("nodes") or []
    rules = config.get("rules") or {}

    vids = [str(v.get("id") or "") for v in verticals]
    if any(not v for v in vids):
        errors.append("Every vertical needs an id")
    if len(set(vids)) != len(vids):
        errors.append("Vertical ids must be unique")
    codes = [str(v.get("code") or "").strip().upper() for v in verticals if v.get("code")]
    if len(set(codes)) != len(codes):
        errors.append("Vertical codes must be unique")
    if not [v for v in verticals if v.get("active", True)]:
        warnings.append("No active vertical: nothing will be scored")

    mkeys = [str(m.get("key") or "") for m in metrics]
    if any(not k for k in mkeys):
        errors.append("Every metric needs a key")
    if len(set(mkeys)) != len(mkeys):
        errors.append("Metric keys must be unique")
    known_vids = set(vids)
    for m in metrics:
        k = m.get("key")
        if m.get("scope", "vertical") not in METRIC_SCOPES:
            errors.append(f"Metric '{k}': unknown scope '{m.get('scope')}'")
        if m.get("value_type", "percent") not in VALUE_TYPES:
            errors.append(f"Metric '{k}': unknown value_type '{m.get('value_type')}'")
        mx = _dec(m.get("max"))
        if mx is None or mx <= 0:
            errors.append(f"Metric '{k}': max must be a positive number")
        src = (m.get("source") or {}).get("type", "manual")
        if src not in SOURCE_TYPES:
            errors.append(f"Metric '{k}': unknown source '{src}'")
        applies = m.get("applies_to", "all")
        if applies != "all":
            if not isinstance(applies, list) or not applies:
                errors.append(f"Metric '{k}': applies_to must be 'all' or a non-empty list of vertical ids")
            else:
                unknown = [a for a in applies if str(a) not in known_vids]
                if unknown:
                    errors.append(f"Metric '{k}': applies_to names unknown vertical(s) {unknown}")
                if m.get("scope") == SCOPE_COMPANY:
                    errors.append(f"Metric '{k}': a company-scope metric applies to every vertical")

    nkeys = [str(n.get("key") or "") for n in nodes]
    if any(not k for k in nkeys):
        errors.append("Every node needs a key")
    if len(set(nkeys)) != len(nkeys):
        errors.append("Node keys must be unique")
    clash = set(nkeys) & set(mkeys)
    if clash:
        errors.append(f"Keys used by both a node and a metric: {sorted(clash)}")

    all_keys = set(nkeys) | set(mkeys)
    metric_by_key = {m.get("key"): m for m in metrics}
    parents: Dict[str, str] = {}
    for n in nodes:
        k = n.get("key")
        method = n.get("method")
        if method not in NODE_METHODS:
            errors.append(f"Node '{k}': unknown method '{method}'")
        if n.get("na_policy", NA_SKIP) not in NA_POLICIES:
            errors.append(f"Node '{k}': unknown na_policy '{n.get('na_policy')}'")
        children = n.get("children") or []
        if not children:
            errors.append(f"Node '{k}' has no children")
        for c in children:
            if c not in all_keys:
                errors.append(f"Node '{k}': child '{c}' is neither a metric nor a node")
            elif c in parents:
                errors.append(f"'{c}' belongs to both '{parents[c]}' and '{k}' (it would count twice)")
            else:
                parents[c] = k
        for wk, wv in (n.get("weights") or {}).items():
            if wk not in children:
                errors.append(f"Node '{k}': weight for '{wk}', which is not one of its children")
            w = _dec(wv)
            if w is None or w < 0:
                errors.append(f"Node '{k}': weight for '{wk}' must be a number >= 0")

    node_by_key = {n.get("key"): n for n in nodes}
    root = rules.get("root")
    if root not in node_by_key:
        errors.append(f"Root '{root}' is not a node")
    else:
        # Cycle check + reachability, by DFS from the root.
        state: Dict[str, int] = {}
        reached = set()

        def visit(key):
            if state.get(key) == 1:
                errors.append(f"The score tree has a cycle through '{key}'")
                return
            if state.get(key) == 2:
                return
            state[key] = 1
            reached.add(key)
            for c in (node_by_key.get(key) or {}).get("children") or []:
                if c in node_by_key:
                    visit(c)
                else:
                    reached.add(c)
            state[key] = 2

        visit(root)
        for k in nkeys:
            if k not in reached:
                warnings.append(f"Node '{k}' is not reachable from the root and is ignored")
        for m in metrics:
            if m.get("active", True) and m.get("key") not in reached:
                warnings.append(f"Metric '{m.get('key')}' is not part of the score tree")

    for n in nodes:
        if n.get("method") == METHOD_SUM_OVER_MAX:
            for c in n.get("children") or []:
                m = metric_by_key.get(c)
                if m is not None and m.get("value_type") != VALUE_POINTS:
                    warnings.append(f"Node '{n.get('key')}' adds up '{c}', which is a percent; "
                                    "it is converted to points of its max")

    if rules.get("company_method", COMPANY_FLAT_ROWS) not in COMPANY_METHODS:
        errors.append(f"Unknown company_method '{rules.get('company_method')}'")
    for item in rules.get("flat_rows") or []:
        k = (item or {}).get("key")
        if k not in all_keys:
            errors.append(f"flat_rows names unknown key '{k}'")
        elif item.get("expand") and k not in node_by_key:
            errors.append(f"flat_rows expands '{k}', which is not a node")
    dec = rules.get("decimals", 2)
    if not isinstance(dec, int) or isinstance(dec, bool) or not 0 <= dec <= 6:
        errors.append("decimals must be an integer between 0 and 6")
    ls = rules.get("leadership") or {}
    if ls.get("month_mapping", "both_months") not in LEADERSHIP_MONTH_MAPPINGS:
        errors.append(f"Unknown leadership month_mapping '{ls.get('month_mapping')}'")
    ml = ls.get("min_leaders", 3)
    if not isinstance(ml, int) or isinstance(ml, bool) or ml < 1:
        errors.append("leadership.min_leaders must be an integer >= 1")
    if rules.get("hod_visibility", "none") not in HOD_VISIBILITY:
        errors.append(f"Unknown hod_visibility '{rules.get('hod_visibility')}'")
    for b in rules.get("bands") or []:
        if _dec((b or {}).get("min")) is None or not (b or {}).get("label"):
            errors.append("Every band needs a numeric min and a label")

    return {"errors": errors, "warnings": warnings}


# ─────────────────────────────────────────────────────────────
# Evaluation
# ─────────────────────────────────────────────────────────────
def _index_values(values: Iterable[dict]) -> Dict[Tuple[Optional[str], str], dict]:
    out = {}
    for c in values or []:
        vid = c.get("vertical_id")
        out[(str(vid) if vid not in (None, "") else None, str(c.get("metric_key")))] = c
    return out


def _metric_applies(metric: dict, vertical_id: Optional[str]) -> bool:
    if not metric.get("active", True):
        return False
    if metric.get("scope") == SCOPE_COMPANY or vertical_id is None:
        return True
    applies = metric.get("applies_to", "all")
    return applies == "all" or vertical_id in [str(a) for a in applies or []]


def _metric_from_cell(metric: dict, cell: Optional[dict]) -> dict:
    """A metric's result from its stored cell (value in the metric's own unit)."""
    mx = _dec(metric.get("max")) or HUNDRED
    status = (cell or {}).get("status", VALUE_PENDING)
    value = _dec((cell or {}).get("value"))
    if cell is None or status == VALUE_PENDING or (status == VALUE_OK and value is None):
        return _result(status=NA, reason=R_PENDING, expected=1)
    if status == VALUE_NA:
        return _result(status=NA, reason=R_MARKED_NA, expected=1)
    if status != VALUE_OK:
        return _result(status=NA, reason=R_PENDING, expected=1)
    if metric.get("cap", True) and value > mx:
        value = mx
    return _metric_from_value(metric, value, mx)


def _metric_from_value(metric: dict, value: Decimal, mx: Optional[Decimal] = None) -> dict:
    mx = mx or _dec(metric.get("max")) or HUNDRED
    if metric.get("value_type") == VALUE_POINTS:
        points, pct = value, value / mx * HUNDRED
    else:
        points, pct = value * mx / HUNDRED, value
    return _result(value=value, pct=pct, points=points, status=OK, available=1, expected=1)


class _Tree:
    """Evaluates the configured tree for one scope (a vertical, or the company)."""

    def __init__(self, config: dict, metric_result: Callable[[dict], dict]):
        self.metrics = {m["key"]: m for m in config.get("metrics") or []}
        self.nodes = {n["key"]: n for n in config.get("nodes") or []}
        self.metric_result = metric_result
        self.memo: Dict[str, dict] = {}

    def eval(self, key: str) -> dict:
        if key in self.memo:
            return self.memo[key]
        if key in self.metrics:
            res = self.metric_result(self.metrics[key])
        else:
            res = self._node(self.nodes[key])
        self.memo[key] = res
        return res

    def _node(self, node: dict) -> dict:
        children = [(c, self.eval(c)) for c in node.get("children") or []]
        applicable = [(c, r) for c, r in children if r["status"] != NOT_APPLICABLE]
        if not applicable:
            return _result(status=NOT_APPLICABLE)
        available = [(c, r) for c, r in applicable if r["status"] == OK]
        counts = {"available": len(available), "expected": len(applicable)}
        # Nothing to score is NA under either policy: `zero` decides how a PARTLY filled
        # node treats its gaps, it must not turn an empty month into a score of 0.
        if not available:
            return _result(status=NA, reason=R_NO_DATA, **counts)
        zero = node.get("na_policy", NA_SKIP) == NA_ZERO
        considered = applicable if zero else available

        method = node.get("method")
        if method == METHOD_SUM_OVER_MAX:
            num = den = ZERO
            for c, r in considered:
                if c in self.metrics:
                    mx = _dec(self.metrics[c].get("max")) or HUNDRED
                    num += r["points"] if r["status"] == OK else ZERO
                else:
                    mx = HUNDRED
                    num += r["value"] if r["status"] == OK else ZERO
                den += mx
            if den == 0:
                return _result(status=NA, reason=R_ZERO_MAX, **counts)
            return _result(value=num / den * HUNDRED, **counts)

        def score(c, r):
            if r["status"] != OK:
                return ZERO
            return r["pct"] if c in self.metrics else r["value"]

        if method == METHOD_WEIGHTED_AVERAGE:
            weights = node.get("weights") or {}
            num = den = ZERO
            for c, r in considered:
                w = _dec(weights.get(c, 1)) or ZERO
                num += w * score(c, r)
                den += w
            if den == 0:
                return _result(status=NA, reason=R_ZERO_WEIGHT, **counts)
            return _result(value=num / den, **counts)

        # METHOD_AVERAGE
        return _result(value=_mean([score(c, r) for c, r in considered]), **counts)


def _post_order(config: dict) -> List[Tuple[str, int, Optional[str]]]:
    """(key, depth, parent) for every key reachable from the root, children before their
    parent — the order the sample sheet reads in (KPI rows, then KPI Score, …)."""
    nodes = {n["key"]: n for n in config.get("nodes") or []}
    out: List[Tuple[str, int, Optional[str]]] = []
    seen = set()

    def walk(key, depth, parent):
        if key in seen:
            return
        seen.add(key)
        for c in (nodes.get(key) or {}).get("children") or []:
            walk(c, depth + 1, key)
        out.append((key, depth, parent))

    walk((config.get("rules") or {}).get("root"), 0, None)
    return out


def compute(config: dict, values: Iterable[dict], period: Optional[str] = None) -> dict:
    """Score every active vertical and the company for one period.

    `values` are cells shaped like tpsc_values documents:
    {"vertical_id": str | None, "metric_key": str, "value": number | None, "status": ok|na|pending}
    """
    check = validate_config(config)
    if check["errors"]:
        raise ValueError("Invalid TPSC configuration: " + "; ".join(check["errors"]))

    rules = config.get("rules") or {}
    decimals = int(rules.get("decimals", 2))
    bands = rules.get("bands") or []
    root = rules["root"]
    cells = _index_values(values)
    metrics = {m["key"]: m for m in config.get("metrics") or []}
    nodes = {n["key"]: n for n in config.get("nodes") or []}
    order = _post_order(config)
    verticals = sorted([v for v in config.get("verticals") or [] if v.get("active", True)],
                       key=lambda v: (v.get("order", 0), str(v.get("name") or "")))

    def out(res: dict) -> dict:
        return {**res,
                "value": _round(res["value"], decimals),
                "pct": _round(res["pct"], decimals),
                "points": _round(res["points"], decimals)}

    # ── Per vertical ─────────────────────────────────────────
    vertical_trees: Dict[str, _Tree] = {}
    vertical_out = []
    for v in verticals:
        vid = str(v["id"])

        def metric_result(m, vid=vid):
            if not _metric_applies(m, vid):
                return _result(status=NOT_APPLICABLE)
            key = (None if m.get("scope") == SCOPE_COMPANY else vid, m["key"])
            return _metric_from_cell(m, cells.get(key))

        tree = _Tree(config, metric_result)
        vertical_trees[vid] = tree
        results = {k: tree.eval(k) for k, _d, _p in order}
        score = results[root]["value"] if results[root]["status"] == OK else None
        vertical_out.append({
            "id": vid, "code": v.get("code"), "name": v.get("name"),
            "results": {k: out(r) for k, r in results.items()},
            "score": _round(score, decimals),
            "band": band_for(_round(score, decimals), bands),
        })

    # ── Company rows: mean of the verticals' available values ─
    company_rows: Dict[str, dict] = {}
    for key, _d, _p in order:
        if key in metrics and metrics[key].get("scope") == SCOPE_COMPANY:
            m = metrics[key]
            company_rows[key] = (_metric_from_cell(m, cells.get((None, key)))
                                 if m.get("active", True) else _result(status=NOT_APPLICABLE))
            continue
        per_v = [vertical_trees[str(v["id"])].eval(key) for v in verticals]
        applicable = [r for r in per_v if r["status"] != NOT_APPLICABLE]
        ok = [r for r in applicable if r["status"] == OK]
        if not applicable:
            company_rows[key] = _result(status=NOT_APPLICABLE)
        elif not ok:
            company_rows[key] = _result(status=NA, reason=R_NO_DATA, expected=len(applicable))
        elif key in metrics:
            res = _metric_from_value(metrics[key], _mean([r["value"] for r in ok]))
            res.update(available=len(ok), expected=len(applicable))
            company_rows[key] = res
        else:
            company_rows[key] = _result(value=_mean([r["value"] for r in ok]),
                                        available=len(ok), expected=len(applicable))

    # ── Company TPSC ──────────────────────────────────────────
    method = rules.get("company_method", COMPANY_FLAT_ROWS)
    if method == COMPANY_AVG_OF_VERTICALS:
        per_v = [vertical_trees[str(v["id"])].eval(root) for v in verticals]
        ok = [r["value"] for r in per_v if r["status"] == OK]
        company_score = _mean(ok)
        basis = {"available": len(ok), "expected": len([r for r in per_v if r["status"] != NOT_APPLICABLE])}
    elif method == COMPANY_RECOMPUTE:
        def company_metric(m):
            r = company_rows.get(m["key"])
            return r if r is not None else _result(status=NOT_APPLICABLE)
        tree = _Tree(config, company_metric)
        r = tree.eval(root)
        company_score = r["value"] if r["status"] == OK else None
        basis = {"available": r["available"], "expected": r["expected"]}
    else:  # COMPANY_FLAT_ROWS
        keys: List[str] = []
        for item in rules.get("flat_rows") or [{"key": c} for c in nodes[root]["children"]]:
            if item.get("expand") and item["key"] in nodes:
                keys.extend(nodes[item["key"]]["children"])
            else:
                keys.append(item["key"])
        rows = [(k, company_rows.get(k) or _result(status=NOT_APPLICABLE)) for k in keys]
        applicable = [(k, r) for k, r in rows if r["status"] != NOT_APPLICABLE]
        ok = [(r["pct"] if k in metrics else r["value"]) for k, r in applicable if r["status"] == OK]
        company_score = _mean(ok)
        basis = {"available": len(ok), "expected": len(applicable), "rows": keys}

    # The company's root row IS the Company TPSC. Left as the mean of the verticals' roots
    # it would disagree with company.score whenever company_method is not avg_of_verticals,
    # and a screen or export showing the row would contradict the headline number.
    company_rows[root] = (_result(value=company_score, available=basis["available"],
                                  expected=basis["expected"])
                          if company_score is not None else
                          _result(status=NA, reason=R_NO_DATA, expected=basis["expected"]))
    company_score_r = _round(company_score, decimals)
    rows_meta = []
    for key, depth, parent in order:
        if key in metrics:
            m = metrics[key]
            rows_meta.append({"key": key, "label": m.get("label") or key, "kind": "metric",
                              "depth": depth, "parent": parent, "scope": m.get("scope"),
                              "value_type": m.get("value_type"), "max": m.get("max"),
                              "department_id": m.get("department_id")})
        else:
            n = nodes[key]
            rows_meta.append({"key": key, "label": n.get("label") or key, "kind": "node",
                              "depth": depth, "parent": parent, "method": n.get("method")})

    return {
        "period": period,
        "config_version": config.get("version"),
        "root": root,
        "bands": bands,
        "rows": rows_meta,
        "verticals": vertical_out,
        "company": {
            "results": {k: out(r) for k, r in company_rows.items()},
            "score": company_score_r,
            "band": band_for(company_score_r, bands),
            "method": method,
            "basis": basis,
        },
        "warnings": check["warnings"],
    }
