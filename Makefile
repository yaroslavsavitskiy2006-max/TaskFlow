.PHONY: run test lint migrate test-local lint-local acceptance format

PYTHON ?= python
COMPOSE ?= docker compose

run:
	$(COMPOSE) up --build

ifneq ($(strip $(DATABASE_URL)),)
test: test-local
lint: lint-local
migrate:
	$(PYTHON) -m src.migrate
else
test:
	$(COMPOSE) run --rm --build checks
lint:
	$(COMPOSE) run --no-deps --rm --build --entrypoint sh checks -c "ruff check src tests && ruff format --check src tests"
migrate:
	$(COMPOSE) run --rm --build api python -m src.migrate
endif

test-local:
	TASKFLOW_TEST_LOCAL=1 $(PYTHON) -m pytest -q --cov=src --cov-report=term-missing --cov-fail-under=80 $(PYTEST_ARGS)

lint-local:
	$(PYTHON) -m ruff check src tests
	$(PYTHON) -m ruff format --check src tests

acceptance:
	TASKFLOW_TEST_LOCAL=0 $(PYTHON) -m pytest -q tests/acceptance

format:
	$(PYTHON) -m ruff format src tests
