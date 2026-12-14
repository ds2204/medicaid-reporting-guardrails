/* 04_reference_join_coverage.sql  (Teradata, designed to port to, not run in this repo)
   Same logic as sql/04a + sql/04b. Unmatched claims are KEPT and labeled
   'UNAVAILABLE' in a volatile table the team can investigate, never dropped. */

CREATE VOLATILE TABLE labeled_claims AS (
    SELECT
        c.transaction_id,
        c.claim_id,
        c.claim_version,
        c.report_month,
        c.provider_id,
        c.paid_amount,
        COALESCE(p.county_code, 'UNAVAILABLE')            AS county_code,
        CASE WHEN p.provider_id IS NULL THEN 1 ELSE 0 END AS is_unmatched
    FROM reporting_stg.source_claims c
    LEFT JOIN reporting_stg.provider_reference p
        ON p.provider_id = c.provider_id
       AND p.snapshot_month = c.report_month
) WITH DATA
PRIMARY INDEX (claim_id)
ON COMMIT PRESERVE ROWS;

SELECT
    report_month,
    COUNT(*)                                                        AS total_rows,
    SUM(is_unmatched)                                               AS unmatched_rows,
    CAST(100.0 * SUM(is_unmatched) / COUNT(*) AS DECIMAL(9,4))      AS unmatched_pct,
    SUM(CASE WHEN is_unmatched = 1 THEN paid_amount ELSE 0 END)     AS unmatched_paid,
    COUNT(DISTINCT CASE WHEN is_unmatched = 1 THEN provider_id END) AS unmatched_providers
FROM labeled_claims
GROUP BY report_month
ORDER BY report_month;
