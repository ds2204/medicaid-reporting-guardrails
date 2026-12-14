-- 04c_unmatched_root_cause.sql
-- ---------------------------------------------------------------------------
-- First step of root cause analysis for unmatched providers: where did these
-- providers live in the most recent EARLIER reference snapshot?
-- If they all come from one county, the reference refresh probably lost it.
-- Input views: labeled_claims (from 04a), provider_reference.
-- ---------------------------------------------------------------------------
WITH unmatched AS (
    SELECT DISTINCT report_month, provider_id
    FROM labeled_claims
    WHERE is_unmatched = 1
),
prior_snapshot AS (
    SELECT u.report_month,
           u.provider_id,
           p.county_code,
           ROW_NUMBER() OVER (PARTITION BY u.report_month, u.provider_id
                              ORDER BY p.snapshot_month DESC) AS rn
    FROM unmatched u
    JOIN provider_reference p
        ON p.provider_id = u.provider_id
       AND p.snapshot_month < u.report_month
)
SELECT report_month,
       county_code AS prior_county_code,
       COUNT(*)    AS providers
FROM prior_snapshot
WHERE rn = 1
GROUP BY report_month, county_code
ORDER BY report_month, providers DESC
