-- 04b_reference_join_coverage.sql
-- ---------------------------------------------------------------------------
-- Coverage of the provider reference join, per month: how many claims (and
-- dollars) would an inner join have silently dropped?
-- Input view: labeled_claims (from 04a).
-- ---------------------------------------------------------------------------
SELECT
    report_month,
    COUNT(*)                                                 AS total_rows,
    SUM(is_unmatched)                                        AS unmatched_rows,
    100.0 * SUM(is_unmatched) / COUNT(*)                     AS unmatched_pct,
    SUM(CASE WHEN is_unmatched = 1 THEN paid_amount ELSE 0 END) AS unmatched_paid,
    COUNT(DISTINCT CASE WHEN is_unmatched = 1 THEN provider_id END) AS unmatched_providers
FROM labeled_claims
GROUP BY report_month
ORDER BY report_month
