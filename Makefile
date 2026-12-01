.PHONY: setup check test eval bench demo build deploy clean

PYTHON ?= python3
PORT ?= 8080
IMAGE_NAME ?= floodline:local

setup:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -r requirements.txt -r requirements-dev.txt
	$(PYTHON) scripts/fetch_demo_data.py

check:
	ruff check backend scripts
	mypy backend/app
	$(PYTHON) -m pytest backend/tests --cov=backend/app --cov-report=term-missing --cov-fail-under=70
	$(PYTHON) -m pytest backend/tests --cov=backend/app/geo --cov=backend/app/hazard --cov=backend/app/planning --cov=backend/app/agents --cov=backend/app/export --cov=backend/app/api --cov-report=term-missing --cov-fail-under=80
	bandit -q -r backend/app -ll
	$(PYTHON) scripts/check_contrast.py
	$(PYTHON) scripts/check_readme.py
	bash scripts/check_repo_hygiene.sh

test:
	$(PYTHON) -m pytest backend/tests -v --cov=backend/app --cov-report=term-missing

eval:
	$(PYTHON) -m backend.app.eval.report

bench:
	$(PYTHON) -m backend.app.edge.benchmark

demo:
	$(PYTHON) scripts/build_demo_artifacts.py
	uvicorn backend.app.main:app --host 0.0.0.0 --port $(PORT)

build:
	docker build -t $(IMAGE_NAME) .

deploy:
	bash deploy/cloudrun.sh

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage coverage.xml htmlcov
	find backend scripts -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
