# Design notes

How I approached this, in three steps: **Discover & Assess**, then **Design & Chart
the Steps**, then **Deliver & Support**. All data is synthetic; where I describe
production, it is how I would approach it, not something I have run against real
Medicaid data.

---

## 1. Discover & Assess

### The problem

When two reports give different numbers for the same metric, people stop acting on
the numbers and start arguing about them. In state Medicaid reporting the stakes are
higher than usual: monthly and federal submissions shape oversight and funding, and
behind every row is a person whose coverage or care the number describes.

Most reporting pipelines protect themselves with one check: **do the row counts match
the source?** That check is necessary, but the most dangerous errors pass it.

This idea comes from my own research work. While reproducing a dataset, automated
consistency checks I had written caught a tagging error that mislabeled 182 of 186
phrases, and I traced 157 records that were silently failing to join. Nothing looked
wrong on the surface. Every count was plausible.

### What can go wrong silently

I grouped silent failures into three kinds and planted one of each:

| Kind | Planted defect | Row count | Paid total |
|---|---|---|---|
| **Meaning changes** | March: a crosswalk change maps 3 of 4 expansion aid codes to DISABLED | unchanged | unchanged |
| **Rows disappear** | July: provider reference refresh is missing one county; an inner join drops its claims | lower | lower |
| **Rows multiply** | October: a retried load appends one batch a second time | higher | higher |

### What must *not* raise an alarm

A guardrail that cries wolf gets muted, and a muted guardrail protects nobody. So the
synthetic data carries the normal noise of claims data, and every check has to stay
quiet through it:

- **Seasonality:** volume swings about 15% between the summer low and the winter high.
- **Late-arriving claims:** about 20% of claims are adjudicated 1-3 months after service.
- **Adjustments:** about 3.5% of each month's volume voids earlier claims (negative
  amounts), half of those with a replacement.
- **Gradual drift:** the expansion population grows slowly through the year.

---

## 2. Design & Chart the Steps

### Layered checks

| # | Check | Severity | Catches | Why it exists |
|---|---|---|---|---|
| 1 | Row count vs source | BLOCK | rows lost or multiplied | The standard check. Cheap and necessary, not sufficient. |
| 2 | Paid amount vs source (net and gross) | BLOCK | dollars lost or multiplied, offsetting errors | Counts can match while dollars do not. |
| 3 | Eligibility mix (PSI) | WARN 0.10 / BLOCK 0.25 | meaning changes | The one that catches what counts cannot. |
| 4 | Provider join coverage | BLOCK | rows a join would drop | Turns a silent drop into a labeled, visible exception. |
| 5 | Duplicate claim versions | BLOCK | retried or doubled loads | Names the batch, so the fix is obvious. |
| 6 | General drift, every categorical column | WARN | problems nobody wrote a check for | A safety net for the unknown. |

Each check is a small function: SQL computes the numbers, Python compares them with
thresholds from `config/guardrails.yaml` and writes a plain-English message.

### Key decisions

**Reconcile on adjudication month, not service month.** Late-arriving claims would make
service-month counts disagree every month for perfectly normal reasons. Both sides are
cut on `report_month`, so a clean month matches exactly and the tolerance can be 0%.

**Net and gross paid, not just net.** Voids are negative. If a $100 claim and an
unrelated -$100 void both go missing, net paid still matches. Gross (sum of absolute
values) does not. There is a test for exactly this case.

**Why PSI for the mix shift.** The Population Stability Index measures *how much* a
distribution moved, in one number per month, with widely used rule-of-thumb thresholds
(under 0.10 stable, 0.10-0.25 investigate, over 0.25 significant). I chose it over a
chi-square test on purpose: with thousands or millions of rows, a significance test
flags trivially small shifts as "significant". PSI answers the business question (did
the mix change enough to matter?) rather than the statistical one. It is also easy to
explain, and the message names the categories that moved, which points straight at
the cause.

**The baseline is recent *accepted* months.** Each month is compared with the average
of up to three earlier months that passed. A month that fails is left out of later
baselines, so one bad month cannot quietly become the new normal. (April passes in
this run because March was excluded.)

