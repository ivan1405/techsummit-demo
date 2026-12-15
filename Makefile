COMPOSE := docker compose -p techsummit-expense
UI_URL ?= http://localhost:3100
PYTEST ?= pytest

.PHONY: demo up down reset expense-demo-reset check test

## Reset the expense lake, start the stack, run checks, and open the guided tour
demo: reset up check
	@python3 scripts/demo.py --tour --url $(UI_URL)

## Start (or rebuild) the stack and wait until every service is healthy
up:
	$(COMPOSE) up --build -d --wait

## Stop the stack (keeps the lake)
down:
	$(COMPOSE) down

## Stop the stack and wipe the lake, saved sources, connections, schedule and alerts
reset:
	$(COMPOSE) down -v --remove-orphans

## Clear only the expense demo lake, including approvals, schedule and saved sources
expense-demo-reset: reset

## Smoke-test every demo feature through the UI's /api proxy
check:
	@python3 scripts/demo.py --check --url $(UI_URL)

## Unit tests (needs each component's dependencies installed)
test:
	cd pipeline && $(PYTEST) -q
	cd mcp-server && $(PYTEST) -q
	cd agent && $(PYTEST) -q

.PHONY: e2e
e2e:
	bash e2e/run.sh
