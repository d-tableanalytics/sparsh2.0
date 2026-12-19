# TPSC — Team Productivity Score Card

Developer reference for the module as built (Phase 1). Background, findings and the original
plan: [TPSC_IMPLEMENTATION_PLAN.md](TPSC_IMPLEMENTATION_PLAN.md).

## 1. What it does

A monthly scorecard per **vertical** (business unit) of a company, consolidated into a
**company** scorecard. Each company owns its configuration: verticals, metrics, how
metrics combine into scores (the *score tree*) and rules. Values come from other modules
where they exist (TPMS Culture / Ownership / Accountability forms, Leadership Score) and are
entered by hand or imported from Excel where they do not (ORM KPIs, DRM department scores,
training). A month is **published** to freeze it.

The default configuration is the concept note:

```
tpsc  = weighted_average(orm 1, other 1)
├─ orm   = weighted_average(kpi 1, cola 1)
│  ├─ kpi   = sum_over_max(CSI, Cost, TEI, Revenue, Process)   ÷ 90 × 100, gaps count 0
│  └─ cola  = average(Leadership, Culture, Ownership, Accountability)
└─ other = average(Training, <department scores>, Accounts, HR, IT)
Company TPSC = average of the company ORM row and every Other row   (flat_rows)
```

It reproduces the sample workbook's Company sheet (Jun–Sep 2026: 66.55 / 81.98 / 63.20 /
73.19) and, with a department-only root and `avg_of_verticals`, its TPSC sheet.

## 2. Concepts

| Term | Meaning |
|---|---|
| Vertical | A business unit scored on its own. Holds a list of department master ids (`hrms_departments`); people reach a vertical through `users.department_id`. |
| Metric | A row of the scorecard. `scope` vertical (one value per vertical) or company (one value used by every vertical, e.g. common support functions). `value_type` percent (0–100) or points (of `max`). |
| Node | A score that combines metrics or other nodes: `sum_over_max`, `average`, `weighted_average`. `na_policy` skip (default) or zero. |
| Root | The node shown as each vertical's TPSC (`rules.root`). |
| Cell | One value: (company, period, vertical or none, metric) with status `ok` / `na` / `pending`. **NA is never 0.** |
| Origin | `manual`, `auto` (from a module) or `override` (a person replaced a module value, with a reason). |
| Configuration version | `draft` → `active` (from `effective_from`) → `superseded`. Resolution is always by period. |
| Published month | Locked; its snapshot (configuration + cells + result) is what the scorecard shows. |

## 3. Code map

**Backend**

| File | Responsibility |
|---|---|
| `app/models/tpsc.py` | Collections, vocabulary, request models, `TPSC_INDEXES` |
| `app/services/tpsc_engine.py` | `compute()` and `validate_config()` — pure, Decimal |
| `app/services/tpsc_defaults.py` | Default structure (concept note), `add_department_metric` |
| `app/services/tpsc_config_service.py` | Versions, drafts, activation, templates, copy-from-company |
| `app/services/tpsc_entry_service.py` | Entry grid, saving cells, sync, live scorecard |
| `app/services/tpsc_sources.py` | Source adapter registry (`cola_forms`, `leadership`) |
| `app/services/tpsc_period_service.py` | Publish, reopen, snapshots |
| `app/services/tpsc_excel.py` | Import template, import (preview/commit), export |
| `app/services/tpsc_audit.py` | `tpsc_audit` trail |
| `app/services/form_ratings.py` | Per-person rating totals, shared with IRM |
| `app/utils/tpsc_access.py` | Company scoping and capability flags |
| `app/routes/tpsc.py` | `/api/tpsc/*` |
| `scripts/tpsc_readiness.py` | Read-only report: department_id coverage for COLA-by-vertical |

Also touched: `main.py` (router), `app/db/mongodb.py` (`_ensure_tpsc_collections`),
`companies.tpsc_enabled` (`models/company.py`, `models/user.py UserResponse`,
`routes/user.py /me`, `routes/company.py PATCH /{id}/tpsc-access`).

**Frontend** (`frontend/src`)

| File | Responsibility |
|---|---|
| `services/tpscApi.js` | Every endpoint |
| `features/tpsc/tpscKit.js`, `TpscBits.jsx` | Helpers, access hook, shared components |
| `features/tpsc/TpscSetup.jsx` + `setup/*` | Setup: draft lifecycle, Verticals, Metrics, Score tree, Rules, Versions |
| `features/tpsc/TpscEntry.jsx` + `entry/*` | Data Entry: grid, cell dialog, import, publish, reopen |
| `features/tpsc/TpscScorecard.jsx` + `scorecard/*` | Scorecard: tabs, tiles, trend chart, sheet table, Excel/PDF |
| `features/tpsc/tpscHelpText.js` | **Every word of in-app help**: field tips, page step guides, Help panels |
| `features/tpsc/TpscHelp.jsx` | `InfoTip` (ⓘ), `Field` (label + ⓘ + control), `PageGuide`, `HelpLauncher` (Help panel) |

