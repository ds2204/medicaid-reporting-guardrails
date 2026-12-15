# Medicaid Reporting Guardrails

[![CI](https://github.com/ds2204/medicaid-reporting-guardrails/actions/workflows/ci.yml/badge.svg)](https://github.com/ds2204/medicaid-reporting-guardrails/actions/workflows/ci.yml)

**Catching the data errors that pass every row count.**

What I love doing is finding data that *looks* right but isn't. In my research work, a
consistency check I wrote caught a tagging error that had mislabeled 182 of 186 phrases,
in a dataset that looked perfectly fine on the surface.

In Medicaid reporting that kind of error matters, because every number stands for real
people: who is covered, what care was paid for, how programs are funded. A number that is
silently wrong still reaches those people, and when reports disagree, leaders start
questioning the numbers instead of acting on them.

This project simulates a year of a state Medicaid agency's monthly claims reporting,
hides three realistic mistakes, and checks whether the usual safety check catches them.
**All data is synthetic** (fabricated, no real people, providers or agencies).

![Guardrail summary: row-count checks caught 2 of 3 defects, layered guardrails caught 3 of 3, 0 false alarms](reports/guardrail_summary.png)

**Result:** row-count checks alone caught **2 of 3** planted defects. Layered guardrails
caught **3 of 3**, with **0 false alarms** on the 9 normal months. The one row counts
missed is the most dangerous kind: in March every row and every dollar matched, but the
expansion group's share dropped from 26% to 7% because members were relabeled as disabled.
The same checks ran on about 5M claims in 72 seconds on a 2-core machine.

**[Open the full report in your browser →](https://ds2204.github.io/medicaid-reporting-guardrails/)** (source: [`reports/guardrail_report.html`](reports/guardrail_report.html))

---

## How to run

Requirements: **Python 3.11** and **Java 11+** (Spark runs on the JVM). No accounts, no Docker.

```bash
make run          # set up, generate data with 3 planted defects, run guardrails, write the report
```

That one command creates a virtual environment on first run, generates the data, runs all
checks and writes `reports/`. It finishes in about 30 seconds after setup.
The result is **BLOCKED** (pipeline exit code 1), which is the expected outcome here.

| Command | What it does |
|---|---|
| `make run-clean` | Same pipeline on clean data with normal noise only. Expected: approved, exit 0, no alarms. |
| `make test` | Runs the test suite (27 tests). |
| `make scale` | About 5M claim transactions, to measure run time (72 s on a 2-core machine). |

Without `make`: `./run.sh` (or `./run.sh --clean`).

## How it works

```
 synthetic source system            naive monthly extract                 guardrails (Spark SQL + Python)
 ─────────────────────────          ─────────────────────────            ───────────────────────────────────
 members, aid-code crosswalk ─┐                                      ┌─► 1 row count vs source       BLOCK
 provider reference          ─┼─► sql/00_build_submission_extract ───┼─► 2 paid amount (net + gross) BLOCK
 claims (+ voids, late claims)┘    (inner joins, trusts load log)    ├─► 3 eligibility mix (PSI)     WARN/BLOCK
 load log                                                            ├─► 4 provider join coverage    BLOCK
                                                                     ├─► 5 duplicate claim versions  BLOCK
                                                                     └─► 6 drift, every category     WARN
                                                                                    │
                          HTML report + PNG  ◄── audit log (JSONL) ◄── exit code 0 / 1 / 2
```

The three planted defects, and the normal noise every check must ignore:

| Month | Defect | What a row count sees |
|---|---|---|
| March | A code-mapping change relabels most expansion members as disabled | Nothing. Counts and dollars match. |
| July | Provider reference refresh misses one county; an inner join drops its claims | 202 fewer rows ($43,286 missing) |
| October | A retried load appends one batch twice | 1,000 extra rows ($297,014 double-counted) |

Normal noise in every month: seasonal volume, late-arriving claims, voids and replacements,
and a slowly growing expansion population.

What each run writes to `reports/`:
- `guardrail_report.html`: one-page report with plain-English findings
- `guardrail_summary.png`: summary image for email
- `audit/run_<id>.jsonl`: every check, every month, with metric, threshold, message and the config hash
- `exceptions/unmatched_providers/`: claims with no matching provider, kept and labeled `UNAVAILABLE`
- `run_summary.json`: status, exit code, score, run time

## Design decisions (short version)

- **Layers, not one check.** Counts catch lost or extra rows. Only distribution checks catch a change in *meaning*.
- **PSI for the eligibility mix:** measures how much the mix moved, not just whether it moved, so it stays quiet on large normal datasets.
- **Never drop silently.** Unmatched claims are kept, labeled `UNAVAILABLE`, and traced to their last known county.
- **BLOCK vs WARN:** BLOCK stops the submission; WARN needs a named reviewer's sign-off. Few alerts, each one actionable.
- **Audit everything:** every result is logged with the config hash, so any decision can be traced later.
- **Config, not code:** every threshold and severity is in [`config/guardrails.yaml`](config/guardrails.yaml).

Full reasoning, results and scale run: [`docs/DESIGN.md`](docs/DESIGN.md).

## Toolstack

**Built and run in this repo**
- Python 3.11 + **PySpark 3.5** in local mode (Databricks-ready: plain Parquet, no Delta needed)
- Reusable, stored-procedure-style **Spark SQL** in [`sql/`](sql/), in portable ANSI style
- YAML config, `pytest`, **GitHub Actions** CI with Java setup, `Makefile` / `run.sh`

**Designed to port to, not run in this repo**
- [`sql/teradata/`](sql/teradata/): Teradata versions of key checks, with notes on TPT/FastLoad and primary index distribution
- [`snowpark/`](snowpark/): the eligibility mix check as a Snowflake Snowpark Python function
- [`orchestration/adf_pipeline.json`](orchestration/adf_pipeline.json): illustrative Azure Data Factory pipeline (ingest → guardrails → block and alert, or approve)
- [`docs/INFORMATICA_MAPPING.md`](docs/INFORMATICA_MAPPING.md): transformation-level Informatica design
- [`azure-pipelines.yml`](azure-pipelines.yml): Azure DevOps equivalent of the GitHub Actions workflow

## Production path

The same checks would run on Teradata or Snowflake, orchestrated by Azure Data Factory or
Airflow: ingest, run guardrails, and either stop and alert the team (any BLOCK) or approve
the extract. CI/CD through GitHub Actions or Azure DevOps, with thresholds tuned with the
business on real history. Trusted data comes first; any analytics or AI built later sits on top of it.

## Limitations, and what I'd validate first with a client

- I designed checks 1-5 knowing the planted defects, so this is not a blind test. Check 6
  (general drift) was written without a target and still flagged March and July. With a
  client, I would back-test on past months with known incidents.
- Synthetic noise is cleaner than real data. Thresholds here are starting values; I would
  tune them with the client on 12-24 months of accepted submissions before enabling any BLOCK.
- The ported folders (Teradata, Snowpark, ADF, Informatica) are not run here. I have not
  used those tools in production; they show how I would carry the same logic over.
- The extract is a simplified claims table, not a T-MSIS file. It was inspired by how state
  Medicaid reporting works, and all data is synthetic.

## Repo layout

```
config/guardrails.yaml      thresholds and severities
src/guardrails/             generator, Spark session, checks, scoring, audit, report, pipeline
sql/                        Spark SQL run by the pipeline (00 = naive extract, 01-06 = guardrails)
sql/teradata/               Teradata port (not run here)
snowpark/                   Snowpark port (not run here)
orchestration/              ADF pipeline (illustrative)
tests/                      pytest: each check catches its defect and passes on clean data
reports/                    output of the default run
docs/                       DESIGN, RUNBOOK, DATA_DICTIONARY, INFORMATICA_MAPPING
```

If a check fails, start with [`docs/RUNBOOK.md`](docs/RUNBOOK.md). Column definitions
are in [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md).
