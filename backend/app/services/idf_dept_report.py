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
aggregates, never another department's scores. Setup ▸ Department report decides whether the
HOD sees the rating departments' names (otherwise "Department A", "Department B", …), the
department's rank, and the feedback their own department gave to others.

The numbers are idf_analysis.compute()'s — this module adds no arithmetic of its own.
"""
import re
from typing import Dict, List, Optional

from fastapi import HTTPException

from app.db.mongodb import get_collection

DEPT_REPORT_DEFAULTS = {"hod_rater_names": True, "hod_rank": True, "hod_given": True}
TREND_CYCLES = 6
_ACTION_FIELDS = ("type", "band", "category", "stage", "led_by", "response_time", "steps", "parameter",
                  "feedback_from", "current_score", "owner_name", "target_date", "review_date",
                  "review_every_days", "rescore_date", "rescore_pct", "rescore_band", "status",
                  "process_fix", "coach_department", "overdue", "review_due")


def clean_settings(raw) -> dict:
    """Setup ▸ Department report: three yes/no switches for what an HOD sees."""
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


def _alias_map(cycle: dict, dept_id: str) -> Dict[str, str]:
    """Rating department name -> "Department A/B/…" (stable: by name), for hidden rater names."""
    names = sorted({p["giver_name"] for p in cycle.get("pairs") or [] if p.get("receiver_dept_id") == dept_id},
                   key=str.lower)
    return {n: f"Department {chr(65 + i) if i < 26 else i + 1}" for i, n in enumerate(names)}


def _masker(aliases: Optional[Dict[str, str]]):
    """A function hiding rater names in a value (exact name) or in free text (whole words)."""
    if not aliases:
        return (lambda v: v), (lambda t: t)
    pats = [(re.compile(r"(?<![\w])" + re.escape(n) + r"(?![\w])"), a)
            for n, a in sorted(aliases.items(), key=lambda kv: -len(kv[0]))]

    def name(v):
        return aliases.get(v, v) if v else v

    def text(t):
        if not t:
            return t
        for p, a in pats:
            t = p.sub(a, t)
        return t
    return name, text


async def department_report(user: dict, dept_id: str, cycle_id: Optional[str], company_id: Optional[str]) -> dict:
    from app.services.idf_service import departments, settings as idf_settings
    from app.services.idf_analysis import analyse, compute, submissions_for, _action_out, _steps, COLL_ACTIONS, \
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
    show = {"rater_names": st["hod_rater_names"] if hod else True, "rank": st["hod_rank"] if hod else True,
            "given": st["hod_given"] if hod else True}
    base = {"role": role, "company_id": cid,
            "department": {"id": dept_id, "name": dept["name"], "heads": [h["name"] for h in dept["heads"]]},
            "departments": [{"id": d["id"], "name": d["name"]} for d in depts.values() if mine is None or d["id"] in mine],
            "cycles": [_cycle_row(c) for c in visible], "show": show,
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
    aliases = None if show["rater_names"] else _alias_map(chosen, dept_id)
    mname, mtext = _masker(aliases)
    pairs_in = [p for p in chosen.get("pairs") or [] if p.get("receiver_dept_id") == dept_id]
    c = result["company"]
    out = {**base,
           "cycle": {**_cycle_row(chosen), "deadline": chosen.get("deadline"), "completed_at": chosen.get("completed_at"),
                     "provisional": chosen.get("status") != "Completed"},
           "parameters": result["parameters"],
           "company": {k: c.get(k) for k in ("pct", "band", "stage", "param_pct", "weakest_param",
                                              "weakest_param_pct", "previous_pct")},
           "rated": bool(d and d["pct"] is not None),
           "raters_total": len(pairs_in),
           "raters_submitted": sum(1 for p in pairs_in if p.get("status") == "Completed"),
           "pending_raters": sorted((mname(p["giver_name"]) for p in pairs_in if p.get("status") != "Completed"),
                                    key=str.lower)}

    if out["rated"]:
        scored = [x for x in result["departments"] if x["pct"] is not None]
        out["score"] = {k: d.get(k) for k in ("pct", "band", "stage", "param_pct", "param_avg", "weakest_param",
                                              "weakest_param_pct", "lowest_rater_pct", "previous_pct",
                                              "change", "dropped")}
        out["score"].update({"lowest_rater": mname(d.get("lowest_rater")), "category": CATEGORY.get(d["band"]),
                             "led_by": LED_BY.get(d["band"]), "response_time": RESPONSE_TIME.get(d["band"]),
                             "rank": (1 + sum(1 for x in scored if x["pct"] > d["pct"])) if show["rank"] else None,
                             "rank_of": len(scored) if show["rank"] else None})
        out["leadership_focus"] = P.LEADERSHIP_FOCUS.get(d.get("stage"))
        rels = sorted((r for r in result["relationships"] if r["to_id"] == dept_id and r["pct"] is not None),
                      key=lambda r: (r["pct"], r["from"].lower()))
        out["raters"] = [{"from": mname(r["from"]), "ratings": r["ratings"], "pct": r["pct"], "band": r["band"],
                          "weakest": r["weakest"]} for r in rels]
        out["feedback"] = {k: [{**x, "from": mname(x["from"]), "text": mtext(x["text"])} for x in d[k]]
                           for k in ("strengths", "improvements", "comments")}
    else:
        out["score"], out["raters"], out["feedback"] = None, [], {"strengths": [], "improvements": [], "comments": []}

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
        if aliases:
            # Rebuild the steps with the alias: free-text replacement would also hit words like
            # "HR" in "the MD and HR hold…".
            row["steps"] = _steps(a.get("band"), dept=a.get("department"), weakest=a.get("parameter"),
                                  lowest=mname(a.get("feedback_from")), target=a.get("target_date"),
                                  rescore=a.get("rescore_date"), drop=a.get("type") == "Strengthen (score drop)",
                                  coach=a.get("coach_department"), company=a.get("type") == "Company-wide repair")
        row["feedback_from"] = mname(row["feedback_from"])
        row["steps"] = row.get("steps") or []
        out["actions"].append(row)
    order = {"Red": 0, "Amber": 1, "Green": 2}
    out["actions"].sort(key=lambda a: (order.get(a.get("band"), 3), a.get("type") or ""))

    ys = await get_collection(P.COLL_RESPONSES).find_one({"company_id": cid, "cycle_id": str(chosen["_id"]),
                                                          "department_id": dept_id})
    out["you_said"] = None if not ys else {
        "id": str(ys["_id"]), "status": ys.get("status"), "due_date": ys.get("due_date"),
        "overdue": P._resp_out(ys, False)["overdue"], "items": ys.get("items") or [], "note": ys.get("note") or "",
        "raters": [mname(n) for n in ys.get("raters") or []], "submitted_at": ys.get("submitted_at")}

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
                         "their_action": ({"type": their[r["to_id"]].get("type"), "status": their[r["to_id"]].get("status")}
                                          if r["to_id"] in their else None),
                         "they_answered": answered.get(r["to_id"], False)} for r in given]
    return out


async def department_pdf(user: dict, dept_id: str, cycle_id: Optional[str], company_id: Optional[str]):
    """The report above as a PDF — exactly what the caller may see, nothing more."""
    from app.services.idf_reports import _company_name
    from app.services.idf_service import audit
    rep = await department_report(user, dept_id, cycle_id, company_id)
    if not rep.get("cycle") or not rep.get("rated"):
        raise HTTPException(status_code=409, detail="There are no results for this department in this cycle.")
    data = render_pdf(rep, await _company_name(rep["company_id"]))
    await audit(rep["company_id"], user, "department report downloaded",
                {"department": rep["department"]["name"], "cycle_id": rep["cycle"]["id"]})
    safe = re.sub(r"[^A-Za-z0-9]+", "_", rep["department"]["name"]).strip("_") or "Department"
    return f"Department_Report_{safe}_{rep['cycle']['period']}.pdf", data


def render_pdf(rep: dict, company_name: str) -> bytes:
    import io
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=8, leading=10)
    fill = {"Red": colors.HexColor("#F8D7DA"), "Amber": colors.HexColor("#FFF3CD"), "Green": colors.HexColor("#D4EDDA")}

    def P_(v):
        return Paragraph("" if v is None else escape(str(v)), small)

    def table(header, rows, band_idx=None, widths=None):
        data = [[Paragraph(f"<b>{escape(h)}</b>", small) for h in header]] + [[P_(v) for v in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        stl = [("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE3FF"))]
        if band_idx is not None:
            for i, r in enumerate(rows, start=1):
                if r[band_idx] in fill:
                    stl.append(("BACKGROUND", (band_idx, i), (band_idx, i), fill[r[band_idx]]))
        t.setStyle(TableStyle(stl))
        return t

    s, c, params = rep["score"], rep["company"], rep["parameters"]
    name, period = rep["department"]["name"], rep["cycle"]["period"]
    story = [Paragraph(escape(f"{name} — Department Report"), styles["Title"]),
             Paragraph(escape(f"{company_name} · Inter-Departmental Feedback · cycle {period} · Confidential"), styles["Italic"]),
             Spacer(1, 4 * mm),
             Paragraph("1. Score", styles["Heading2"]),
             table(["Score %", "Band", "Team stage", "Change", "Rank", "Company %", "Raters"],
                   [[s["pct"], s["band"], s.get("stage"), s.get("change"),
                     f"{s['rank']} of {s['rank_of']}" if s.get("rank") else "—", c.get("pct"),
                     f"{rep['raters_submitted']} of {rep['raters_total']}"]], band_idx=1),
             Paragraph(escape(f"{s.get('category')} · led by {s.get('led_by')} · {s.get('response_time')}. "
                              f"Leadership focus: {rep.get('leadership_focus') or '—'}"), small),
             Paragraph("2. Parameter scorecard", styles["Heading2"]),
             table(["Parameter", f"{name} %", "Company %", "Gap"],
                   [[p["name"], s["param_pct"].get(p["code"]), c["param_pct"].get(p["code"]),
                     (round(s["param_pct"][p["code"]] - c["param_pct"][p["code"]], 1)
                      if s["param_pct"].get(p["code"]) is not None and c["param_pct"].get(p["code"]) is not None else None)]
                    for p in params]),
             Paragraph("3. Score by rating department", styles["Heading2"]),
             table(["Rating department"] + [p["name"] for p in params] + ["Score %", "Band", "Weakest"],
                   [[r["from"]] + [r["ratings"].get(p["code"]) for p in params] + [r["pct"], r["band"], r["weakest"]]
                    for r in rep["raters"]] or [["—"] * (len(params) + 4)], band_idx=len(params) + 2)]
    if rep["pending_raters"]:
        story.append(Paragraph(escape("Not submitted (not counted): " + ", ".join(rep["pending_raters"])), small))
    if len(rep["trend"]) > 1:
        story += [Paragraph("4. Trend", styles["Heading2"]),
                  table(["Cycle", f"{name} %", "Company %"], [[t["period"], t["pct"], t["company_pct"]] for t in rep["trend"]])]
    fb = rep["feedback"]
    story += [Paragraph("5. What the raters said", styles["Heading2"]),
              table(["Type", "From", "Parameter", "Comment"],
                    [["Does well", x["from"], "", x["text"]] for x in fb["strengths"]]
                    + [["Should improve", x["from"], "", x["text"]] for x in fb["improvements"]]
                    + [["Comment", x["from"], x.get("parameter"), x["text"]] for x in fb["comments"]] or [["—", "", "", ""]],
                    widths=[25 * mm, 30 * mm, 30 * mm, 101 * mm]),
              Paragraph("6. Action plan", styles["Heading2"]),
              table(["Type", "Band", "From", "Parameter", "Steps", "Owner", "Target", "Status"],
                    [[a.get("type"), a.get("band"), a.get("feedback_from"), a.get("parameter"),
                      " ".join(f"{i}. {x}" for i, x in enumerate(a.get("steps") or [], 1)),
                      a.get("owner_name"), a.get("target_date"), a.get("status")] for a in rep["actions"]] or [["—"] * 8],
                    band_idx=1, widths=[22 * mm, 13 * mm, 20 * mm, 22 * mm, 61 * mm, 20 * mm, 16 * mm, 14 * mm])]
    ys = rep.get("you_said")
    if ys:
        story += [Paragraph("7. You said, we did", styles["Heading2"]),
                  Paragraph(escape(f"Status: {ys['status']} · due {ys.get('due_date')}"), small)]
        if ys["items"]:
            story.append(table(["What will change", "By when"], [[i["what"], i["by_when"]] for i in ys["items"]]))
    if rep.get("given"):
        story += [Paragraph(escape(f"8. Feedback {name} gave"), styles["Heading2"]),
                  table(["Rated department"] + [p["name"] for p in params] + ["Score %", "Their action"],
                        [[g["to"]] + [g["ratings"].get(p["code"]) for p in params] + [g["pct"],
                         f"{g['their_action']['type']} · {g['their_action']['status']}" if g.get("their_action") else "—"]
                         for g in rep["given"]])]
    story += [Spacer(1, 4 * mm), Paragraph(escape(rep["no_retaliation"]), small)]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm,
                      topMargin=12 * mm, bottomMargin=12 * mm).build(story)
    return buf.getvalue()
