PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

.PHONY: help install dev run test test-cov docker-build docker-up docker-down clean

help:
	@echo "Meridian Terminal"
	@echo "  make install      create .venv and install the package"
	@echo "  make dev          install package with test extras"
	@echo "  make run          run the server on 127.0.0.1:8420"
	@echo "  make test         run the offline test suite"
	@echo "  make test-cov     run tests with coverage"
	@echo "  make docker-build build the container image"
	@echo "  make docker-up    start with docker compose"
	@echo "  make docker-down  stop docker compose"
	@echo "  make clean        remove caches and build artefacts"

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/python -m pip install --upgrade pip
	$(BIN)/pip install -e .

dev: install
	$(BIN)/pip install -e ".[dev]"

run:
	$(BIN)/meridian

test:
	$(BIN)/pytest

test-cov:
	$(BIN)/pytest --cov=meridian --cov-report=term-missing

docker-build:
	docker build -t meridian-terminal:0.1.0 .

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

clean:
	rm -rf .pytest_cache .coverage htmlcov build dist *.egg-info
	find . -path ./.venv -prune -o -type d -name __pycache__ -exec rm -rf {} +
