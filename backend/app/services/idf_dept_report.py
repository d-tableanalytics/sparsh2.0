"""Inter-Departmental Feedback — the Department Report: one department's full results.

Who may open it
  * MD — any department of their own company.
  * Sparsh Super Admin / Admin — any company's (they name the company).
  * HOD — only the department(s) they head (Team: Department + HOD designation), and only
    COMPLETED cycles: while feedback is still being collected there are no results to show.
  * Nobody else. HR / Client Admin see submission status only, as for the dashboard (document §10).

Tenant isolation: the company always comes from the caller's own account — only a Sparsh Admin
names one — and both the cycle and the department must belong to that company.

What an HOD receives is cut down HERE, on the server: their department's block plus company
aggregates, never another department's scores — and never WHO rated them (idf_anon): the rating
departments become "Department A/B/…" (dealt by a keyed hash, not alphabetically), with fewer
than 3 raters all of them "A rating department" and no rater-by-rater table, and the names of
departments that did not submit are left out. Setup ▸ Department report decides whether the HOD
sees the department's rank and the feedback their own department gave to others.

The numbers are idf_analysis.compute()'s — this module adds no arithmetic of its own beyond
adding up the same ratings for the totals. The PDF, Excel and CSV are built from the very same
(already cut down) report, so a download never holds more than the screen.
"""
import re
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException

from app.db.mongodb import get_collection
from app.services import idf_anon as ANON

