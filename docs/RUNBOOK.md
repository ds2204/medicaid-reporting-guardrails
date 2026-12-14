# Runbook: when a guardrail fails

Written for whoever runs this pipeline next, including a client's own team after a
handover. You should not need the original author to use it.

> All data in this repo is synthetic. The steps below describe how I would run this
> process against a real monthly submission.

## First five minutes (any failure)

1. **Check the exit code.**
   - `0`: approved. If the report shows WARNs, get sign-off before sending (see "WARN sign-off").
   - `1`: at least one BLOCK. Do not submit the blocked months. Continue below.
   - `2`: the pipeline itself failed. The results are **not trustworthy**, even partial
     ones. Read the error in the log, fix it, rerun. Do not submit anything from that run.
2. **Open `reports/guardrail_report.html`.** The "What needs attention" list says which
   check failed, for which month, and why, in plain English.
3. **Open the audit log** `reports/audit/run_<run_id>.jsonl`. Line 1 records the config
   hash and input row counts for the run. Each other line has the measured `metric`,
   the `threshold` and a `details` object with the numbers behind the message.
4. **Fix the cause, not the symptom.** Never edit the extract by hand to make a check
   pass. Fix the input or the pipeline, then rerun the whole thing so the audit log
   shows a clean run.
5. **Write down what happened** (date, run id, check, cause, fix) in the incident log
   the team uses. Patterns across months are how recurring problems get found.

A month usually fails more than one check for the same cause. In this demo's data:
July fails row count, paid amount, join coverage and drift together; October fails
row count, paid amount and duplicates together. Start with the most specific check
(join coverage, duplicates, mix shift). It usually names the cause.

---

## 1. Row count reconciliation (BLOCK)

**What it means:** the submission has more or fewer claim transactions than the
source system for that adjudication month.

**More rows than source:** almost always duplicates. Go to check 5.
**Fewer rows than source:** rows were dropped. Go to check 4 (a join lost them), then
look for filters added to the extract recently.

**If neither check 4 nor 5 explains it:**
- Confirm both sides were cut at the same time. A source pulled after late claims
  arrived will not match an extract pulled before.
- Compare counts by `claim_type` and by `load_batch_id` to narrow down where the gap is.

**Done when:** counts match exactly and the cause is written down.

## 2. Paid amount reconciliation (BLOCK)

**What it means:** net paid or gross paid in the submission differs from the source.

- **Net and gross both off:** rows are missing or duplicated. Same path as check 1.
- **Only gross off, net matches:** offsetting errors. Something with a positive amount
  and something with a negative amount were both lost or added. Compare `VOID` and
  `REPLACEMENT` rows between source and extract for that month.
- **Small difference with matching row counts:** amounts changed in transit. Look for
  rounding, currency or type-casting changes (for example, a decimal column becoming a float).

**Done when:** both net and gross are within tolerance.

## 3. Eligibility mix shift, PSI (WARN at 0.10, BLOCK at 0.25)

**What it means:** the share of claims in each eligibility category moved much more
than normal compared with recent accepted months. Counts can match perfectly while
this fails. That is the point of the check.

**Investigate:**
1. The message names the categories that moved most, e.g. `DISABLED 24% -> 43%;
   ADULT_EXPANSION 26% -> 7%`. When one category drops and another rises by a similar
   amount, members are probably being **relabeled**, not gained or lost.
2. Compare that month's `aid_code_crosswalk` snapshot with the previous month's.
   A code that now maps to a different category is the most common cause.
3. Ask the eligibility or policy team whether a real change happened (new program,
   policy change, mass redetermination). A real change is a legitimate shift.

**Fix:** correct the mapping, rebuild the extract, rerun.

**If the shift is real:** the month can be approved, but only with written sign-off from
the program owner, recorded with the run id. After that, the next months will compare
against the new normal once it has passed the check.

## 4. Provider reference join coverage (BLOCK above 0.5% unmatched)

**What it means:** claims reference providers that are missing from that month's
provider reference. An inner join would have dropped them silently. Here they are kept,
labeled `UNAVAILABLE`, and written to `reports/exceptions/unmatched_providers/`.

**Investigate:**
1. The message gives the **last known county** of the missing providers (from the
   previous reference snapshot). If they all share one county, the reference refresh
   lost that county.
2. Open the exceptions file and check whether the missing providers have anything else
   in common (provider type, recent enrollment, a feed they arrive from).
3. Check the reference refresh job's own logs and row counts for that month.

**Fix:** reload or repair the provider reference snapshot, rebuild, rerun.
**Do not** fix this by dropping the unmatched claims. They are real claims that were paid.

## 5. Duplicate claims (BLOCK on any duplicate)

**What it means:** the same claim version (`claim_id` + `claim_version`) appears more
than once. Voids and replacements have their own versions, so they are never counted here.

**Investigate:**
1. The message names a batch, e.g. `2025-10-B07`. Check `load_events` for that batch.
   Two attempts means a retried load appended instead of replacing.
2. If duplicates are spread across many batches instead, check the extract's joins for
   a reference table with duplicate keys (a one-to-many join multiplies rows).

**Fix:** remove the duplicate load (or make the load idempotent: delete-then-insert by
batch, or MERGE on the business key), rebuild, rerun.

## 6. General drift across categories (WARN)

**What it means:** some low-cardinality column (county, provider type, claim type,
eligibility category, or any new one added later) changed much more than usual, or a
category that used to hold at least 0.5% of rows disappeared.

This check is deliberately broad. It is there to catch problems nobody wrote a specific
check for, so it is a WARN, not a BLOCK.

**Investigate:** look at the column named in the message. If another check failed for the
same month, it is probably the same cause. If not, treat it as a new question: what
changed upstream this month?

**Sign-off:** a reviewer either confirms the change is real (and notes why) or escalates it.

---

## WARN sign-off

A WARN does not stop the pipeline, but the month must not be submitted until a named
person has reviewed it. Record: run id, month, check, reviewer, decision, reason. If the
same WARN is signed off as "expected" three months in a row, the threshold is probably
wrong. Raise it for tuning (below) instead of signing off forever.

## Changing a threshold

Thresholds live in `config/guardrails.yaml`, never in code.

1. Open a pull request with the change and the reason (with numbers: "PSI on accepted
   months ranged 0.01-0.06 over the last 12 months; raising WARN from 0.10 to 0.12
   removes the recurring false alarm on X").
2. Get review from someone on the business side, not only engineering.
3. Every run records the config hash in the audit log, so you can always see which
   thresholds produced which result.

## Rerunning

```bash
./run.sh                 # regenerate the demo data and rerun everything
make test                # run the tests
```

Reruns are safe: inputs are read-only, outputs are overwritten, and every run gets its
own audit log file.

## Escalation

- Pipeline error (exit 2) that you cannot fix within the submission window: escalate to
  the data engineering lead with the run id and the error.
- A BLOCK whose cause is upstream (source system, reference data owner): notify the data
  owner with the run id and the exceptions file, and tell the reporting lead the
  submission date is at risk.
