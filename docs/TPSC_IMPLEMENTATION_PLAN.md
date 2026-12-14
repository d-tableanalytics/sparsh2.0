# TPSC — Team Productivity Score Card: Phase 1 Implementation Plan

> **Status (2026-12-14):** M0–M11 built on `tpsc_vaid`. Module reference: [TPSC_MODULE.md](TPSC_MODULE.md).
> Open: client answers (§9), browser testing of the three screens, running `scripts/tpsc_readiness.py` on real data.

Branch: `tpsc_vaid` · Sources: `TPSC_Concept_Note_Updated (1).docx`, `Team Productivity Score Card (TPSC) (1) (1).xls` (dummy company, verticals MLD / CBL / SPM), `ORM_Dev_Working 1 (1).docx`.

## 1. What TPSC is

A monthly scorecard per **vertical**, consolidated into a **company** scorecard.

| Score | Concept-note formula |
|---|---|
| KPI | Σ 5 ORM KPI points ÷ total weightage (90) × 100 |
| COLA / OD | (Culture + Ownership + Leadership + Accountability) ÷ 4 |
| ORM | (KPI + COLA) ÷ 2 |
| Other | average of Team Development (training), the vertical's department (DRM) scores, common support-function DRM scores (Accounts / HR / IT) |
| TPSC | (ORM + Other) ÷ 2 |
| Company | every row = average of the verticals' available values; Company TPSC = average of the consolidated rows |

Where a score is missing, only the available scores are averaged (NA ≠ 0).

**Requirements beyond the note:** verticals are configurable per company by Admin / MD (same or different across companies); weights and averaging rules are configurable; metrics fed by existing modules are fetched automatically, metrics whose module does not exist yet (DRM, training) are entered manually and switch to automatic later without losing history.

## 2. Findings that shape the design

### 2.1 Data sources

