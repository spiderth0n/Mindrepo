.PHONY: help install test lint run demo clean
VENV := .venv
BIN := $(VENV)/bin

help: ## show this help
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install: ## create a venv and install in editable mode with dev tools
	python3 -m venv $(VENV)
	$(BIN)/pip install -q -e ".[dev]"

test: ## run the tests
	$(BIN)/pytest -q

lint: ## ruff check
	$(BIN)/ruff check .

run: ## serve the PWA at http://127.0.0.1:8780
	$(BIN)/mindrepo serve

demo: ## remember, recall, skills, MCP handshake and export on a throwaway copy
	@rm -rf .demo && mkdir .demo && cp -r memories skills prompts .demo/
	$(BIN)/mindrepo --root .demo stats
	$(BIN)/mindrepo --root .demo remember -t demo "The demo user likes tea in the morning"
	$(BIN)/mindrepo --root .demo recall "morning tea"
	$(BIN)/mindrepo --root .demo recall "deploy"
	$(BIN)/mindrepo --root .demo skill list
	$(BIN)/mindrepo --root .demo prompt search commit
	@printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
	  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
	  | $(BIN)/mindrepo-mcp --root .demo | cut -c1-160
	$(BIN)/mindrepo --root .demo export -o .demo/bundle.json
	@rm -rf .demo

clean:
	rm -rf .demo .pytest_cache .ruff_cache .mindrepo $(VENV) src/*.egg-info