**Label UNAVAILABLE instead of dropping.** The coverage check left-joins every claim to
the provider reference. Unmatched claims are kept, labeled `UNAVAILABLE`, counted, and
written to an exceptions file. Those claims were really paid; dropping them would make
the submission quietly wrong. As a first step of root cause analysis, the check looks
up where the missing providers lived in the previous snapshot. In July, all 51 come
from one county, which tells the on-call person exactly what broke.

**Duplicate key = (claim_id, claim_version).** Voids and replacements are separate
versions, so legitimate adjustments are never flagged. Only a second copy of the same
version counts.

**A general drift check, written without a target.** Checks 3-5 were designed knowing
the defects (see Limitations). Check 6 was not written for any of them: it scans every
low-cardinality text column, and flags a large PSI or a common category that vanished.
On this run it independently flagged March (eligibility category shift) and July
(county C017 vanished). It did not flag October, because a randomly chosen duplicated
batch does not change any mix. That is the reason for layers: no single check sees everything.

### Alerting: runway lights, not floodlights

Six checks across twelve months produce 72 results per run. Showing all of them as
alerts would be a floodlight; people would learn to ignore it. Instead:

- **Two severities with different jobs.** BLOCK means stop and fix; it changes the exit
  code and stops the submission. WARN means a named person reviews and signs off. The
  broad drift check is WARN by design, because broad checks are noisier.
- **One run, one alert.** The orchestration example (`orchestration/adf_pipeline.json`)
  sends a single message per blocked run that points to the report, not one per check.
- **Every message says what to do.** "202 claims in July 2025 have no matching provider
  ... last known county C017" is actionable; "check 4 failed" is not.
- **Zero false alarms on normal months** is a design goal, measured and reported every
  run (see results below), not assumed.

This is the same principle I have applied to production Airflow alerting: separating
retryable failures from persistent ones took a team from 10-15 noisy alerts a week to
3-5 actionable ones.

### Engineering choices

- **SQL in files, Python orchestrates.** The logic lives in `sql/` as reusable,
  stored-procedure-style queries in portable ANSI style (CTEs, window functions,
  `COALESCE`, `CASE`). It would port to Teradata, Snowflake, Oracle and SQL Server with
  minimal changes. Duplicates use `ROW_NUMBER()` in a CTE rather than `QUALIFY`, because
  open-source Spark 3.5 and Oracle/SQL Server do not support `QUALIFY`; the Teradata port
  uses `QUALIFY`.
- **Spark in local mode, Databricks-ready.** Plain Parquet, no Delta dependency, no
  cluster. On Databricks the same code picks up the existing session.
- **Config-driven.** Thresholds and severities live in YAML, validated at startup.
  The config's hash is written to every audit log.
- **Audit trail.** Every run writes a JSONL file: one context line (config hash, seed,
  input row counts) and one line per check per month, PASS included. "Why was March
  blocked on the 14th?" can be answered months later.
- **Exit codes.** `0` approved, `1` blocked, `2` pipeline error. A scheduler or CI job
  can gate on it, and an error is never mistaken for a pass.
- **Reproducible.** Fixed seed, pinned dependencies, one command (`make run`).

---

## 3. Deliver & Support

### Results of the default run (seed 42)

| Defect | Month | Caught by |
|---|---|---|
| Eligibility relabeling | March | eligibility mix (BLOCK), general drift (WARN) |
| Missing county in provider reference | July | row count, paid amount, join coverage (BLOCK), general drift (WARN) |
| Retried load appended twice | October | row count, paid amount, duplicates (BLOCK) |

**Row-count checks alone caught 2 of 3 planted defects. Layered guardrails caught 3 of
3, with 0 false alarms on the 9 normal months.**

On normal months the eligibility PSI stayed at or below 0.002, far under the 0.10 WARN
line. In March it was 0.37 (ADULT_EXPANSION 26% -> 7%, DISABLED 24% -> 43%).

**Robustness checks I ran:**
- Clean data (normal noise, no defects): every check passed, exit code 0. CI runs this on every push.
- Four other seeds (1, 7, 2024, 31337): same result every time, 2 of 3 vs 3 of 3, 0 false alarms.

