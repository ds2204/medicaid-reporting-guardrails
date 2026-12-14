-- 02_paid_amount_reconciliation.sql
-- ---------------------------------------------------------------------------
-- Adjustment-aware paid amount reconciliation, per reporting month.
--
-- Voids carry negative amounts, replacements carry the new amount. Two totals:
--   net_paid   = SUM(paid_amount)        -> what the state actually paid
--   gross_paid = SUM(ABS(paid_amount))   -> total dollar activity
-- Net alone can hide offsetting errors (drop a $100 claim AND its -$100 void and
-- net still matches). Gross catches that. A month fails if either total is off.
-- ---------------------------------------------------------------------------
WITH source_totals AS (
    SELECT report_month,
           SUM(paid_amount)      AS source_net_paid,
           SUM(ABS(paid_amount)) AS source_gross_paid
    FROM source_claims
    GROUP BY report_month
),
submitted_totals AS (
    SELECT report_month,
           SUM(paid_amount)      AS submitted_net_paid,
           SUM(ABS(paid_amount)) AS submitted_gross_paid
    FROM submission_extract
    GROUP BY report_month
)
SELECT
    s.report_month,
    s.source_net_paid,
    COALESCE(x.submitted_net_paid, 0)   AS submitted_net_paid,
    s.source_gross_paid,
    COALESCE(x.submitted_gross_paid, 0) AS submitted_gross_paid,
    CASE WHEN s.source_net_paid = 0 THEN 0
         ELSE 100.0 * ABS(COALESCE(x.submitted_net_paid, 0) - s.source_net_paid) / ABS(s.source_net_paid)
    END AS net_diff_pct,
    CASE WHEN s.source_gross_paid = 0 THEN 0
         ELSE 100.0 * ABS(COALESCE(x.submitted_gross_paid, 0) - s.source_gross_paid) / s.source_gross_paid
    END AS gross_diff_pct
FROM source_totals s
LEFT JOIN submitted_totals x
    ON x.report_month = s.report_month
ORDER BY s.report_month
