-- 00_build_submission_extract.sql
-- ---------------------------------------------------------------------------
-- The NAIVE monthly submission extract (the "legacy" pipeline being protected).
--
-- It is intentionally simple and typical. Three things make it fragile:
--   1. It trusts the crosswalk snapshot for the month (a bad mapping flows through).
--   2. It INNER JOINs the provider reference (a missing provider = a missing claim).
--   3. It reads every row in the load log (a batch loaded twice = claims counted twice).
--
-- The guardrails in 01-06 exist to catch what this query lets through.
-- Inputs (views): source_claims, members, aid_code_crosswalk, provider_reference, load_events
-- ---------------------------------------------------------------------------
SELECT
    c.transaction_id,
    c.claim_id,
    c.claim_version,
    c.claim_type,
    c.member_id,
    c.provider_id,
    c.report_month,
    c.service_month,
    x.eligibility_category,
    p.county_code,
    p.provider_type,
    c.paid_amount,
    c.load_batch_id
FROM source_claims c
JOIN load_events l
    ON l.load_batch_id = c.load_batch_id
JOIN members m
    ON m.member_id = c.member_id
JOIN aid_code_crosswalk x
    ON x.aid_code = m.aid_code
   AND x.snapshot_month = c.report_month
JOIN provider_reference p
    ON p.provider_id = c.provider_id
   AND p.snapshot_month = c.report_month
