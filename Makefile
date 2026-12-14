.PHONY: run run-clean test scale clean help

PY := .venv/bin/python
export PYTHONPATH := src

help:  ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

run:  ## Generate data with 3 planted defects, run guardrails, write the report (expected: BLOCKED)
	./run.sh

run-clean:  ## Same on clean data with normal noise only (expected: APPROVED, no false alarms)
	./run.sh --clean

test: run-clean  ## Run the test suite (sets up the environment first)
	$(PY) -m pytest

scale:  ## ~5M claim transactions, to measure run time (takes a few minutes)
	$(PY) -m guardrails.generate --out data/large --scale large
	-$(PY) -m guardrails.pipeline --data data/large --output reports/scale_run

clean:  ## Remove generated data and the virtual environment
	rm -rf data .venv reports/clean_run reports/scale_run
