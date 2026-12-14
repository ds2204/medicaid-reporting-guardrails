-- 06_category_distribution.sql
-- ---------------------------------------------------------------------------
-- Generic distribution of ONE categorical column, per month.
-- {column} is an identifier, not a value, so it cannot be a bind parameter.
-- Python substitutes it only after checking it is a real column of the
-- submission_extract table (never from free text).
-- ---------------------------------------------------------------------------
SELECT
    report_month,
    CAST({column} AS STRING) AS category_value,
    COUNT(*) AS row_count,
    1.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY report_month) AS share
FROM submission_extract
GROUP BY report_month, CAST({column} AS STRING)
ORDER BY report_month, category_value