# What an HOD sees, switchable in Setup ▸ Department report. Who rated them is never shown to an
# HOD (a stored "hod_rater_names" from an earlier version is ignored).
DEPT_REPORT_DEFAULTS = {"hod_rank": True, "hod_given": True}
TREND_CYCLES = 6
EXPORT_FORMATS = {"pdf": "application/pdf",
                  "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                  "csv": "text/csv; charset=utf-8"}
_ACTION_FIELDS = ("type", "band", "category", "stage", "led_by", "response_time", "steps", "parameter",
                  "feedback_from", "current_score", "owner_name", "target_date", "review_date",
                  "review_every_days", "rescore_date", "rescore_pct", "rescore_band", "status",
                  "process_fix", "coach_department", "overdue", "review_due")


def clean_settings(raw) -> dict:
    """Setup ▸ Department report: yes/no switches for what an HOD sees."""
    raw = raw if isinstance(raw, dict) else {}
    return {k: bool(raw.get(k, v)) for k, v in DEPT_REPORT_DEFAULTS.items()}


async def _viewer(user: dict, company_id: Optional[str]):
    """(company id, role, departments the caller may open — None = all of the company's)."""
    from app.services.idf_service import _is_staff_admin, user_company_id, is_md, _my_dept_ids
    if _is_staff_admin(user):
        if not company_id:
            raise HTTPException(status_code=400, detail="Choose a company.")
        return str(company_id), "admin", None
    cid = await user_company_id(user)
    if not cid:
        raise HTTPException(status_code=403, detail="The department report is for the MD and the department's HOD.")
    if is_md(user):
        return cid, "md", None
    mine = await _my_dept_ids(user, cid)
    if mine:
        return cid, "hod", mine
    raise HTTPException(status_code=403, detail="The department report is for the MD and the department's HOD.")


async def _cycles(cid: str) -> List[dict]:
    return await get_collection("idf_cycles").find(
        {"company_id": cid, "status": {"$ne": "Cancelled"}}).sort("period", -1).to_list(200)


def _cycle_row(c: dict) -> dict:
    return {"id": str(c["_id"]), "name": c.get("name"), "period": c.get("period"), "status": c.get("status"),
            "source": c.get("source"), "cycle_type": c.get("cycle_type") or "regular"}


def _rated_in(c: dict, dept_id: str) -> bool:
    return any(p.get("receiver_dept_id") == dept_id for p in c.get("pairs") or [])


async def report_options(user: dict, company_id: Optional[str]) -> dict:
    """The departments and cycles the caller can open, and the default to open."""
    from app.services.idf_service import departments
    cid, role, mine = await _viewer(user, company_id)
    depts = [d for d in await departments(cid) if mine is None or d["id"] in mine]
    cycles = [c for c in await _cycles(cid) if role != "hod" or c.get("status") == "Completed"]
    # Default: the lowest-scoring department of the latest completed cycle (MD), or the HOD's own.
    default = depts[0]["id"] if depts else None
    latest = next((c for c in cycles if c.get("status") == "Completed"), None)
    if latest and depts and mine is None:
        from app.services.idf_analysis import compute, submissions_for
        res = compute(latest, await submissions_for(latest))
        scored = [d for d in res["departments"] if d["pct"] is not None]
        if scored:
            default = scored[-1]["id"]
    return {"role": role, "company_id": cid,
            "departments": [{"id": d["id"], "name": d["name"]} for d in depts],
            "cycles": [_cycle_row(c) for c in cycles], "default_department_id": default}


def _avg2(total, count):
    return round(total / count, 2) if total is not None and count else None


async def department_report(user: dict, dept_id: str, cycle_id: Optional[str], company_id: Optional[str]) -> dict:
    from app.services.idf_service import departments, settings as idf_settings
    from app.services.idf_analysis import analyse, compute, submissions_for, _action_out, COLL_ACTIONS, \
        CATEGORY, LED_BY, RESPONSE_TIME
    from app.services import idf_process as P
    cid, role, mine = await _viewer(user, company_id)
    hod = role == "hod"
    depts = {d["id"]: d for d in await departments(cid)}
    dept_id = str(dept_id or "")
    dept = depts.get(dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found.")
    if mine is not None and dept_id not in mine:
        raise HTTPException(status_code=403, detail="You can open only your own department's report.")

    cycles = await _cycles(cid)
    visible = [c for c in cycles if not hod or c.get("status") == "Completed"]
    st = clean_settings((await idf_settings(cid)).get("dept_report"))
    show = {"rater_names": not hod, "rank": st["hod_rank"] if hod else True,
            "given": st["hod_given"] if hod else True}
    base = {"role": role, "company_id": cid,
            "department": {"id": dept_id, "name": dept["name"], "heads": [h["name"] for h in dept["heads"]]},
            "departments": [{"id": d["id"], "name": d["name"]} for d in depts.values() if mine is None or d["id"] in mine],
            "cycles": [_cycle_row(c) for c in visible], "show": show, "min_raters": ANON.MIN_RATERS,
            "no_retaliation": P.NO_RETALIATION}

    if cycle_id:
        chosen = next((c for c in cycles if str(c["_id"]) == str(cycle_id)), None)
        if not chosen:
            raise HTTPException(status_code=404, detail="Feedback cycle not found.")
        if hod and chosen.get("status") != "Completed":
            raise HTTPException(status_code=409, detail="Results appear here once all feedback for the cycle is in.")
    else:
        done = [c for c in visible if c.get("status") == "Completed"]
        chosen = (next((c for c in done if _rated_in(c, dept_id)), None) or (done[0] if done else None)
                  or (visible[0] if visible else None))
    if not chosen:
        return {**base, "cycle": None, "rated": False,
                "message": ("No results yet. They appear here once a feedback cycle is completed." if hod
                            else "No feedback cycles yet. HR/Admin start one under Feedback Cycles.")}

    result = await analyse(chosen)
    d = next((x for x in result["departments"] if x["id"] == dept_id), None)
    # The HOD never learns who rated them: aliases (or one generic label below 3 raters).
    aliases = ANON.alias_map(chosen, dept_id) if hod else None
    raters_hidden = hod and not ANON.enough_raters(chosen, dept_id)
    mname, mtext = ANON.masker(aliases)
    pairs_in = [p for p in chosen.get("pairs") or [] if p.get("receiver_dept_id") == dept_id]
    pending = [p["giver_name"] for p in pairs_in if p.get("status") != "Completed"]
    c = result["company"]
    out = {**base,
           "cycle": {**_cycle_row(chosen), "deadline": chosen.get("deadline"), "completed_at": chosen.get("completed_at"),
                     "provisional": chosen.get("status") != "Completed"},
           "parameters": result["parameters"],
           "company": {k: c.get(k) for k in ("pct", "band", "stage", "param_pct", "weakest_param",
                                              "weakest_param_pct", "strongest_param", "strongest_param_pct",
                                              "previous_pct")},
           "rated": bool(d and d["pct"] is not None),
           "raters_total": len(pairs_in),
           "raters_submitted": sum(1 for p in pairs_in if p.get("status") == "Completed"),
           # Who did not submit would tell an HOD who did: they get the count only.
           "pending_count": len(pending),
           "pending_raters": [] if hod else sorted(pending, key=str.lower),
           "raters_hidden": raters_hidden}

    if out["rated"]:
        scored = [x for x in result["departments"] if x["pct"] is not None]
        out["score"] = {k: d.get(k) for k in ("pct", "band", "stage", "param_pct", "param_avg", "param_total",
                                              "param_count", "total", "count", "weakest_param",
                                              "weakest_param_pct", "strongest_param", "strongest_param_pct",
                                              "weakest_params", "strongest_params", "params_equal",
                                              "lowest_rater_pct", "previous_pct", "change", "dropped")}
        out["score"].update({"max": (d.get("count") or 0) * 5, "avg": _avg2(d.get("total"), d.get("count")),
                             "lowest_rater": mname(d.get("lowest_rater")), "category": CATEGORY.get(d["band"]),
                             "led_by": LED_BY.get(d["band"]), "response_time": RESPONSE_TIME.get(d["band"]),
                             "rank": (1 + sum(1 for x in scored if x["pct"] > d["pct"])) if show["rank"] else None,
                             "rank_of": len(scored) if show["rank"] else None})
        if raters_hidden:
            out["score"]["lowest_rater"], out["score"]["lowest_rater_pct"] = None, None
        out["leadership_focus"] = P.LEADERSHIP_FOCUS.get(d.get("stage"))
        # Lowest first; equal scores by the name shown (the alias for an HOD — ordering ties by the
        # real name would hint at who is who).
        rels = sorted((r for r in result["relationships"] if r["to_id"] == dept_id and r["pct"] is not None),
                      key=lambda r: (r["pct"], str(mname(r["from"])).lower()))
        out["red_relationships"] = sum(1 for r in rels if r["pct"] < 60)
        out["raters"] = [] if raters_hidden else [
            {"from": mname(r["from"]), "ratings": r["ratings"], "pct": r["pct"], "band": r["band"],
             "weakest": r["weakest"], "strongest": r.get("strongest"),
             "weakest_params": r.get("weakest_params") or [], "strongest_params": r.get("strongest_params") or [],
             "all_equal": bool(r.get("all_equal")), "total": r.get("total"), "count": r.get("count"),
             "max": r.get("max"), "avg": _avg2(r.get("total"), r.get("count"))} for r in rels]
        out["feedback"] = {k: [{**x, "from": mname(x["from"]), "text": mtext(x["text"])} for x in d[k]]
                           for k in ("strengths", "improvements", "comments")}
    else:
        out["score"], out["raters"], out["red_relationships"] = None, [], 0
        out["feedback"] = {"strengths": [], "improvements": [], "comments": []}

    # Trend: this department across the last completed regular cycles, up to the chosen one.
    hist = sorted((x for x in cycles if x.get("status") == "Completed" and x.get("cycle_type") != "pulse"
                   and (x.get("period") or "") <= (chosen.get("period") or "")), key=lambda x: x["period"])[-TREND_CYCLES:]
    trend = []
    for h in hist:
        r = result if h["_id"] == chosen["_id"] else compute(h, await submissions_for(h))
        dp = next((x["pct"] for x in r["departments"] if x["id"] == dept_id), None)
        trend.append({"period": h["period"], "pct": dp, "company_pct": r["company"]["pct"]})
    out["trend"] = trend

    acts = await get_collection(COLL_ACTIONS).find({"company_id": cid, "cycle_id": str(chosen["_id"]),
                                                    "department_id": dept_id}).to_list(200)
    out["actions"] = []
    for a in acts:
        o = _action_out(a)
        row = {"id": o["id"], **{k: o.get(k) for k in _ACTION_FIELDS}, "updates": len(o.get("remarks") or [])}
        if aliases and a.get("feedback_from"):
            row = ANON.mask_action(row, a, mname(a["feedback_from"]))
        row["steps"] = row.get("steps") or []
        out["actions"].append(row)
    order = {"Red": 0, "Amber": 1, "Green": 2}
    out["actions"].sort(key=lambda a: (order.get(a.get("band"), 3), a.get("type") or ""))

    ys = await get_collection(P.COLL_RESPONSES).find_one({"company_id": cid, "cycle_id": str(chosen["_id"]),
                                                          "department_id": dept_id})
    out["you_said"] = None if not ys else {
        "id": str(ys["_id"]), "status": ys.get("status"), "due_date": ys.get("due_date"),
        "overdue": P._resp_out(ys, False)["overdue"], "items": ys.get("items") or [], "note": ys.get("note") or "",
        "raters": sorted({mname(n) for n in ys.get("raters") or []}, key=str.lower), "submitted_at": ys.get("submitted_at")}

    # The feedback this department gave — its own ratings, and what the rated department did with it.
    out["given"] = None
    if show["given"]:
        given = sorted((r for r in result["relationships"] if r["from_id"] == dept_id), key=lambda r: r["to"].lower())
        their = {}
        for a in await get_collection(COLL_ACTIONS).find({"company_id": cid, "cycle_id": str(chosen["_id"]),
                                                         "department_id": {"$in": [r["to_id"] for r in given]}}).to_list(500):
            cur = their.get(a["department_id"])
            mine_first = a.get("feedback_from") == dept["name"]
            if cur is None or (mine_first and cur.get("feedback_from") != dept["name"]) or \
                    (not mine_first and cur.get("type") == "Sustain" and a.get("type") != "Sustain"):
                their[a["department_id"]] = a
        answered = {r["department_id"]: r.get("status") == "Submitted"
                    for r in await get_collection(P.COLL_RESPONSES).find(
                        {"company_id": cid, "cycle_id": str(chosen["_id"])}).to_list(500)}
        out["given"] = [{"to": r["to"], "ratings": r["ratings"], "pct": r["pct"], "band": r["band"],
                         "total": r.get("total"), "count": r.get("count"), "max": r.get("max"),
                         "their_action": ({"type": their[r["to_id"]].get("type"), "status": their[r["to_id"]].get("status")}
                                          if r["to_id"] in their else None),
                         "they_answered": answered.get(r["to_id"], False)} for r in given]
    return out


# ─────────────────────────────────────────────────────────────
# Downloads: PDF, Excel and CSV — one set of tables, three renderings
# ─────────────────────────────────────────────────────────────
async def department_export(user: dict, dept_id: str, cycle_id: Optional[str], company_id: Optional[str],
                            fmt: str = "pdf"):
    """(file name, bytes, media type) — exactly what the caller may see, nothing more."""
    from app.services.idf_reports import _company_name
    from app.services.idf_service import audit
    fmt = (fmt or "pdf").lower()
    if fmt not in EXPORT_FORMATS:
        raise HTTPException(status_code=422, detail="Choose PDF, Excel or CSV.")
    rep = await department_report(user, dept_id, cycle_id, company_id)
    if not rep.get("cycle") or not rep.get("rated"):
        raise HTTPException(status_code=409, detail="There are no results for this department in this cycle.")
    if rep["cycle"].get("provisional"):
        # As on the page: a report is downloaded once the cycle is completed, not while scores move.
        raise HTTPException(status_code=409, detail="The report can be downloaded once the cycle is completed.")
    company_name = await _company_name(rep["company_id"])
    sections = export_sections(rep, company_name)
    data = {"pdf": render_pdf, "xlsx": render_xlsx, "csv": render_csv}[fmt](rep, company_name, sections)
    await audit(rep["company_id"], user, "department report downloaded",
                {"department": rep["department"]["name"], "cycle_id": rep["cycle"]["id"], "format": fmt})
    safe = re.sub(r"[^A-Za-z0-9]+", "_", rep["department"]["name"]).strip("_") or "Department"
    return f"Department_Report_{safe}_{rep['cycle']['period']}.{fmt}", data, EXPORT_FORMATS[fmt]


async def department_pdf(user: dict, dept_id: str, cycle_id: Optional[str], company_id: Optional[str]):
    fname, data, _media = await department_export(user, dept_id, cycle_id, company_id, "pdf")
    return fname, data


def period_label(p: Optional[str]) -> str:
    try:
        return datetime.strptime(str(p), "%Y-%m").strftime("%B %Y")
    except (TypeError, ValueError):
        return p or "—"


def _names(lst) -> str:
    return " · ".join(lst) if lst else "—"


def _dash(v):
    return "—" if v is None or v == "" else v


def _day(iso) -> str:
    """'2027-01-03' -> '03 Jan 2027' (left as it is when it is not a date)."""
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except (TypeError, ValueError):
        return _dash(iso)


def _gap(a, b):
    return round(a - b, 1) if a is not None and b is not None else None


def _ext_label(all_equal: bool, names) -> str:
    return "All equal" if all_equal else _names(names)


def export_sections(rep: dict, company_name: str) -> List[dict]:
    """The report as plain tables, in order. Each: key, title, sheet, header, rows (values, numbers
    kept numeric), total_rows (how many trailing rows are totals), band_col, rating_cols (1–5
    ratings, coloured by band), fmt {col: number format}, widths (relative), wrap (cols), note."""
    from app.services.idf_analysis import _num
    s, c, params = rep["score"], rep["company"], rep["parameters"]
    codes = [p["code"] for p in params]
    pnames = [p["name"] for p in params]
    name = rep["department"]["name"]
    np_ = len(params)
    secs: List[dict] = []

    # 1. Summary
    cyc = rep["cycle"]
    rows = [["Company", company_name], ["Department", name],
            ["HOD", ", ".join(rep["department"].get("heads") or []) or "—"],
            ["Cycle", period_label(cyc["period"]) + (" (imported)" if cyc.get("source") == "import" else "")],
            ["Rating departments submitted", f"{rep['raters_submitted']} of {rep['raters_total']}"],
            ["Department score %", s["pct"]], ["Band", s["band"]], ["Team stage", _dash(s.get("stage"))],
            ["Category", _dash(s.get("category"))], ["Led by", _dash(s.get("led_by"))],
            ["Response time", _dash(s.get("response_time"))],
            ["Leadership focus", _dash(rep.get("leadership_focus"))]]
    if s.get("change") is not None:
        rows.append(["Change vs last cycle (pts)", s["change"]])
    if s.get("rank"):
        rows.append(["Rank", f"{s['rank']} of {s['rank_of']}"])
    rows += [["Company average %", _dash(c.get("pct"))],
             ["Total rating points received", _dash(s.get("total"))],
             ["Maximum possible points", s.get("max")],
             ["Ratings counted", s.get("count")],
             ["Average rating (out of 5)", _dash(s.get("avg"))],
             ["Strongest parameter", _ext_label(s.get("params_equal"), s.get("strongest_params"))],
             ["Strongest parameter %", _dash(s.get("strongest_param_pct"))],
             ["Weakest parameter", _ext_label(s.get("params_equal"), s.get("weakest_params"))],
             ["Weakest parameter %", _dash(s.get("weakest_param_pct"))]]
    if s.get("lowest_rater"):
        rows += [["Lowest rater", s["lowest_rater"]], ["Lowest rater %", _dash(s.get("lowest_rater_pct"))]]
    rows += [["Red relationships (raters below 60%)", rep.get("red_relationships", 0)],
             ["Open action plans", sum(1 for a in rep["actions"] if a.get("status") != "Closed")],
             ["Generated on", datetime.now(timezone.utc).strftime("%d %b %Y")]]
    secs.append({"key": "summary", "title": "Summary", "sheet": "Summary", "header": ["Item", "Value"],
                 "rows": rows, "widths": [1, 2.4], "wrap": {1}, "kv": True,
                 "note": "Score = (average rating ÷ 5) × 100 = total points ÷ maximum points × 100. "
                         "Not applicable / blank ratings are left out. Red below 60 · Amber 60–79.9 · Green 80 and above."})

    # 2. Parameter scorecard
    def note(p):
        if s.get("params_equal"):
            return "All equal"
        tags = [t for t, lst in (("Strongest", s.get("strongest_params")), ("Weakest", s.get("weakest_params")))
                if p["name"] in (lst or [])]
        return " & ".join(tags)
    rows = []
    for p in params:
        k = p["code"]
        cnt = (s.get("param_count") or {}).get(k) or 0
        v = (s.get("param_pct") or {}).get(k)
        cv = (c.get("param_pct") or {}).get(k)
        rows.append([p["name"], _dash((s.get("param_total") or {}).get(k)), cnt * 5, cnt,
                     _dash(_avg2((s.get("param_total") or {}).get(k), cnt)), _dash(v), _dash(cv),
                     _dash(_gap(v, cv)), note(p)])
    rows.append(["Total / overall", _dash(s.get("total")), s.get("max"), s.get("count"), _dash(s.get("avg")),
                 s["pct"], _dash(c.get("pct")), _dash(_gap(s["pct"], c.get("pct"))), ""])
    secs.append({"key": "scorecard", "title": "Parameter scorecard", "sheet": "Parameter scorecard",
                 "header": ["Parameter", "Total points", "Max points", "Ratings counted", "Avg rating (/5)",
                            f"{name} %", "Company %", "Gap vs company (pts)", "Note"],
                 "rows": rows, "total_rows": 1, "fmt": {4: "0.00", 5: "0.0", 6: "0.0", 7: "+0.0;-0.0;0.0"},
                 "widths": [2.2, 1, 1, 1, 1, 1, 1, 1.2, 1.6],
                 "note": "Total points = the sum of every rating received for the parameter; max points = ratings × 5."})

    # 3. Score by rating department
    head = ["Rating department"] + pnames + ["Total points", "Max points", "Avg rating (/5)", "Score %", "Band",
                                             "Weakest", "Strongest"]
    rows = []
    for r in rep["raters"]:
        rows.append([r["from"]] + [_dash(_num(r["ratings"].get(k))) for k in codes]
                    + [_dash(r.get("total")), r.get("max"), _dash(r.get("avg")), r["pct"], _dash(r.get("band")),
                       _ext_label(r.get("all_equal"), r.get("weakest_params") or ([r["weakest"]] if r.get("weakest") else [])),
                       _ext_label(r.get("all_equal"), r.get("strongest_params") or ([r["strongest"]] if r.get("strongest") else []))])
    for pname in rep.get("pending_raters") or []:
        rows.append([pname, "Not submitted — not counted"] + [""] * (len(head) - 2))
    rows.append([f"{name} total (sum of ratings)"] + [_dash((s.get("param_total") or {}).get(k)) for k in codes]
                + [_dash(s.get("total")), s.get("max"), _dash(s.get("avg")), s["pct"], s["band"],
                   _ext_label(s.get("params_equal"), s.get("weakest_params")),
                   _ext_label(s.get("params_equal"), s.get("strongest_params"))])
    rows.append([f"{name} score % per parameter"] + [_dash((s.get("param_pct") or {}).get(k)) for k in codes]
                + ["", "", "", s["pct"], "", "", ""])
    hidden_note = (f"Rater-by-rater scores are shown when at least {rep.get('min_raters', 3)} departments rate "
                   f"this department, so that no rating can be traced to a department. The totals below include "
                   f"every rating received." if rep.get("raters_hidden") else None)
    pend = ("" if rep.get("pending_raters") or not rep.get("pending_count")
            else f" {rep['pending_count']} rating department(s) did not submit; not counted.")
    secs.append({"key": "raters", "title": "Score by rating department", "sheet": "Ratings received",
                 "header": head, "rows": rows, "total_rows": 2, "band_col": np_ + 5,
                 "rating_cols": list(range(1, np_ + 1)),
                 "fmt": {np_ + 3: "0.00", np_ + 4: "0.0"},
                 "widths": [1.6] + [1.15] * np_ + [0.8, 0.8, 0.8, 0.8, 0.8, 1.8, 1.8],
                 "note": (hidden_note or "Each row: one rating department's ratings (1–5). Score % = total ÷ max × 100.")
                 + pend})

    # 4. Trend
    if len(rep.get("trend") or []) > 1:
        secs.append({"key": "trend", "title": "Trend", "sheet": "Trend",
                     "header": ["Cycle", f"{name} %", "Company %"],
                     "rows": [[period_label(t["period"]), _dash(t["pct"]), _dash(t["company_pct"])] for t in rep["trend"]],
                     "fmt": {1: "0.0", 2: "0.0"}, "widths": [1.5, 1, 1]})

    # 5. What the raters said
    fb = rep["feedback"]
    rows = ([["Does well", x["from"], "", x["text"]] for x in fb["strengths"]]
            + [["Should improve", x["from"], "", x["text"]] for x in fb["improvements"]]
            + [["Comment", x["from"], _dash(x.get("parameter")), x["text"]] for x in fb["comments"]])
    secs.append({"key": "comments", "title": "What the raters said", "sheet": "Comments",
                 "header": ["Type", "From", "Parameter", "Comment"], "rows": rows,
                 "widths": [1, 1.3, 1.3, 5], "wrap": {3}, "empty": "No written feedback."})

    # 6. Action plan
    rows = [[_dash(a.get("type")), _dash(a.get("band")), _dash(a.get("feedback_from")), _dash(a.get("parameter")),
             _dash(a.get("current_score")), _dash(a.get("owner_name")), _day(a.get("target_date")),
             _day(a.get("review_date")), _dash(a.get("status")),
             "\n".join(f"{i}. {x}" for i, x in enumerate(a.get("steps") or [], 1)) or "—"] for a in rep["actions"]]
    secs.append({"key": "actions", "title": "Action plan", "sheet": "Action plan",
                 "header": ["Type", "Band", "Feedback from", "Parameter", "Score %", "Owner", "Target",
                            "Next review", "Status", "Steps"],
                 "rows": rows, "band_col": 1, "fmt": {4: "0.0"},
                 "widths": [1.3, 0.7, 1.2, 1.2, 0.7, 1.1, 1.1, 1.1, 0.8, 4.1], "wrap": {9},
                 "empty": "No action plan for this department in this cycle."})

    # 7. You said, we did
    ys = rep.get("you_said")
    if ys:
        secs.append({"key": "you_said", "title": "You said, we did", "sheet": "You said we did",
                     "header": ["What will change", "By when"],
                     "rows": [[i.get("what"), _day(i.get("by_when"))] for i in ys.get("items") or []],
                     "widths": [5, 1], "wrap": {0}, "empty": "Not answered yet.",
                     "note": f"Status: {ys.get('status')} · due {_day(ys.get('due_date'))}"
                             + (f" · note: {ys['note']}" if ys.get("note") else "")})

    # 8. Feedback this department gave
    given = rep.get("given")
    if given is not None:
        rows = []
        for g in given:
            ta = g.get("their_action")
            rows.append([g["to"]] + [_dash(_num(g["ratings"].get(k))) for k in codes]
                        + [_dash(g.get("total")), g.get("max"), _dash(g["pct"]), _dash(g.get("band")),
                           f"{ta['type']} · {ta['status']}" if ta else "—"])
        if given:
            from app.services.idf_analysis import _pct, band
            col_tot = [_num(sum(g["ratings"][k] for g in given if g["ratings"].get(k) is not None))
                       if any(g["ratings"].get(k) is not None for g in given) else None for k in codes]
            tot = sum(g.get("total") or 0 for g in given)
            cnt = sum(g.get("count") or 0 for g in given)
            pct = _pct(tot / cnt) if cnt else None
            rows.append(["All ratings given (total)"] + [_dash(v) for v in col_tot]
                        + [_dash(_num(tot) if cnt else None), cnt * 5, _dash(pct), _dash(band(pct)), ""])
        secs.append({"key": "given", "title": f"Feedback {name} gave to other departments", "sheet": "Feedback given",
                     "header": ["Rated department"] + pnames + ["Total points", "Max points", "Score given %", "Band",
                                                               "Their action plan"],
                     "rows": rows, "total_rows": 1 if given else 0, "band_col": np_ + 4,
                     "rating_cols": list(range(1, np_ + 1)), "fmt": {np_ + 3: "0.0"},
                     "widths": [1.6] + [1.15] * np_ + [0.8, 0.8, 0.8, 0.8, 2.2],
                     "empty": f"{name} did not rate any department in this cycle."})
    return secs


_BAND_HEX = {"Red": "F8D7DA", "Amber": "FFF3CD", "Green": "D4EDDA"}


def _rating_band(v) -> Optional[str]:
    from app.services.idf_analysis import band
    return band(v * 20) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _subtitle(rep: dict, company_name: str) -> str:
    return (f"{company_name} · Inter-Departmental Feedback · {period_label(rep['cycle']['period'])} · Confidential")


def _pdf_layout(header: list, rows: list, weights: list, page_w: float):
    """(font size, cell padding, column widths) for one table on the page width.

    Every column is at least as wide as its longest single word (measured in bold, the widest
    case), so no word is ever cut in the middle; the space left is shared by the weights. A wide
    table steps the font down (8 → 6 pt) until it fits; if even 6 pt cannot hold every word, the
    weights alone decide (the text then wraps inside its words)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    cols = len(header)
    weights = weights if weights and len(weights) == cols else [1] * cols
    tw = float(sum(weights))
    for fs, pad in ((8, 4), (7.5, 3.5), (7, 3), (6.5, 2.5), (6, 2)):
        mins = []
        for j in range(cols):
            words = str(header[j]).split()
            for r in rows:
                if j < len(r) and r[j] is not None:
                    words += str(r[j]).split()
            longest = max((stringWidth(x, "Helvetica-Bold", fs) for x in words), default=0)
            mins.append(longest + 2 * pad + 1)
        if sum(mins) <= page_w:
            # Each column its share by weight, never below its minimum; the columns given more
            # than their minimum give back the overflow in proportion to that surplus.
            want = [max(m, page_w * w / tw) for m, w in zip(mins, weights)]
            over = sum(want) - page_w
            surplus = sum(x - m for x, m in zip(want, mins))
            if over > 0 and surplus > 0:
                want = [x - over * (x - m) / surplus for x, m in zip(want, mins)]
            return fs, pad, want
    return 6, 2, [page_w * w / tw for w in weights]


def render_pdf(rep: dict, company_name: str, sections: Optional[List[dict]] = None) -> bytes:
    """The report on A4 portrait (210 × 297 mm), page numbers in the footer."""
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    sections = sections if sections is not None else export_sections(rep, company_name)
    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=8, leading=10)
    fill = {k: colors.HexColor("#" + v) for k, v in _BAND_HEX.items()}
    total_fill = colors.HexColor("#EEF0F6")
    margin = 12 * mm
    page_w = A4[0] - 2 * margin
    cell_styles = {}

    def cell(v, style, bold=False):
        txt = "" if v is None else escape(str(v)).replace("\n", "<br/>")
        return Paragraph(f"<b>{txt}</b>" if bold else txt, style)

    def table(sec):
        rows = sec["rows"]
        n_tot = sec.get("total_rows", 0)
        first_tot = len(rows) - n_tot + 1          # table row index (header is 0)
        fs, pad, widths = _pdf_layout(sec["header"], rows, sec.get("widths"), page_w)
        st = cell_styles.setdefault(fs, styles["BodyText"].clone(f"cell{fs}", fontSize=fs, leading=fs + 2))
        data = [[cell(h, st, True) for h in sec["header"]]]
        for i, r in enumerate(rows, start=1):
            data.append([cell(v, st, bold=bool(n_tot) and i >= first_tot) for v in r])
        t = Table(data, colWidths=widths, repeatRows=1)
        stl = [("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
               ("LEFTPADDING", (0, 0), (-1, -1), pad), ("RIGHTPADDING", (0, 0), (-1, -1), pad),
               ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE3FF"))]
        if n_tot:
            stl.append(("BACKGROUND", (0, first_tot), (-1, len(rows)), total_fill))
        for i, r in enumerate(rows, start=1):
            if n_tot and i >= first_tot:
                continue
            bc = sec.get("band_col")
            if bc is not None and r[bc] in fill:
                stl.append(("BACKGROUND", (bc, i), (bc, i), fill[r[bc]]))
            for col in sec.get("rating_cols") or []:
                b = _rating_band(r[col])
                if b:
                    stl.append(("BACKGROUND", (col, i), (col, i), fill[b]))
        t.setStyle(TableStyle(stl))
        return t

    name = rep["department"]["name"]
    story = [Paragraph(escape(f"{name} — Department Report"), styles["Title"]),
             Paragraph(escape(_subtitle(rep, company_name)), styles["Italic"]), Spacer(1, 3 * mm)]
    s = rep["score"]
    story.append(Paragraph(escape(f"{s.get('category')} · {s.get('stage')} · led by {s.get('led_by')} · "
                                  f"{s.get('response_time')}. Leadership focus: {rep.get('leadership_focus') or '—'}"), small))
    for n, sec in enumerate(sections, 1):
        story.append(Paragraph(escape(f"{n}. {sec['title']}"), styles["Heading2"]))
        if sec["rows"] and sec.get("kv"):
            # Item / value pairs side by side, two per line, so the summary stays short.
            half = (len(sec["rows"]) + 1) // 2
            left, right = sec["rows"][:half], sec["rows"][half:] + [["", ""]] * (half - len(sec["rows"][half:]))
            story.append(table({**sec, "header": ["Item", "Value", "Item", "Value"], "widths": [1.2, 1.8, 1.2, 1.8],
                                "rows": [a + b for a, b in zip(left, right)]}))
        elif sec["rows"]:
            story.append(table(sec))
        else:
            story.append(Paragraph(escape(sec.get("empty") or "—"), small))
        if sec.get("note"):
            story += [Spacer(1, 1.5 * mm), Paragraph(escape(sec["note"]), small)]
    story += [Spacer(1, 4 * mm), Paragraph(escape(rep["no_retaliation"]), small)]
    footer = f"{name} — Department Report · {period_label(rep['cycle']['period'])} · Confidential"

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(margin, 7 * mm, footer)
        canvas.drawRightString(A4[0] - margin, 7 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin,
                      topMargin=12 * mm, bottomMargin=14 * mm,
                      title=f"{name} — Department Report", author=company_name).build(
        story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(v):
    """Free text that a spreadsheet would run as a formula (CSV injection) is kept as text."""
    if isinstance(v, str) and v.startswith(_FORMULA_START):
        return "'" + v
    return v


def render_csv(rep: dict, company_name: str, sections: Optional[List[dict]] = None) -> bytes:
    import csv
    import io
    sections = sections if sections is not None else export_sections(rep, company_name)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([_csv_safe(f"{rep['department']['name']} — Department Report")])
    w.writerow([_csv_safe(_subtitle(rep, company_name))])
    for n, sec in enumerate(sections, 1):
        w.writerow([])
        w.writerow([_csv_safe(f"{n}. {sec['title']}")])
        w.writerow([_csv_safe(h) for h in sec["header"]])
        for r in sec["rows"]:
            w.writerow([_csv_safe("" if v is None else v) for v in r])
        if not sec["rows"]:
            w.writerow([_csv_safe(sec.get("empty") or "—")])
        if sec.get("note"):
            w.writerow([_csv_safe(sec["note"])])
    w.writerow([])
    w.writerow([_csv_safe(rep["no_retaliation"])])
    # UTF-8 with a BOM, so Excel shows "—", "·" and "≥" correctly.
    return buf.getvalue().encode("utf-8-sig")


def render_xlsx(rep: dict, company_name: str, sections: Optional[List[dict]] = None) -> bytes:
    import io
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    sections = sections if sections is not None else export_sections(rep, company_name)
    name = rep["department"]["name"]
    head_fill = PatternFill("solid", fgColor="DDE3FF")
    total_fill = PatternFill("solid", fgColor="EEF0F6")
    band_fill = {k: PatternFill("solid", fgColor=v) for k, v in _BAND_HEX.items()}
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    top = Alignment(vertical="top")
    wrap = Alignment(wrap_text=True, vertical="top")

    def put(ws, row, col, v):
        c = ws.cell(row=row, column=col)
        if isinstance(v, str):
            c.value = ILLEGAL_CHARACTERS_RE.sub("", v)
            c.data_type = "s"          # never a formula, even if the text starts with "="
        else:
            c.value = v
        return c

    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    for sec in sections:
        title = re.sub(r"[\\/*?:\[\]]", "", sec["sheet"])[:31] or "Sheet"
        while title in used:
            title = title[:28] + f"_{len(used)}"
        used.add(title)
        ws = wb.create_sheet(title)
        put(ws, 1, 1, f"{name} — {sec['title']}").font = Font(bold=True, size=13)
        put(ws, 2, 1, _subtitle(rep, company_name)).font = Font(italic=True, color="666666")
        hr = 4
        for j, h in enumerate(sec["header"], 1):
            c = put(ws, hr, j, h)
            c.font, c.fill, c.border, c.alignment = Font(bold=True), head_fill, border, wrap
        rows = sec["rows"]
        n_tot = sec.get("total_rows", 0)
        first_tot = len(rows) - n_tot
        fmt = sec.get("fmt") or {}
        wraps = sec.get("wrap") or set()
        for i, r in enumerate(rows):
            rr = hr + 1 + i
            is_tot = n_tot and i >= first_tot
            for j, v in enumerate(r):
                c = put(ws, rr, j + 1, v)
                c.border = border
                c.alignment = wrap if j in wraps else top
                if isinstance(v, (int, float)) and j in fmt:
                    c.number_format = fmt[j]
                if is_tot:
                    c.font, c.fill = Font(bold=True), total_fill
                elif j == sec.get("band_col") and v in band_fill:
                    c.fill = band_fill[v]
                elif j in (sec.get("rating_cols") or []) and _rating_band(v):
                    c.fill = band_fill[_rating_band(v)]
            if sec.get("kv") and isinstance(r[1], (int, float)):
                ws.cell(row=rr, column=2).alignment = Alignment(horizontal="left", vertical="top")
        last = hr + len(rows)
        if not rows:
            put(ws, hr + 1, 1, sec.get("empty") or "—").font = Font(italic=True, color="666666")
            last = hr + 1
        if sec.get("note"):
            put(ws, last + 2, 1, sec["note"]).font = Font(italic=True, color="666666")
        if sec["key"] == "summary":
            put(ws, last + 4, 1, rep["no_retaliation"]).font = Font(italic=True, color="666666")
        # Column widths from the content (long text columns wrap at a fixed width).
        for j, h in enumerate(sec["header"]):
            if j in wraps:
                width = 70 if len(sec["header"]) > 2 else 60
            else:
                longest = max([len(str(h))] + [len(str(r[j])) for r in rows if j < len(r) and r[j] is not None])
                width = min(max(longest + 2, 8), 40)
            ws.column_dimensions[get_column_letter(j + 1)].width = width
        if sec.get("kv"):
            ws.column_dimensions["A"].width = 38
        ws.freeze_panes = ws.cell(row=hr + 1, column=2 if len(sec["header"]) > 4 else 1)
        ws.page_setup.paperSize = ws.PAPERSIZE_A4          # printed: A4, wide sheets landscape, fit to width
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = f"{hr}:{hr}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
