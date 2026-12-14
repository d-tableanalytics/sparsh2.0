"""TPSC — M2 calculation engine, pinned to the client's sample workbook.

Inputs are transcribed from "Team Productivity Score Card (TPSC) (1) (1).xls":
the "TPSC" sheet (per-vertical KPI, COLA, training and department rows, Jun-Sep 2026) and
the "Company" sheet (common support-function DRM rows). Expected values are the workbook's
own results wherever the workbook computes them consistently; where it does not (see
docs/TPSC_IMPLEMENTATION_PLAN.md §2.2) the expectation is worked out by hand and says so.

Pure: no database.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_engine.py
"""
import copy

from app.services.hrms.tests.test_phase2_employee import check, results, section

from app.models import tpsc as M
from app.services import tpsc_defaults as D
from app.services.tpsc_engine import (
    NA, NOT_APPLICABLE, OK, R_MARKED_NA, R_NO_DATA, R_PENDING, band_for, compute,
    validate_config,
)

MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09"]
V = ["mld", "cbl", "spm"]
X = "NA"  # a cell the sheet shows as NA / blank / text

# metric key -> {vertical: [Jun, Jul, Aug, Sep]}   (TPSC sheet)
DATA = {
    "kpi_csi": {"mld": [10, 10, 10, 10], "cbl": [10, 10, 10, 10], "spm": [10, 10, 10, 10]},
    "kpi_cost": {"mld": [11.42, 3.5, 5.0, 20.37], "cbl": [X, 1.75, 0.0, 0.0], "spm": [3.62, 0.0, 0.0, 13.61]},
    "kpi_tei": {"mld": [10, 10, 9.6, 9.76], "cbl": [10, 10, 10, 10], "spm": [10, 10, 10, 10]},
    "kpi_revenue": {"mld": [20, 20, 20, 7.92], "cbl": [20, 20, 20, 20], "spm": [19.1, 6.4, 8.31, 20]},
    # SPM Jul-Sep hold text ("Sparsh team working on new process…") — no score.
    "kpi_process": {"mld": [10, 10, 10, 10], "cbl": [9.7, 10, 10, 10], "spm": [6.37, X, X, X]},
    "cola_leadership": {"mld": [X, 64, 64, X], "cbl": [X, 60, 60, X], "spm": [X, 81.6, 81.6, X]},
    "cola_culture": {"mld": [X, 86, 68, 80], "cbl": [X, 90, 70, 72], "spm": [X, 72, 58, 72]},
    "cola_ownership": {"mld": [X, 78, 78, 78], "cbl": [X, 98, 73, 82], "spm": [X, 72, 54.8, 64]},
    "cola_accountability": {"mld": [X, 84, 76, 78], "cbl": [X, 95.99999999999999, 75, 82], "spm": [X, 68, 52, 68]},
    "team_development": {"mld": [100, 100, 80, X], "cbl": [100, 100, 50, X], "spm": [100, 100, 100, X]},
    "dept_tool_room": {"mld": [51, 80, 66.9, 81.65], "cbl": [X, X, X, 67.76], "spm": [76, 91.2, 52.29, 66.22]},
    "dept_production": {"mld": [55, 90, 66.61, 80.51], "cbl": [81, 88.79, 59.8, X]},
    "dept_maintenance": {"mld": [55, 90, 66.61, 80.52], "cbl": [90, 80, 68, 68.31]},
    "dept_scm_purchase": {"mld": [55, 90, 60.16, 80.19], "cbl": [90, 87.3, 63.89, 68.75], "spm": [51.3, 76.56, 54.28, 68.86]},
    "dept_quality": {"mld": [50, 90, 72.29, 82.2], "cbl": [86, 86, 65, 67.24]},
    "dept_marketing": {"spm": [15, 70.6, 45, 80.56]},
    "dept_electrical": {"spm": [77, 87.66, 64.46, 71.41]},
    "dept_programming": {"spm": [62.8, 77.1, 54.66, 60.67]},
    "dept_design": {"spm": [55, 83.47, 54.12, 61.61]},
    "dept_assembly": {"spm": [54, 74.46, 44.59, 56.12]},
    "dept_project": {"spm": [47.2, 47.66, 34.57, 46.52]},
}
# company-scope metric -> [Jun, Jul, Aug, Sep]   (Company sheet)
COMMON = {
    "drm_accounts": [83, 87.5, 62.36, 81.15],
    "drm_hr": [74, 86.65, 98.17, 98.22],
    "drm_it": [100, 100, 100, 100],
}
DEPARTMENTS = [  # label, verticals it serves (any vertical with a value in any month)
    ("Tool Room", ["mld", "cbl", "spm"]), ("Production", ["mld", "cbl"]),
    ("Maintenance", ["mld", "cbl"]), ("SCM Purchase", ["mld", "cbl", "spm"]),
    ("Quality", ["mld", "cbl"]), ("Marketing", ["spm"]), ("Electrical", ["spm"]),
    ("Programming", ["spm"]), ("Design", ["spm"]), ("Assembly", ["spm"]), ("Project", ["spm"]),
]