**In-app help.** Each page has a Help button in its header (side panel: steps, worked example,
questions, glossary), a "How this works" step guide (HRMS `ProcessGuide`, hideable, remembers
that per page) and an ⓘ next to fields. To add a tip: add an entry to `TIPS` in
`tpscHelpText.js` and pass its id (`<Field tip="…">` or `<InfoTip id="…">`). Write simple
English with a made-up example; never client data. `tpscHelpText.test.js` fails if a screen
uses a tip id that does not exist, if a tip is unused, or if the worked example does not add up.

Routes `/tpsc`, `/tpsc/entry`, `/tpsc/setup` behind `RequireTpsc` (App.jsx); sidebar entries
from `GET /tpsc/access` (Sidebar.jsx); module toggle on Company Details.

## 4. Data model

| Collection | Key / unique | Notes |
|---|---|---|
| `tpsc_configs` | `(company_id, version)`; one `draft` per company (partial unique) | Embeds verticals, metrics, nodes, rules. Only drafts are edited. |
| `tpsc_templates` | `name` | Global; departments stored by **name**. |
| `tpsc_values` | `(company_id, period, vertical_id, metric_key)` | `vertical_id` null for company-scope metrics. Keeps `auto_value/auto_status/auto_detail` beside an override. |
| `tpsc_periods` | `(company_id, period)` | `open` / `published`, `revision`, `reopen_log[]`. |
| `tpsc_snapshots` | `(company_id, period, revision)` | Append-only. Self-contained: `compute(config, values)` reproduces `result`. |
| `tpsc_audit` | `(company_id, at)` | Every configuration, value, sync, import, publish, reopen, toggle. |

## 5. Calculation rules (engine)

- Per vertical, bottom-up over metrics that apply to it. A metric that does not apply is
  `not_applicable` and is neither available nor expected.
- `sum_over_max`: Σ points ÷ Σ max × 100 (a node child counts as value of 100).
  `average` / `weighted_average`: over percent values (points converted via max).
- `na_policy: skip` averages what is available; `zero` counts gaps as 0 — but a node with
  **nothing** available is NA under either policy, never 0.
- Optional `cap` of a value at its metric's max.
- Company row = mean of the verticals' available values; company-scope metrics carry their
  single value. Company TPSC by `company_method`: `flat_rows` (default), `avg_of_verticals`,
  `recompute`. The company root row always equals the Company TPSC.
- Output keeps every intermediate value with `available` / `expected` counts and NA reasons.

## 6. Adding a module as a source (DRM, the new ORM, training, …)

This is the contract every future module implements. Nothing else in TPSC changes.

1. Write an adapter in `tpsc_sources.py` (or a module of its own, imported there):

   ```python
   async def fetch_drm(ctx: SourceContext, params: dict) -> Dict[Optional[str], dict]:
       """{target: {"value": float | None, "status": "ok" | "na" | "pending", "detail": {...}}}"""
   ```

   - `ctx.targets` lists the vertical ids (or `None` for a company-wide metric) to answer for;
     `ctx.verticals` carries each vertical's `department_ids`; `ctx.people()` the company's
     people with their `department_id`; `ctx.period` is `YYYY-MM`.
   - `pending` = the module has nothing yet; `na` = a definite "no score" (say why in
     `detail.reason`). Never return 0 for "no data".
   - `detail` explains the number (counts, coverage). Never put an individual's identity in it.
   - Values on the metric's own scale (percent 0–100, or points of `max`).
2. Register it: `SOURCES["drm"] = fetch_drm` and add `"drm"` to `SOURCE_TYPES` in
   `models/tpsc.py` (and a label in `SOURCE_LABEL`, `features/tpsc/tpscKit.js`).
3. In TPSC ▸ Setup, change the metric's *Value comes from* to the new source and activate
   the draft from the month the module goes live. Earlier months keep their manual values
   and snapshots; overrides keep working.
4. Add adapter tests next to `tests/test_tpsc_sources.py`.

**ORM specifically:** today ORM has no vertical dimension and computes scores in the
browser. The reworked ORM should store a vertical (or department) on each KPI line and
compute KPI points server-side; its adapter then returns each KPI's points per vertical for
the five `kpi_*` metrics (or for whatever KPI metrics the company configures).

## 7. Access

