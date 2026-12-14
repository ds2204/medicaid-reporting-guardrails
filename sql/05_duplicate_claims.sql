-- 05_duplicate_claims.sql
-- ---------------------------------------------------------------------------
-- Duplicate claim transactions in the submission, per month.
--
-- Business key: (claim_id, claim_version). A void (version 2) or replacement
-- (version 3) of a claim is a different transaction, so legitimate adjustments
-- are never flagged. Only a second copy of the SAME version counts.
--
-- Written as a CTE + ROW_NUMBER filter, which runs unchanged on Spark SQL,
-- Snowflake, Teradata, Oracle and SQL Server. On Teradata, Snowflake and
-- Databricks the same logic can be shortened with QUALIFY (see sql/teradata/).
-- ---------------------------------------------------------------------------
WITH ranked AS (
    SELECT
        report_month,
        claim_id,
        claim_version,
        load_batch_id,
        paid_amount,
        ROW_NUMBER() OVER (PARTITION BY claim_id, claim_version
                           ORDER BY load_batch_id) AS copy_number
    FROM submission_extract
)
SELECT
    report_month,
    COUNT(*)                                                    AS total_rows,
    SUM(CASE WHEN copy_number > 1 THEN 1 ELSE 0 END)            AS duplicate_rows,
    SUM(CASE WHEN copy_number > 1 THEN paid_amount ELSE 0 END)  AS duplicate_paid,
    COUNT(DISTINCT CASE WHEN copy_number > 1 THEN load_batch_id END) AS batches_with_duplicates,
    MIN(CASE WHEN copy_number > 1 THEN load_batch_id END)       AS example_batch
FROM ranked
GROUP BY report_month
ORDER BY report_month
