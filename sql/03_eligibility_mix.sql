-- 03_eligibility_mix.sql
-- ---------------------------------------------------------------------------
-- Share of submitted claim transactions by eligibility category, per month.
-- Python compares each month's mix with a baseline of recent accepted months
-- using the Population Stability Index (PSI).
-- ---------------------------------------------------------------------------
SELECT
    report_month,
    eligibility_category,
    COUNT(*) AS claim_rows,
    1.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY report_month) AS share
FROM submission_extract
GROUP BY report_month, eligibility_category
ORDER BY report_month, eligibility_category