| Capability | Staff (superadmin/admin) | Client MD (clientadmin / governance MD) | Assigned entry user | HOD |
|---|---|---|---|---|
| Company | any (must pass `company_id`) | own | own | own |
| Configure | ✅ | ✅ unless `rules.client_can_configure` is off | — | — |
| Templates (create/update/delete), copy-from-company | ✅ | — | — | — |
| Enter values | ✅ | ✅ | assigned metrics, every vertical | — |
| Sync, publish, reopen | ✅ | ✅ | — | — |
| Scorecard | ✅ | ✅ | — | per `rules.hod_visibility` (none / own_vertical / all); never company totals unless `all` |

A client user of a company with `tpsc_enabled` off gets 403 everywhere; staff keep access.
`GET /tpsc/config` hides `entry_user_ids` from anyone who cannot configure.

## 8. API (`/api/tpsc`)

| Method | Path | Capability |
|---|---|---|
| GET | `/access` | — |
| GET | `/departments`, `/people` | configure |
| GET | `/config?period=` | view |
| GET | `/config/versions`, `/config/draft` | configure |
| POST / PUT / DELETE | `/config/draft` | configure |
| POST | `/config/draft/validate`, `/config/draft/activate` | configure |
| POST | `/config/apply-template` | configure |
| POST | `/config/copy-from` | staff |
| GET / POST / PUT / DELETE | `/templates[/{id}]` | list: configure; change: staff |
| GET / PUT | `/entries?period=` | view / enter |
| POST | `/entries/sync?period=` | MD / staff |
| GET | `/entries/template.xlsx?period=` | enter |
| POST | `/entries/import` (multipart: file, dry_run) | enter |
| GET | `/scorecard?period=` or `?start=&end=` (≤ 24 months) | view (MD / staff / HOD per rule) |
| GET | `/export.xlsx` | as scorecard |
| GET | `/periods` | view |
| POST | `/periods/{p}/publish`, `/periods/{p}/reopen` | publish |
| GET | `/periods/{p}/snapshots[/{revision}]` | publish |
| PATCH | `/api/companies/{id}/tpsc-access` | staff |

Errors: 422 with `{message, errors[]}` (all-or-nothing saves and imports; import errors name
the Excel row) or `{message, missing[]}` (publish with required cells pending); 409 for a
published month, a stale `expected_updated_at`, a concurrent draft or publish, or a
configuration that would take effect on a published month.

## 9. Operations

- **Enable:** Company Details ▸ TPSC toggle (Admin / Super Admin).
- **Readiness for automatic COLA:** `cd backend && python scripts/tpsc_readiness.py` —
  read-only; shows per company how many people carry a valid `department_id` and how much of
  the recent rating / leadership data would reach a vertical. Low coverage → fill
  `department_id` on users, or enter COLA by hand meanwhile.
- **Monthly flow:** Data Entry ▸ Refresh from modules → enter / import the rest → Publish.
  Corrections: Reopen (reason) → fix → Publish (revision n+1).
- **History:** never edit `tpsc_snapshots`; publish a new revision instead.

## 10. Tests

All self-contained (in-memory collections). From `backend/`, `PYTHONPATH=.`:

| Test | Covers |
|---|---|
| `tests/test_tpsc_engine.py` | Engine against the sample workbook; policies; validation |
| `tests/test_tpsc_access.py` | Flag, scoping, capabilities, config resolution |
| `tests/test_tpsc_config.py` | Drafts, activation, versions, copy-from, templates, people |
| `tests/test_tpsc_entries.py` | Grid, saving, overrides, live scorecard |
| `tests/test_tpsc_sources.py` | COLA forms and Leadership adapters, sync |
| `tests/test_tpsc_periods.py` | Publish, lock, snapshot, reopen |
| `tests/test_tpsc_excel.py` | Template, import, export |
| `tests/test_tpsc_e2e.py` | The whole flow, toggles, concurrent draft / publish |

Frontend: `npm test` in `frontend/` runs `features/tpsc/tpscHelpText.test.js` (help text).

Also keep green: `app/services/hrms/tests/test_phase1_foundation.py` (flag declared on
`UserResponse`) and `scripts/validate_irm_checklist.py` (shared form helper).

## 11. Known gaps and open questions

- Client to confirm: final formula and company method, per-KPI maxima within 90 (the
  defaults are placeholders), NA rule, leadership month mapping, vertical definition,
  DRM vs IDF for department scores, HOD visibility, who enters what and by when.
- No automatic sources yet for ORM KPIs, DRM, training (manual / Excel until those modules
  provide an adapter).
- COLA by vertical uses each person's **current** department; published snapshots freeze
  history.
- No reminders or notifications for entry deadlines (Phase 2).
