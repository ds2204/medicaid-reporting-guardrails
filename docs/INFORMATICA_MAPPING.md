# Informatica design: designed to port to, not run in this repo

How I would express the same guardrails as an Informatica PowerCenter (or IDMC) mapping.
This is a **transformation-level design**, not an exported mapping; nothing here was
built or run in Informatica. The goal is to show that the logic is tool-independent:
each guardrail maps to standard transformations.

## Mapping overview

```
 SQ_SOURCE_CLAIMS ─┐
                   ├─► LKP_PROVIDER_REF ──► EXP_LABEL_FLAGS ─┬─► AGG_MONTHLY_TOTALS ─► EXP_COMPARE ─► RTR_SEVERITY ─┬─► TGT_AUDIT_LOG
 SQ_SUBMISSION ────┘    (default             (UNAVAILABLE,   │   (counts, net,          (diff %,       (BLOCK / WARN /  ├─► TGT_ALERT_QUEUE (BLOCK)
                        'UNAVAILABLE')        dup flags)     │    gross per month)      PSI, msg)       PASS)           └─► TGT_REVIEW_QUEUE (WARN)
                                                             │
                                                             └─► SRT_BY_CLAIM_KEY ─► EXP_DUP_FLAG ─► TGT_DUPLICATE_EXCEPTIONS
```

## Transformations

| Step | Transformation | What it does | Guardrail |
|---|---|---|---|
| 1 | **Source Qualifier** (`SQ_SOURCE_CLAIMS`, `SQ_SUBMISSION`) | Reads one reporting month from each side, filtered in the SQL override on `report_month` so only that month's partition is read. | All |
| 2 | **Lookup** (`LKP_PROVIDER_REF`) on `provider_id` + `snapshot_month` | Connected lookup with **default value `'UNAVAILABLE'`** for `county_code` and `provider_type` when no match is found. This replaces the inner join that silently dropped rows. Unconnected rows are never filtered out. | Join coverage |
| 3 | **Expression** (`EXP_LABEL_FLAGS`) | `is_unmatched = IIF(county_code = 'UNAVAILABLE', 1, 0)`; `abs_paid = ABS(paid_amount)`. | Join coverage, paid |
| 4 | **Aggregator** (`AGG_MONTHLY_TOTALS`) grouped by `report_month` (and `eligibility_category` for the mix) | `COUNT(*)`, `SUM(paid_amount)` (net), `SUM(abs_paid)` (gross), `SUM(is_unmatched)`, category counts. Sorted input on `report_month` keeps the aggregator cache small. | Row count, paid, coverage, mix |
| 5 | **Sorter + Expression** (`SRT_BY_CLAIM_KEY`, `EXP_DUP_FLAG`) | Sort by `claim_id, claim_version, load_batch_id`; variable ports compare each row's key with the previous row to flag copy number > 1. A **Rank** transformation (top 1 per key) is an alternative. Flagged rows go to a duplicate exceptions target. | Duplicates |
| 6 | **Expression** (`EXP_COMPARE`) | Joins source and submission totals (via a Joiner on `report_month`), computes diff %, compares with thresholds passed in as **mapping parameters** from a parameter file (the equivalent of the YAML config), and builds the plain-English message. PSI needs the baseline mix, so it is computed in a small pre-step (or a stored procedure) and joined in. | All |
| 7 | **Router** (`RTR_SEVERITY`) | Groups: `BLOCK` (breach on a BLOCK check), `WARN`, `PASS`. | Severity |
| 8 | **Targets** | `TGT_AUDIT_LOG` receives **every** result row (run id, check, month, status, metric, threshold, message). `TGT_ALERT_QUEUE` receives BLOCK rows only. `TGT_REVIEW_QUEUE` receives WARN rows for sign-off. | Audit trail, alerting |

## Workflow-level controls

- **Session parameter file** holds thresholds and severities, versioned in git, so a
  threshold change is reviewed like code.
- A **Decision task** after the session checks whether any BLOCK rows were written; if
  so, the workflow fails and the downstream submission session does not run. This is
  the same gate as the Python pipeline's exit code 1.
- **Separate audit target** (not the session log) so results survive log rotation and
  can be queried during an audit.

## What I would confirm with the client's Informatica team first

- Whether reference lookups are cached, and how the cache is refreshed when a new
  provider snapshot lands mid-cycle (a stale cache is another way to "lose" a county).
- How rejected rows are handled today (reject files, error tables) and whether those
  counts are reconciled. A rejected row is a dropped row.
- Naming conventions and parameter file standards already in place.
