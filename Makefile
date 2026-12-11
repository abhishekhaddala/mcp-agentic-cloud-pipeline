.PHONY: install test run docker-build docker-up

install:
	python -m pip install --upgrade pip
	pip install -r requirements.txt

test:
	python -m pytest -v

run:
	uvicorn main:app --host 0.0.0.0 --port 8000 --reload

docker-build:
	docker build -t mcp-agentic-cloud-pipeline:latest .

docker-up:
	docker compose up --build
