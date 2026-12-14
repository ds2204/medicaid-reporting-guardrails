# Snowpark port: designed to port to, not run in this repo

`eligibility_mix_shift.py` is the eligibility mix (PSI) guardrail written as a Snowflake
Snowpark Python function. The aggregation runs inside Snowflake and only summary rows come
back. It is not executed here (no Snowflake account is used, and `snowflake-snowpark-python`
is not in `requirements.txt`). The Spark version that does run is
`src/guardrails/checks/mix_shift.py`.
