/* 05_duplicate_claims.sql  (Teradata, designed to port to, not run in this repo)
   Teradata supports QUALIFY, so the duplicate rows can be listed directly.
   Partitioning by claim_id matches the primary index, so the window runs AMP-local. */

/* 1) Every extra copy of a claim version (the rows to investigate or remove). */
SELECT
    report_month,
    claim_id,
    claim_version,
    load_batch_id,
    paid_amount
FROM reporting_stg.submission_extract
QUALIFY ROW_NUMBER() OVER (PARTITION BY claim_id, claim_version ORDER BY load_batch_id) > 1;

/* 2) Monthly summary used by the guardrail. */
SELECT
    report_month,
    COUNT(*)         AS duplicate_rows,
    SUM(paid_amount) AS duplicate_paid
FROM (
    SELECT report_month, paid_amount
    FROM reporting_stg.submission_extract
    QUALIFY ROW_NUMBER() OVER (PARTITION BY claim_id, claim_version ORDER BY load_batch_id) > 1
) d
GROUP BY report_month
ORDER BY report_month;
