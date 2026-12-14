/* 01_row_count_reconciliation.sql  (Teradata, designed to port to, not run in this repo)
   Same logic as sql/01_row_count_reconciliation.sql. */

WITH source_counts (report_month, source_rows) AS (
    SELECT report_month, COUNT(*)
    FROM reporting_stg.source_claims
    GROUP BY report_month
),
submitted_counts (report_month, submitted_rows) AS (
    SELECT report_month, COUNT(*)
    FROM reporting_stg.submission_extract
    GROUP BY report_month
)
SELECT
    s.report_month,
    s.source_rows,
    COALESCE(x.submitted_rows, 0)                 AS submitted_rows,
    COALESCE(x.submitted_rows, 0) - s.source_rows AS row_diff,
    CASE WHEN s.source_rows = 0 THEN 0
         ELSE CAST(100.0 * ABS(COALESCE(x.submitted_rows, 0) - s.source_rows) / s.source_rows AS DECIMAL(9,4))
    END                                           AS diff_pct
FROM source_counts s
LEFT JOIN submitted_counts x
    ON x.report_month = s.report_month
ORDER BY s.report_month;