def workbook_config(cap_cost=False):
    """The default structure + the sample company's verticals and departments.
    The sheet does not cap (MLD Sep Cost 20.37 of 20), so the faithful config turns cap off."""
    cfg = D.default_structure()
    cfg["version"] = 1
    cfg["verticals"] = [{"id": v, "code": v.upper(), "name": v.upper(), "order": i, "active": True,
                         "department_ids": []} for i, v in enumerate(V)]
    for label, verts in DEPARTMENTS:
        D.add_department_metric(cfg, label, verts)
    for m in cfg["metrics"]:
        if m["key"] == "kpi_cost":
            m["cap"] = cap_cost
    return cfg


def cells(month):
    i = MONTHS.index(month)
    out = []
    for key, per_v in DATA.items():
        for v, series in per_v.items():
            val = series[i]
            out.append({"vertical_id": v, "metric_key": key,
                        "value": None if val == X else val,
                        "status": M.VALUE_NA if val == X else M.VALUE_OK})
    for key, series in COMMON.items():
        out.append({"vertical_id": None, "metric_key": key, "value": series[i], "status": M.VALUE_OK})
    return out


def vrow(res, vertical, key):
    return next(v for v in res["verticals"] if v["id"] == vertical)["results"][key]


def near(a, b, tol=0.006):
    return a is not None and b is not None and abs(a - b) <= tol