| Metric | Today | Vertical-level? | Phase 1 |
|---|---|---|---|
| 5 ORM KPIs | `ORM_Configs` / `ORM_Monthly`; score computed only in the browser; total 100 (30/16/20/15/19), not 90 | No vertical field in ORM | Manual |
| Culture / Ownership / Accountability | `tpms_culture` / `tpms_ownership` / `tpms_accountability`, HOD rates each member 0–5 monthly; Σrating ÷ (n×5) × 100 | Via member → `department_id` → vertical | Auto + override |
| Leadership | `tpms_leadership_scores` frozen per (company, cycle, subject); 2-month cycles `YYYY-C1..C6`; anonymity built | Via subject → user → `department_id` (the subject's own `department` field is the legacy role string) | Auto + override, min-leaders floor |
| Department scores | DRM module does not exist; IDF is peer feedback, MD-only | — | Manual |
| Accounts / HR / IT | nowhere | company-wide | Manual, once per month |
| Team Development | no team training % anywhere | — | Manual |

There is no "vertical" concept anywhere in the system; departments are the per-company master `hrms_departments`.

### 2.2 The sample workbook is internally inconsistent

| Where | Formula actually used | Evidence |
|---|---|---|
| Concept note | TPSC = (ORM + Other) ÷ 2 | — |
| MLD / CBL / SPM sheets | ORM = KPI + COLA/200, TPSC = ORM + Other/200 (missing brackets) | MLD Jul 77.78 + 78/200 = 78.168 |
| "TPSC" sheet | vertical TPSC = average of department rows only | MLD Jun (100+51+55+55+55+50)/6 = 61.0 |
| "Company" sheet | flat average of ORM + 15 other rows | Jun 1064.77/16 = 66.548 |

Other gaps: blanks counted as 0 in vertical sheets; per-KPI weights unknown (visible maxima 10/20/10/20/10 sum to 70, not 90; a value of 20.37 exceeds 20); leadership value repeated across both months of a cycle; text in score cells; the same cell differs between sheets.

**Consequence:** every formula choice is configuration, and golden tests pin the engine to the workbook numbers.

## 3. Architecture

```
CONFIG (per company, versioned) ── verticals · metrics · score tree · rules
        │
SOURCE ADAPTERS ── manual │ cola_forms │ leadership │ (later) orm │ drm │ training │ idf │ tpms
        │   fetch(company_id, period, verticals, params) -> {vertical_id: {value, status, detail}}
CALCULATION ENGINE ── pure, Decimal, unit-tested
        │
MONTHLY SNAPSHOT ── publish freezes config + inputs + result
```

### 3.1 Score tree

Sections are nodes in configuration, not code:

```
tpsc  = weighted_average(orm, other)          50 / 50
├─ orm   = weighted_average(kpi, cola)        50 / 50
│  ├─ kpi   = sum_over_max(5 KPI metrics) × 100
│  └─ cola  = average(C, O, L, A)
└─ other = average(training, department metrics, Accounts / HR / IT)
```

Node methods: `sum_over_max`, `average`, `weighted_average`. NA policy per node: `skip` (default) or `zero`.

### 3.2 Collections (`app/models/tpsc.py`)

| Collection | Shape | Indexes |
|---|---|---|
| `tpsc_configs` | `{company_id, version, status: draft\|active\|superseded, effective_from: "YYYY-MM", verticals[], metrics[], nodes[], rules{}, created_by/at, activated_by/at, note}` | unique `(company_id, version)`; `(company_id, status, effective_from)` |
| `tpsc_templates` | global: `{name, description, verticals[] (department names), metrics[], nodes[], rules{}}` | unique `name` |
| `tpsc_values` | `{company_id, period, vertical_id\|null, metric_key, value, status: ok\|na\|pending, origin: manual\|auto\|override, auto_value, auto_status, auto_detail, note, synced_at, updated_by, updated_at}` | unique `(company_id, period, vertical_id, metric_key)`; `(company_id, period)` |
| `tpsc_periods` | `{company_id, period, status: open\|published, config_version, revision, published_by/at, reopen_log[]}` | unique `(company_id, period)` |
| `tpsc_snapshots` | `{company_id, period, revision, config, values, result, published_by/at}` | unique `(company_id, period, revision)` |
| `tpsc_audit` | `{company_id, actor, action, entity, detail, changes[], at}` | `(company_id, at)` |

Embedded shapes:

```
vertical: {id, code, name, order, active, department_ids[]}
metric:   {key, label, scope: vertical|company, department_id?, applies_to: "all"|[vertical_id],
           value_type: points|percent, max, weight, cap, source: {type, params},
           entry_user_ids[], required, order, active}
node:     {key, label, method, children: [metric_key|node_key], weights{}, na_policy}
rules:    {root, company_method: flat_rows|avg_of_verticals|recompute,
           leadership: {month_mapping: both_months|closing_month, min_leaders},
           bands[], decimals, hod_visibility: none|own_vertical|all, client_can_configure}
```

Verticals live inside the config version so that renaming or retiring one never rewrites past months; vertical ids are kept across versions.

Company flag: `companies.tpsc_enabled` (default off), mirrored on `UserResponse` and `/users/me`.

### 3.3 Engine (`app/services/tpsc_engine.py`)

`compute(config, values, period) -> result`, no I/O.

- Per vertical, evaluate the tree bottom-up over metrics applicable to it; company-scope metrics contribute their single value to every vertical.
- `average` / `weighted_average`: over available children (or NA as 0 under `zero`). `sum_over_max`: Σ value ÷ Σ max × 100.
- A node with no available child is NA with a reason, never 0. Optional cap of a value at its max.
- Company: each row = average of the verticals' available values (verified: Company KPI Jun 59.33, Company ORM Jul 63.95). Company TPSC by `company_method`: `flat_rows` (default; concept note step 2; Jun 66.548), `avg_of_verticals` (70.07), `recompute`.
- Output keeps every intermediate value, available/expected counts, NA reasons, band. `Decimal` internally, rounded to `decimals` on output.

### 3.4 Adapters (`app/services/tpsc_sources.py`)

| Adapter | Logic |
|---|---|
| `manual` | value from `tpsc_values` |
| `cola_forms` (`form_type`) | vertical people = active users whose `department_id` ∈ vertical departments; per-person totals from the shared form-ratings helper (moved out of `irm_service._form_totals`, no behaviour change); Σpoints ÷ Σmax × 100; coverage = rated ÷ members |
| `leadership` | cycle for the period per `month_mapping`; published cycles' frozen scores only; subject → user → `department_id` → vertical; average of scored leaders; NA (`anonymity_floor`) below `min_leaders` |

`POST /tpsc/entries/sync` refreshes `auto_value`; an `override` keeps the user's value. Publish syncs first.

**Contract for future modules:** expose the same `fetch` signature; switching a metric's `source.type` is the only TPSC change.

### 3.5 Period lifecycle

- Open: editable, scorecard computed live ("Provisional").
- Publish: sync → required cells must not be `pending` (or `allow_incomplete` + reason) → freeze revision n → edits return 409.
- Reopen (reason required): back to open; republish creates revision n+1.
- A config version cannot take effect on or before a published period.

### 3.6 Access (`app/utils/tpsc_access.py`)

| Action | superadmin / admin | Client MD (`client_rank` ≥ 4) | Assigned entry user | Others |
|---|---|---|---|---|
| Company scope | any (must pass `company_id`) | own | own | own |
| Configure | ✅ | ✅ if `client_can_configure` | — | — |
| Copy-from-company, global templates | ✅ | — | — | — |
| Enter values | ✅ | ✅ | assigned metrics | — |
| View scorecard | ✅ | ✅ | own metrics | per `hod_visibility` |
| Publish / reopen | ✅ | ✅ | — | — |

## 4. API (`/api/tpsc`)

`GET /access` · `GET /config?period=` · `GET /config/versions` · `PUT /config/draft` · `POST /config/draft/validate` · `POST /config/draft/activate` · `POST /config/apply-template` · `POST /config/copy-from` · `GET|POST|PUT /templates` · `GET /entries?period=` · `PUT /entries` · `POST /entries/sync?period=` · `GET /entries/template.xlsx` · `POST /entries/import?dry_run=` · `GET /scorecard?from=&to=` · `POST /periods/{p}/publish` · `POST /periods/{p}/reopen` · `GET /export.xlsx` · `GET /audit` · `PATCH /api/companies/{id}/tpsc-access`

## 5. Files

**Backend, new:** `app/models/tpsc.py`, `app/utils/tpsc_access.py`, `app/routes/tpsc.py`, `app/services/tpsc_engine.py`, `tpsc_config_service.py`, `tpsc_entry_service.py`, `tpsc_sources.py`, `tpsc_period_service.py`, `tpsc_excel.py`, `tpsc_audit.py`, `app/services/form_ratings.py`, `scripts/tpsc_readiness.py`.

**Backend, changed:** `main.py`, `app/db/mongodb.py`, `app/models/company.py`, `app/models/user.py`, `app/routes/user.py`, `app/routes/company.py`, `app/services/irm_service.py` (helper import), `app/services/hrms/tests/test_phase1_foundation.py`.

**Frontend:** `services/tpscApi.js`; `features/tpsc/` (`access.js`, `TpscLayout.jsx`, `scorecard/`, `entry/`, `setup/`, `tpscKit.js`); `App.jsx` routes under a `RequireTpsc` guard; `Sidebar.jsx` entry; `CompanyDetails.jsx` toggle; shared company picker extracted from `pages/IRM/irmUtils.js`.

## 6. Tests

- `test_tpsc_engine.py` — golden values from the workbook: KPI per vertical Jun–Sep, COLA, ORM, Other (MLD 69.22, CBL 88.0), company rows, Company TPSC Jun–Sep 66.55 / 81.98 / 63.20 / 73.19 (`flat_rows`, Company sheet), TPSC-sheet verticals 61.0 / 89.4 / 59.81 and company 70.07 / 85.72 (`avg_of_verticals` on a department-only root); NA skip vs zero; cap; weights; validation.
- `test_tpsc_sources.py` — department → vertical mapping, coverage, leadership floor and month mapping, override survives sync.
- `test_tpsc_config.py` — validation, version resolution, no backdating into published periods.
- `test_tpsc_access.py` — tenant isolation, assigned-only entry, 409 after publish, 403 when disabled.

## 7. Milestones

| # | Step | Done when |
|---|---|---|
| M0 | Pre-checks: leadership cycle/score shapes; `tpsc_readiness.py` | report of `department_id` coverage per company |
| M1 | Flag, models, indexes, router, access, `/access` | app starts, indexes created, flag reaches `/me` |
| M2 | Engine + golden tests | workbook numbers reproduced |
| M3 | Config service/API, default template, versions, copy-from | dummy company configured via API |
| M4 | Entries, manual source, audit | values → correct scorecard |
| M5 | `cola_forms` + `leadership` adapters, sync, override | auto values with coverage on real data |
| M6 | Scorecard API, publish/reopen, snapshots | 409 after publish, revision 2 on republish |
| M7 | Excel import/export | client Jun–Sep data imported, export in client layout |
| M8 | Frontend: api, access, routes, sidebar, Setup | MD configures verticals in UI |
| M9 | Frontend: Data Entry | grid entry, sync, override, publish |
| M10 | Frontend: Scorecard + exports | sheet-like dashboard, PDF / Excel |
| M11 | Hardening, E2E, `docs/TPSC_MODULE.md` | full flow end to end |

## 8. Defaults until the client confirms

| Question | Default (configuration) |
|---|---|
| Final formula | vertical (ORM + Other) ÷ 2; company `flat_rows` |
| KPI maxima | CSI 10, Cost 20, TEI 10, Revenue 20, Process 30 (placeholder to total 90) |
| NA | skip everywhere except the KPI node, which uses `zero` (fixed ÷ 90, as the note's formula and the sheet do); a node with nothing available is NA under either policy; cap on |
| Leadership | cycle value applies to both months; min 3 leaders |
| HOD visibility | none (MD / admin only) |
| Bands | ≥ 85 Excellent; others to be confirmed |

## 9. Open questions for the client

1. Final TPSC formula and Company consolidation method.
2. Per-KPI weightage within 90; cap over-max values?
3. NA handling: skip (note) or zero (sheets)?
4. Leadership 2-month value: both months?
5. Vertical = group of departments? Can one department serve several verticals?
6. Department score: DRM only, or IDF as interim?
7. Who sees what (HOD own vertical or MD only)?
8. Who enters which values, and the monthly deadline?

## 10. Risks

1. Users without `department_id` lower auto COLA coverage — measured in M0, shown in UI, overridable.
2. Current department, not department at rating time — published snapshots freeze history.
3. ORM rewrite must provide vertical-level, backend-computed scores through the adapter contract.
4. Formula disagreements are configuration; only golden expectations change.
