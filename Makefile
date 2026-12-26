UV ?= uv
PYTEST = $(UV) run --with pytest==9.2.0 --with numpy==2.5.5 --with scipy==1.18.1 --with defusedxml==0.7.1 --with trimesh==5.2.2 --with embreex==4.4.0.post1 --with matplotlib==3.11.2 --with shapely==2.2.0 --with manifold3d==4.0.0 pytest

.DEFAULT_GOAL := help
.PHONY: help test test-e2e validate

help: ## List targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

test: ## Unit tests
	$(PYTEST) tests -q

test-e2e: ## End-to-end run on a real job: make test-e2e E2E_JOB=<project>/models/<name>/job.toml
	E2E_JOB=$(E2E_JOB) $(PYTEST) tests -q -m slow

validate: ## Validate the plugin manifest
	claude plugin validate .
