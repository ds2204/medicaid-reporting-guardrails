-- 04a_label_unmatched_providers.sql
-- ---------------------------------------------------------------------------
-- Join every source claim to that month's provider reference with a LEFT JOIN.
-- A claim whose provider is missing is KEPT and labeled 'UNAVAILABLE'
-- instead of disappearing the way it would in an inner join.
-- The result is registered as the view labeled_claims.
-- ---------------------------------------------------------------------------
SELECT
    c.transaction_id,
    c.claim_id,
    c.claim_version,
    c.report_month,
    c.provider_id,
    c.paid_amount,
    COALESCE(p.county_code, 'UNAVAILABLE')   AS county_code,
    COALESCE(p.provider_type, 'UNAVAILABLE') AS provider_type,
    CASE WHEN p.provider_id IS NULL THEN 1 ELSE 0 END AS is_unmatched
FROM source_claims c
LEFT JOIN provider_reference p
    ON p.provider_id = c.provider_id
   AND p.snapshot_month = c.report_month
