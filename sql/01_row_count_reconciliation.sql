-- 01_row_count_reconciliation.sql
-- ---------------------------------------------------------------------------
-- The standard check: does the submission carry the same number of claim
-- transactions as the source system, per reporting month?
--
-- Reconciles on report_month (adjudication month), not service_month, so
-- late-arriving claims land in the same month on both sides.
-- Returns metrics only. Thresholds and severity are applied in Python from YAML.
-- Portable ANSI SQL: CTEs, LEFT JOIN, COALESCE, CASE.
-- ---------------------------------------------------------------------------
WITH source_counts AS (
    SELECT report_month, COUNT(*) AS source_rows
    FROM source_claims
    GROUP BY report_month
),
submitted_counts AS (
    SELECT report_month, COUNT(*) AS submitted_rows
    FROM submission_extract
    GROUP BY report_month
)
SELECT
    s.report_month,
    s.source_rows,
    COALESCE(x.submitted_rows, 0)                 AS submitted_rows,
    COALESCE(x.submitted_rows, 0) - s.source_rows AS row_diff,
    CASE WHEN s.source_rows = 0 THEN 0
         ELSE 100.0 * ABS(COALESCE(x.submitted_rows, 0) - s.source_rows) / s.source_rows
    END                                           AS diff_pct
FROM source_counts s
LEFT JOIN submitted_counts x
    ON x.report_month = s.report_month
ORDER BY s.report_month
