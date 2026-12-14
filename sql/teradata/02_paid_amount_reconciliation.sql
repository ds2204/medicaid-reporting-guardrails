/* 02_paid_amount_reconciliation.sql  (Teradata, designed to port to, not run in this repo)
   Same logic as sql/02_paid_amount_reconciliation.sql: net AND gross paid,
   so offsetting errors cannot cancel out. NULLIFZERO avoids divide-by-zero. */

WITH source_totals (report_month, source_net_paid, source_gross_paid) AS (
    SELECT report_month, SUM(paid_amount), SUM(ABS(paid_amount))
    FROM reporting_stg.source_claims
    GROUP BY report_month
),
submitted_totals (report_month, submitted_net_paid, submitted_gross_paid) AS (
    SELECT report_month, SUM(paid_amount), SUM(ABS(paid_amount))
    FROM reporting_stg.submission_extract
    GROUP BY report_month
)
SELECT
    s.report_month,
    s.source_net_paid,
    COALESCE(x.submitted_net_paid, 0)   AS submitted_net_paid,
    s.source_gross_paid,
    COALESCE(x.submitted_gross_paid, 0) AS submitted_gross_paid,
    COALESCE(CAST(100.0 * ABS(COALESCE(x.submitted_net_paid, 0) - s.source_net_paid)
                  / NULLIFZERO(ABS(s.source_net_paid)) AS DECIMAL(9,4)), 0)   AS net_diff_pct,
    COALESCE(CAST(100.0 * ABS(COALESCE(x.submitted_gross_paid, 0) - s.source_gross_paid)
                  / NULLIFZERO(s.source_gross_paid) AS DECIMAL(9,4)), 0)      AS gross_diff_pct
FROM source_totals s
LEFT JOIN submitted_totals x
    ON x.report_month = s.report_month
ORDER BY s.report_month;
