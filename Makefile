COMPOSE?=docker-compose
RETAIL_COMPOSE=$(COMPOSE) -p retail-intel --profile retail

.PHONY: help retail-up retail-down retail-logs retail-smoke-test test typecheck fly-deploy

help:
	@echo "Shelf Pulse development commands:"
	@echo "  make retail-up          Build and start the local retail stack"
	@echo "  make retail-smoke-test  Check the local API and frontend"
	@echo "  make retail-logs        Follow backend, frontend, and MLflow logs"
	@echo "  make retail-down        Stop local retail services (keeps database data)"
	@echo "  make test               Run backend and project tests"
	@echo "  make typecheck          Type-check the frontend"
	@echo "  make fly-deploy         Deploy the single-Machine Fly app"

retail-up:
	$(RETAIL_COMPOSE) up --build -d backend frontend mlflow

retail-smoke-test:
	@echo "Checking FastAPI health"
	curl --fail --retry 20 --retry-delay 1 --retry-connrefused http://127.0.0.1:8010/health
	@echo ""
	@echo "Checking Next.js UI"
	curl --fail --retry 20 --retry-delay 1 --retry-connrefused http://127.0.0.1:3001
	@echo ""
	@echo "Retail stack smoke test passed"

retail-down:
	$(RETAIL_COMPOSE) --profile retail-prod stop backend frontend mlflow retail-postgres retail-tfserving

retail-logs:
	$(RETAIL_COMPOSE) logs -f backend frontend mlflow

test:
	.venv/bin/python -m pytest -q tests backend/tests

typecheck:
	frontend/node_modules/.bin/tsc --noEmit --incremental false -p frontend/tsconfig.json

fly-deploy:
	bash deploy/fly/deploy.sh
