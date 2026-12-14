# Orchestration: illustrative only

`adf_pipeline.json` sketches how the guardrails would sit in an Azure Data Factory pipeline:
ingest source claims, run the Spark guardrails on Databricks, then either alert the team and
stop (exit 1 = BLOCK, exit 2 = error) or approve the extract. It is designed to port to ADF
and has not been deployed. Linked services, datasets and paths are placeholders.
