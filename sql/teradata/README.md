# Teradata port: designed to port to, not run in this repo

These files show how I would carry the key guardrails over to a Teradata
environment. They are a **port of the Spark SQL in `sql/`**, written against Teradata
syntax and documentation. They were **not executed in this repo** (no Teradata system
is used here), so treat them as a reviewed starting point, not tested code.

| File | Mirrors | What changes on Teradata |
|---|---|---|
| `00_ddl_claims.sql` | input tables | MULTISET table, primary index, monthly partitioning, statistics |
| `01_row_count_reconciliation.sql` | `sql/01_...` | No change in logic |
| `02_paid_amount_reconciliation.sql` | `sql/02_...` | No change in logic |
| `04_reference_join_coverage.sql` | `sql/04a/04b` | Volatile table instead of a temp view |
| `05_duplicate_claims.sql` | `sql/05_...` | Uses `QUALIFY` to list duplicate rows directly |

## Loading large claims files

How I would approach it:

1. **Bulk load into an empty staging table** with Teradata Parallel Transporter (TPT)
   using the Load operator (the FastLoad protocol). FastLoad-style loads need an empty
   target table, which suits a fresh staging table per run.
2. **Run the guardrails against staging** before anything reaches the reporting tables.
3. **INSERT-SELECT into the reporting table** only when no BLOCK check failed.

Two Teradata behaviors matter for this project specifically:

- **FastLoad discards exact duplicate rows**, and a **SET table** silently rejects
  duplicate rows on INSERT-SELECT. Both would *hide* a retried load instead of
  surfacing it. That is why the claims tables are **MULTISET** and duplicates are
  caught by an explicit check on the business key `(claim_id, claim_version)`, which
  also catches copies that are not byte-identical (for example, a different load timestamp).
- **Row counts from the load utility** (rows read, applied, rejected to error tables)
  should be captured and reconciled too. A row in an error table is a row that did not
  arrive, the same failure mode as the inner join in this project.

## Primary index and data distribution

- **Primary index `claim_id`** (non-unique): high cardinality, so rows spread evenly
  across AMPs, and every version of a claim (original, void, replacement) lands on the
  same AMP. The duplicate check partitions by `claim_id, claim_version`, so it runs
  AMP-local without redistributing the large table.
- **Partitioned by `report_month`**: every guardrail filters or groups by month, so
  partition elimination keeps a monthly run from scanning the full history.
- **Provider reference** is small; the optimizer will typically duplicate it to every
  AMP for the join, so its primary index matters less. `provider_id` is the natural choice.
- **Collect statistics** on `report_month`, `provider_id` and `(claim_id, claim_version)`
  after each load so the optimizer has accurate row estimates.
- Watch **skew**: a default or placeholder `claim_id` (for example, all zeros on rejected
  records) would pile rows onto one AMP. Checking skew after load is part of the runbook.