### Scale run

`make scale` generates about 5M claim transactions (4,993,707 with the default seed)
and runs the same pipeline.

| Step | Time |
|---|---|
| Generate data (pandas/NumPy) | 37 s |
| Spark session start and input registration | ~8 s |
| Build submission extract (joins over 5M rows) | ~31 s |
| All six checks | ~32 s (duplicates slowest at 13 s) |
| **Pipeline total** | **72 s** |

Measured on a 2-core, 7 GB Linux machine with Spark in local mode and a 2 GB driver.
The result was identical to the default run: 2 of 3 vs 3 of 3, 0 false alarms.

### How the checks would distribute on Teradata or Snowflake

- **Partition by month.** Every check filters or groups by `report_month`. Monthly
  partitions (Teradata `RANGE_N` partitioning; Snowflake clustering on `report_month`)
  let a run read one month instead of the full history.
- **Co-locate claim versions.** On Teradata, a primary index on `claim_id` places every
  version of a claim on the same AMP, so the duplicate check runs without redistributing
  the large table. See `sql/teradata/README.md`.
- **Push aggregation down, bring back summaries.** Each check returns a few rows per
  month. PSI is computed in Python on those summary rows, as in `snowpark/`, so the
  large table never leaves the warehouse.
- **Keep loads visible.** Load into an empty staging table, run guardrails on staging,
  then promote. Use MULTISET tables on Teradata, because SET tables and FastLoad would
  silently discard exact duplicate rows instead of surfacing them.

### Production path

How I would take this from a demo to a monthly production process:

1. **Engine:** the same checks run on Teradata or Snowflake (or Databricks). Local Spark
   stays available for development and tests, as in this repo.
2. **Orchestration:** Azure Data Factory or Airflow: ingest -> run guardrails -> if any
   BLOCK, stop and alert; otherwise promote the extract (illustrative ADF pipeline in
   `orchestration/`).
3. **Alerts:** routed to the team's channel and on-call rotation, one message per run, with
   the report link. WARN sign-offs recorded with the run id.
4. **CI/CD:** GitHub Actions (in use here) or Azure DevOps (`azure-pipelines.yml`, same
   steps). Every change runs the tests plus two gates: clean data must pass, defect data
   must block.
5. **Thresholds:** tuned with the business on 12-24 months of accepted submissions,
   changed only through reviewed pull requests.

### AI readiness

Adding AI or advanced analytics on top of inconsistent data does not fix the data; it
scales the inconsistency. Guardrails like these are part of the foundation that has to
be trustworthy first: the same checks that protect a federal submission protect any
model or dashboard built on that data later.

### Handover

Built so the next person inherits something good:
- `docs/RUNBOOK.md`: what to do when each check fails, written for a client team.
- `docs/DATA_DICTIONARY.md`: every table and column.
- Tests that prove each check catches its defect and stays quiet on clean data.
- Plain-English messages in the report, so a non-engineer can read a run.

### Limitations, and what I would validate first with a client

- **I designed checks 1-5 knowing the planted defects.** The comparison is honest about
  what each check caught, but it is not a blind test. The general drift check is the
  closest thing to one. With a client, the real test is a back-test on past months where
  known incidents happened.
- **Synthetic noise is cleaner than reality.** Real PSI on normal months will be higher
  than 0.002. Thresholds here are starting values; I would tune them on the client's
  history before turning on any BLOCK.
- **Real eligibility changes happen.** Policy changes and redeterminations shift the
  mix legitimately. The runbook includes a sign-off path for that.
- **The ported folders are not run here.** `sql/teradata/`, `snowpark/`,
  `orchestration/` and `docs/INFORMATICA_MAPPING.md` are designed to port to those
  tools. I have not used Teradata, Informatica, Azure Data Factory or Snowpark in
  production.
- **Not a T-MSIS file.** The extract is a simplified claims table, not a T-MSIS or other
  federal file format. The approach (reconcile, check meaning, never drop silently,
  audit everything) is what carries over.
