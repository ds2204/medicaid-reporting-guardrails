# Interview walkthrough (personal prep notes)

Notes for talking through this project out loud. Not linked from the README.

---

## The 2-minute version

> "Most reporting pipelines check one thing before a submission goes out: do the row
> counts match the source? That's a good check, but the errors that worry me most pass it.
>
> I learned that in my research work. I was reproducing a dataset, and my automated
> consistency checks caught a tagging error that mislabeled 182 of 186 phrases. Nothing
> looked wrong. Every count was fine. I also traced 157 records that were silently failing
> to join.
>
> So I built a small version of a state Medicaid monthly reporting pipeline, all synthetic
> data, and planted three realistic mistakes. In March, a code-mapping change relabels most
> expansion members as disabled. Same rows, same dollars, different meaning. In July, the
> provider reference is missing one county, and an inner join quietly drops those claims.
> In October, a retried load appends a batch twice.
>
> Then I added six guardrails on top of the extract. Row counts, paid amounts net and gross,
> an eligibility mix check using PSI, a join-coverage check that labels unmatched claims
> UNAVAILABLE instead of dropping them, a duplicate check, and a general drift check that
> wasn't written for any specific defect.
>
> The result: row counts alone caught 2 of 3. The guardrails caught 3 of 3, with zero false
> alarms on the nine normal months, even with seasonality, late claims and voids in the
> data. And the one row counts missed, March, is the one that would have reached a federal
> report looking completely fine.
>
> Everything is config-driven, every run writes an audit log, the pipeline exits non-zero
> on a BLOCK so it can gate a submission, and there's a runbook so the next person can take
> it over without me."

---

## Key decisions in plain words

- **Why layers?** Counts catch missing or extra rows. They can't see a change in meaning.
- **Why PSI?** One number per month for how much the mix moved. It has common thresholds
  (0.1 look, 0.25 act). A chi-square test would call tiny shifts "significant" with
  millions of rows. PSI answers "did it change enough to matter?"
- **Why compare with accepted months only?** So a bad month never becomes the new normal.
  April passes because March was left out of its baseline.
- **Why UNAVAILABLE instead of dropping?** Those claims were really paid. Dropping them
  makes the report quietly wrong. Keeping them makes the problem visible and countable.
  The check even says where the missing providers lived last month (all 51 in one county).
- **Why net and gross paid?** A dropped $100 claim and a dropped -$100 void cancel out in
  net. Gross catches it. There's a test for that.
- **Why BLOCK vs WARN?** BLOCK stops the submission. WARN needs a person to sign off.
  The broad drift check is WARN because broad checks are noisier. Few alerts, each one
  actionable, the same idea as when I cut Airflow alerts from 10-15 noisy a week to 3-5
  actionable by separating retryable from persistent failures.
- **Why exit codes 0/1/2?** So a scheduler can tell "blocked by a check" apart from "the
  pipeline crashed". A crash must never look like a pass.
- **Why Spark locally?** Runs anywhere in one command, and the same code runs on Databricks.
- **Why SQL files?** The logic is reusable and portable. The same queries would move to
  Teradata or Snowflake with small changes. Python just applies thresholds and writes messages.

---

## Numbers to remember (seed 42)

- ~10-12K claim transactions per month, 12 months, 129,583 total in the source.
- March: PSI 0.37. ADULT_EXPANSION 26% -> 7%, DISABLED 24% -> 43%. Normal months: PSI at most 0.002.
- July: 202 claims dropped (2.0%), $43,286 paid, 51 providers, all from county C017.
- October: 1,000 duplicate rows, $297,014, batch 2025-10-B07.
- Tests: 27 passing. Default run: ~30 s. Scale run: ~5M transactions, 72 s end to end on 2 cores.
- Four other seeds and a clean run: same result, zero false alarms.

---

## Likely questions, honest answers

**"Have you worked with Medicaid data?"**
"Not real Medicaid data, no. Everything here is synthetic and I say so throughout. What I
have done is very similar work on insurance claims: loading 100K+ claims records a day
into Snowflake, with schema validation and data quality tests that cut reporting errors by
about 20%. The data domain is new to me; the discipline isn't."

**"Have you used Teradata / Informatica / Azure Data Factory?"**
"Not in production. I want to be straightforward about that. I've used Snowflake, dbt,
Airflow, Kafka and Spark. For this project I wrote the key checks in Teradata syntax, sketched the
ADF pipeline and the Informatica mapping, and kept the SQL portable, so you can see how I'd
carry the logic over. The concepts map closely: an Informatica Lookup with a default value
is the same idea as my LEFT JOIN with UNAVAILABLE; ADF failing on a non-zero exit is the
same gate as Airflow. I'd expect to be productive quickly, and I'd lean on the team's
conventions first."

**"Isn't it convenient that your checks catch exactly the defects you planted?"**
"Yes, and I call that out in the README. Checks 3 to 5 were designed knowing the defects.
That's why I added the general drift check, which wasn't written for any of them, and it
still flagged March and July. With a real client, the honest test is a back-test on past
months where you know incidents happened."

**"How would you set thresholds for real?"**
"With the business, on 12 to 24 months of accepted submissions. Look at the normal range,
set WARN just outside it, start everything as WARN, and only promote to BLOCK once the
false alarm rate is close to zero. Threshold changes go through a pull request with the
reason and the numbers."

**"What happens when a real policy change shifts the eligibility mix?"**
"The check will flag it, and that's correct: someone should confirm it. The runbook has a
sign-off path. Once that month is approved, later months compare against the new normal."

**"How would this scale to the full state volume?"**
"The scale run does about 5 million transactions in 72 seconds on two cores. In production
the checks run in the warehouse, partitioned by month. On Teradata I'd put the primary
index on claim_id so all versions of a claim sit on the same AMP and the duplicate check
doesn't redistribute. Only small summaries come back to Python."

**"What would you do differently in production?"**
"Run the checks on staging before promotion, route one alert per run to the team channel,
record WARN sign-offs with the run id, and add checks for things a simulation can't show,
like reconciling load-utility error tables, since a rejected row is a dropped row."

**"Walk me through a failure."** (Use July)
"The report says July is blocked. The join coverage message says 202 claims have no
matching provider, and all 51 missing providers were in county C017 last month. That points
at the provider reference refresh. I'd check that job's logs, reload the snapshot, rerun,
and confirm row count, paid amount, coverage and drift all go green. The runbook has
exactly that path."

**"Why did you build this?"**
"Because it's the part of the work I enjoy most: finding the thing that looks right but
isn't, and building it into the pipeline so nobody has to find it by luck. And I wanted to
show how I'd document it so the next person inherits something they can actually run."
