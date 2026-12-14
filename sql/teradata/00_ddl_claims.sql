/* 00_ddl_claims.sql  (Teradata, designed to port to, not run in this repo)
   Claims transaction table for the monthly submission.
   - MULTISET so a retried load produces visible duplicates the guardrail can catch,
     instead of a SET table silently discarding them.
   - NUPI on claim_id: even distribution; all versions of a claim on one AMP.
   - Monthly partitions so each run reads only the months it needs. */

CREATE MULTISET TABLE reporting_stg.source_claims
(
    transaction_id  VARCHAR(24)   NOT NULL,
    claim_id        VARCHAR(16)   NOT NULL,
    claim_version   SMALLINT      NOT NULL,
    claim_type      VARCHAR(12)   NOT NULL,
    member_id       VARCHAR(12)   NOT NULL,
    provider_id     VARCHAR(10)   NOT NULL,
    report_month    DATE FORMAT 'YYYY-MM-DD' NOT NULL,   -- first day of the adjudication month
    service_month   DATE FORMAT 'YYYY-MM-DD' NOT NULL,
    paid_amount     DECIMAL(14,2) NOT NULL,
    load_batch_id   VARCHAR(16)   NOT NULL
)
PRIMARY INDEX (claim_id)
PARTITION BY RANGE_N (report_month BETWEEN DATE '2024-01-01' AND DATE '2027-12-01' EACH INTERVAL '1' MONTH);

CREATE MULTISET TABLE reporting_stg.provider_reference
(
    snapshot_month  DATE FORMAT 'YYYY-MM-DD' NOT NULL,
    provider_id     VARCHAR(10)  NOT NULL,
    county_code     VARCHAR(8)   NOT NULL,
    provider_type   VARCHAR(16)  NOT NULL
)
PRIMARY INDEX (provider_id);

COLLECT STATISTICS
    COLUMN (report_month),
    COLUMN (provider_id),
    COLUMN (claim_id, claim_version)
ON reporting_stg.source_claims;
