# One shared venv for every Python repo: ../.venv (never one per repo).
VENV ?= $(abspath ../.venv)
PY   := $(VENV)/bin/python
IMAGE ?= quantdesk-research:local

.PHONY: ci lint typecheck test registry contracts install image image-check lock

ci: lint typecheck test registry contracts

install:
	VIRTUAL_ENV=$(VENV) uv pip install --require-hashes -r requirements-dev.txt

lint:
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .

typecheck:
	$(VENV)/bin/mypy

test:
	$(PY) -m pytest

registry:
	$(PY) scripts/registry.py validate

contracts:
	$(PY) scripts/check_contracts.py

lock:
	uv pip compile requirements.in --generate-hashes --universal --python-version 3.12 -o requirements.txt
	uv pip compile requirements-dev.in --generate-hashes --universal --python-version 3.12 -o requirements-dev.txt

image:
	docker build -t $(IMAGE) .

image-check: image
	scripts/check_image.sh $(IMAGE)