def main():
    cfg = workbook_config()
    R = {m: compute(cfg, cells(m), m) for m in MONTHS}

    section("Configuration")
    chk = validate_config(cfg)
    check("workbook configuration is valid", not chk["errors"])
    check("no warnings on the workbook configuration", not chk["warnings"])
    check("default KPI maxima total the sheet's 90",
          sum(m["max"] for m in cfg["metrics"] if m["key"].startswith("kpi_")) == 90)

    section("KPI Score = Σ KPI points ÷ 90 × 100 (TPSC sheet)")
    for month, v, want in (("2026-06", "mld", 68.24), ("2026-06", "cbl", 55.22), ("2026-06", "spm", 54.54),
                           ("2026-07", "mld", 59.44), ("2026-07", "cbl", 57.50), ("2026-07", "spm", 29.33),
                           ("2026-08", "mld", 60.67), ("2026-08", "spm", 31.46),
                           ("2026-09", "mld", 64.50), ("2026-09", "spm", 59.57)):
        got = vrow(R[month], v, "kpi")["value"]
        check(f"KPI {v.upper()} {month} = {want} (got {got})", near(got, want))
    r = vrow(R["2026-06"], "cbl", "kpi")
    check("CBL Jun KPI: Cost NA still divides by 90 (4 of 5 available)",
          r["available"] == 4 and r["expected"] == 5)

    section("COLA / OD = mean of available C, O, L, A")
    for month, v, want in (("2026-07", "mld", 78.0), ("2026-07", "cbl", 86.0), ("2026-07", "spm", 73.4),
                           ("2026-08", "mld", 71.5), ("2026-09", "mld", 78.67), ("2026-09", "spm", 68.0)):
        got = vrow(R[month], v, "cola")["value"]
        check(f"COLA {v.upper()} {month} = {want} (got {got})", near(got, want))
    r = vrow(R["2026-06"], "mld", "cola")
    check("COLA Jun with no ratings is NA (no_data), not 0", r["status"] == NA and r["reason"] == R_NO_DATA)
    r = vrow(R["2026-09"], "mld", "cola")
    check("COLA Sep: Leadership missing -> 3 of 4", r["available"] == 3 and r["expected"] == 4)

    section("ORM = (KPI + COLA) ÷ 2, available only")
    for month, v, want in (("2026-06", "mld", 68.24), ("2026-07", "mld", 68.72), ("2026-07", "cbl", 71.75),
                           ("2026-07", "spm", 51.37), ("2026-09", "mld", 71.58), ("2026-09", "cbl", 67.11)):
        got = vrow(R[month], v, "orm")["value"]
        check(f"ORM {v.upper()} {month} = {want} (got {got})", near(got, want))

    section("Other = mean of training, departments, common support functions")
    for month, v, want, note in (("2026-06", "mld", 69.22, "MLD sheet"), ("2026-06", "cbl", 88.0, "CBL sheet"),
                                 ("2026-09", "cbl", 78.78, "CBL sheet")):
        got = vrow(R[month], v, "other")["value"]
        check(f"Other {v.upper()} {month} = {want} ({note}; got {got})", near(got, want))
    got = vrow(R["2026-06"], "spm", "other")["value"]
    check(f"Other SPM Jun = 66.28 (by hand: SPM sheet omits training; got {got})", near(got, 66.28))
    r = vrow(R["2026-06"], "cbl", "dept_marketing")
    check("Marketing does not apply to CBL", r["status"] == NOT_APPLICABLE)
    r = vrow(R["2026-06"], "cbl", "other")
    check("CBL Jun Other counts only CBL's rows (8 of 8, Tool Room NA -> 8 of 9)",
          r["available"] == 8 and r["expected"] == 9)
    check("common Accounts score is the same in every vertical",
          {vrow(R["2026-07"], v, "drm_accounts")["value"] for v in V} == {87.5})

    section("Vertical TPSC = (ORM + Other) ÷ 2 (concept note; the sheets disagree, by hand)")
    got = R["2026-06"]["verticals"][0]["score"]
    check(f"TPSC MLD Jun = 68.73 (got {got})", near(got, 68.73))

    section("Company rows = mean of the verticals' available values (Company sheet)")
    comp = R["2026-06"]["company"]["results"]
    for key, want in (("kpi", 59.34), ("kpi_cost", 7.52), ("orm", 59.34), ("team_development", 100.0),
                      ("dept_tool_room", 63.5), ("dept_scm_purchase", 65.43), ("dept_marketing", 15.0),
                      ("drm_hr", 74.0)):
        got = comp[key]["value"]
        check(f"Company Jun {key} = {want} (got {got})", near(got, want))
    comp = R["2026-07"]["company"]["results"]
    for key, want in (("cola", 79.13), ("orm", 63.95), ("cola_leadership", 68.53)):
        got = comp[key]["value"]
        check(f"Company Jul {key} = {want} (got {got})", near(got, want))
    check("Company Jun COLA is NA (no vertical has ratings)",
          R["2026-06"]["company"]["results"]["cola"]["status"] == NA)
    check("Company Sep training is NA, and left out", R["2026-09"]["company"]["results"]["team_development"]["status"] == NA)

    section("Company TPSC, flat_rows (concept note step 2 = Company sheet)")
    for month, want in zip(MONTHS, (66.548, 81.979, 63.198, 73.192)):
        got = R[month]["company"]["score"]
        check(f"Company TPSC {month} = {want} (got {got})", near(got, want))
    check("Jun basis: ORM + 15 Other rows", R["2026-06"]["company"]["basis"]["available"] == 16)
    check("the company's TPSC row equals the Company TPSC (not the mean of vertical TPSCs)",
          all(R[m]["company"]["results"]["tpsc"]["value"] == R[m]["company"]["score"] for m in MONTHS))
    check("Sep basis: training NA leaves 15", R["2026-09"]["company"]["basis"]["available"] == 15)

    section("Company TPSC, avg_of_verticals over a department-only root (TPSC sheet)")
    alt = workbook_config()
    other = next(n for n in alt["nodes"] if n["key"] == "other")
    alt["nodes"].append({"key": "dept_only", "label": "Departments", "method": M.METHOD_AVERAGE,
                         "children": [c for c in other["children"] if not c.startswith("drm_")],
                         "weights": {}, "na_policy": M.NA_SKIP})
    # The sheet's TPSC row ignores ORM and the common functions; make the root say so.
    alt["nodes"] = [n for n in alt["nodes"] if n["key"] not in ("tpsc", "other", "orm", "kpi", "cola")]
    alt["metrics"] = [m for m in alt["metrics"]
                      if not m["key"].startswith(("kpi_", "cola_", "drm_"))]
    alt["rules"]["root"] = "dept_only"
    alt["rules"]["company_method"] = M.COMPANY_AVG_OF_VERTICALS
    alt["rules"]["flat_rows"] = []
    check("department-only configuration is valid", not validate_config(alt)["errors"])
    for month, want, per_v in (("2026-06", 70.07, (61.0, 89.4, 59.81)),
                               ("2026-07", 85.72, (90.0, 88.42, 78.75))):
        res = compute(alt, cells(month), month)
        got = [v["score"] for v in res["verticals"]]
        check(f"TPSC sheet {month} verticals {per_v} (got {got})",
              all(near(a, b) for a, b in zip(got, per_v)))
        check(f"TPSC sheet {month} company = {want} (got {res['company']['score']})",
              near(res["company"]["score"], want))

    section("Company TPSC, recompute (tree on the company rows, by hand)")
    rc = workbook_config()
    rc["rules"]["company_method"] = M.COMPANY_RECOMPUTE
    got = compute(rc, cells("2026-06"), "2026-06")["company"]["score"]
    check(f"recompute Jun = (62.12 + 67.03) / 2 = 64.58 (got {got})", near(got, 64.58))

    section("Policies")
    capped = compute(workbook_config(cap_cost=True), cells("2026-09"), "2026-09")
    got = vrow(capped, "mld", "kpi")["value"]
    check(f"cap on: Cost 20.37 counts as 20 -> KPI MLD Sep 64.09 (got {got})", near(got, 64.09))
    sk = workbook_config()
    next(n for n in sk["nodes"] if n["key"] == "kpi")["na_policy"] = M.NA_SKIP
    got = vrow(compute(sk, cells("2026-07"), "2026-07"), "spm", "kpi")["value"]
    check(f"skip on KPI: SPM Jul 26.4 ÷ 60 = 44.0 (got {got})", near(got, 44.0))
    zr = workbook_config()
    next(n for n in zr["nodes"] if n["key"] == "cola")["na_policy"] = M.NA_ZERO
    got = vrow(compute(zr, cells("2026-09"), "2026-09"), "mld", "cola")["value"]
    check(f"zero on COLA: MLD Sep (0+80+78+78)/4 = 59.0, as the MLD sheet did (got {got})", near(got, 59.0))
    got = vrow(compute(zr, cells("2026-06"), "2026-06"), "mld", "cola")
    check("zero never turns an empty month into 0", got["status"] == NA)
    wt = workbook_config()
    next(n for n in wt["nodes"] if n["key"] == "tpsc")["weights"] = {"orm": 3, "other": 1}
    got = compute(wt, cells("2026-06"), "2026-06")["verticals"][0]["score"]
    want = round((68.2444 * 3 + 69.2222) / 4, 2)
    check(f"weighted TPSC 75/25 = {want} (got {got})", near(got, want))

    section("Cell statuses")
    cs = [c for c in cells("2026-07") if not (c["vertical_id"] == "mld" and c["metric_key"] == "cola_culture")]
    r = vrow(compute(cfg, cs, "2026-07"), "mld", "cola_culture")
    check("missing cell is NA with reason pending", r["status"] == NA and r["reason"] == R_PENDING)
    r = vrow(R["2026-06"], "mld", "cola_culture")
    check("cell marked NA keeps reason marked_na", r["reason"] == R_MARKED_NA)
    cs = cells("2026-07") + [{"vertical_id": "mld", "metric_key": "cola_culture", "value": "text", "status": "ok"}]
    cs = [c for c in cs if not (c["vertical_id"] == "mld" and c["metric_key"] == "cola_culture" and c["value"] == 86)]
    r = vrow(compute(cfg, cs, "2026-07"), "mld", "cola_culture")
    check("text in an OK cell is not a number -> pending", r["status"] == NA and r["reason"] == R_PENDING)
    r = vrow(R["2026-07"], "mld", "kpi_cost")
    check("points metric reports pct of its max (3.5 of 20 = 17.5%)", near(r["pct"], 17.5) and r["points"] == 3.5)
    check("a vertical with a status reports OK", vrow(R["2026-07"], "mld", "tpsc")["status"] == OK)

    section("Output shape")
    rows = R["2026-06"]["rows"]
    keys = [r["key"] for r in rows]
    check("rows read like the sheet: KPI metrics, KPI, COLA metrics, COLA, ORM, …, TPSC",
          keys.index("kpi_process") < keys.index("kpi") < keys.index("cola_leadership")
          < keys.index("cola") < keys.index("orm") < keys.index("other") < keys.index("tpsc"))
    check("root is last and at depth 0", rows[-1]["key"] == "tpsc" and rows[-1]["depth"] == 0)
    check("departments sit before the common functions",
          keys.index("dept_project") < keys.index("drm_accounts"))
    check("config version carried", R["2026-06"]["config_version"] == 1)
    check("band ≥ 85 Excellent", band_for(85.0, cfg["rules"]["bands"]) == "Excellent"
          and band_for(84.99, cfg["rules"]["bands"]) is None)
    inactive = workbook_config()
    for v in inactive["verticals"]:
        if v["id"] == "spm":
            v["active"] = False
    res = compute(inactive, cells("2026-06"), "2026-06")
    check("an inactive vertical is not scored", [v["id"] for v in res["verticals"]] == ["mld", "cbl"])
    check("…and drops out of the company rows (Marketing now not applicable)",
          res["company"]["results"]["dept_marketing"]["status"] == NOT_APPLICABLE)

    section("Validation")
    def errs(mutate):
        c = workbook_config()
        mutate(c)
        return validate_config(c)["errors"]

    check("cycle refused", any("cycle" in e for e in errs(
        lambda c: next(n for n in c["nodes"] if n["key"] == "kpi")["children"].append("tpsc"))))
    check("a child in two nodes refused", any("count twice" in e for e in errs(
        lambda c: next(n for n in c["nodes"] if n["key"] == "cola")["children"].append("kpi_csi"))))
    check("unknown child refused", any("neither" in e for e in errs(
        lambda c: next(n for n in c["nodes"] if n["key"] == "other")["children"].append("ghost"))))
    check("missing root refused", any("Root" in e for e in errs(lambda c: c["rules"].update(root="nope"))))
    check("unknown method refused", any("method" in e for e in errs(
        lambda c: next(n for n in c["nodes"] if n["key"] == "kpi").update(method="median"))))
    check("company-scope metric limited to verticals refused", any("company-scope" in e for e in errs(
        lambda c: next(m for m in c["metrics"] if m["key"] == "drm_it").update(applies_to=["mld"]))))
    check("applies_to an unknown vertical refused", any("unknown vertical" in e for e in errs(
        lambda c: next(m for m in c["metrics"] if m["key"] == "dept_design").update(applies_to=["xyz"]))))
    check("non-positive max refused", any("max" in e for e in errs(
        lambda c: next(m for m in c["metrics"] if m["key"] == "kpi_csi").update(max=0))))
    check("duplicate vertical code refused", any("codes" in e for e in errs(
        lambda c: c["verticals"][1].update(code="MLD"))))
    check("negative weight refused", any("weight" in e for e in errs(
        lambda c: next(n for n in c["nodes"] if n["key"] == "tpsc").update(weights={"orm": -1}))))
    check("unknown company_method refused", any("company_method" in e for e in errs(
        lambda c: c["rules"].update(company_method="median"))))
    try:
        bad = workbook_config()
        bad["rules"]["root"] = "nope"
        compute(bad, [], "2026-06")
        check("compute refuses an invalid configuration", False)
    except ValueError:
        check("compute refuses an invalid configuration", True)
    loose = workbook_config()
    loose["metrics"].append(copy.deepcopy(loose["metrics"][0]) | {"key": "orphan"})
    check("a metric outside the tree is a warning, not an error",
          not validate_config(loose)["errors"]
          and any("orphan" in w for w in validate_config(loose)["warnings"]))

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
