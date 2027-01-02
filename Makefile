SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
export PATH := $(CURDIR)/.venv/bin:$(PATH)
# The suite runs on every core (pytest-xdist); PYTEST_ARGS= runs it on one.
# Each test is noted by the line it runs, so `make rules` and `make retest` know
# which tests run which code; the core is the one that tells each test's lines apart.
PYTEST_ARGS ?= -n auto -p pubtest.trace
export COVERAGE_CORE = ctrace

# Quint runs its searches with TLC, from Apalache's release: the one Quint
# asks for, fetched here so that its hash is checked first.
APALACHE_VERSION := 0.62.4
APALACHE_SHA256 := 8ac8488422c30d552735bae11b92a2d014d8e02e8608702acc08f9a2d8a9abb2
APALACHE := models/.quint/apalache-dist-$(APALACHE_VERSION)

.PHONY: help venv lock standard standard-check pages-check functional links rules retest check wheel protect protect-check models clean

help: ## Show available targets
	@grep -hE '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) \
	  | awk -F':.*?## ' '{printf "  %-12s %s\n", $$1, $$2}'

venv: ## Hash-locked environment, with this checkout installed editable
	python3 -m venv .venv
	@# Tried three times: a release download can time out, and pip retries no 504.
	for attempt in 1 2 3; do .venv/bin/pip install --quiet --require-hashes -r tests/requirements.lock && break; \
	  [ "$$attempt" = 3 ] && exit 1; sleep 15; done
	.venv/bin/pip install --quiet --no-deps -e .
	.venv/bin/pubrules derived --write --built  # cublets.json and standard.json: made here, never committed

# Made on first use, so `make protect` needs nothing run before it.
.venv/bin/pubrules:
	$(MAKE) venv

lock: ## Pin tests/requirements.txt, with hashes
	.venv/bin/pubrules lock

standard: ## Regenerate src/pubrules/standard.json from the standard's [checked] tags
	.venv/bin/python -m pubrules.standard

standard-check: ## Fail if src/pubrules/standard.json differs from the standard's tags
	.venv/bin/python -m pubrules.standard --check

functional: ## The Gherkin suite, with its coverage in coverage/coverage.xml
	rm -rf coverage && mkdir coverage
	cd tests && COVERAGE_RCFILE=$(CURDIR)/pyproject.toml COVERAGE_FILE=$(CURDIR)/coverage/.coverage \
	  coverage run -m pytest -q $(PYTEST_ARGS)
	COVERAGE_FILE=coverage/.coverage coverage combine -q
	COVERAGE_FILE=coverage/.coverage coverage xml -q

links: functional ## Link each function to the tests that ran it (coverage/links.json)
	pubtest links

rules: links ## Fail unless each rule with an id (@rule:ITEM.SLUG) has scenarios that run its item
	pubdep rules --check

retest: ## Run the tests of what changed since `make links`
	pubtest tests
	pubtest tests --args > coverage/tests.args
	if [ -s coverage/tests.args ]; then cd tests && python -m pytest -q -n auto @../coverage/tests.args; fi

pages-check: ## Fail if the generated sections of SECURITY.md or a README are out of date
	.venv/bin/pubrules pages --check

check: standard-check pages-check rules ## Everything CI runs

models: .venv/bin/pubrules models/node_modules/.package-lock.json $(APALACHE)/apalache/lib/apalache.jar ## Search the Quint models in models/ (needs Node and Java)
	@# A search calls nothing outside, so this suite needs none of the data repository's cassettes.
	cd models && PUBTEST_CASSETTES=0 python -m pytest -q -n 4

models/node_modules/.package-lock.json: models/package-lock.json
	cd models && npm ci --ignore-scripts --no-audit --no-fund
	touch $@

$(APALACHE)/apalache/lib/apalache.jar:
	mkdir -p $(APALACHE)
	curl -fsSL --retry 3 -o $(APALACHE).tgz https://github.com/apalache-mc/apalache/releases/download/v$(APALACHE_VERSION)/apalache.tgz
	echo "$(APALACHE_SHA256)  $(APALACHE).tgz" | sha256sum -c -
	tar -xzf $(APALACHE).tgz -C $(APALACHE)
	rm $(APALACHE).tgz

wheel: ## Build the wheel a release carries
	.venv/bin/pip wheel --quiet --no-deps . -w dist

protect: .venv/bin/pubrules ## Put the ruleset on this repository (or REPOS="o/r ..."), through gh as their admin
	.venv/bin/pubrules protect $(REPOS)

protect-check: .venv/bin/pubrules ## Show how each repository differs from the ruleset, changing nothing
	.venv/bin/pubrules protect --check $(REPOS)

clean: ## Remove build artifacts
	rm -rf build dist coverage src/*.egg-info .pytest_cache tests/.pytest_cache models/.pytest_cache models/node_modules models/.quint
