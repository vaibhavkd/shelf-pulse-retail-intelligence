PYTHON=.venv/bin/python
PIP=$(PYTHON) -m pip
COMPOSE?=docker-compose
RETAIL_COMPOSE=$(COMPOSE) -p retail-intel --profile retail

.PHONY: setup model-setup test smoke-test retail-smoke-test run-dev run-prod run-prod-postgres compose-up compose-up-postgres compose-up-prod compose-down compose-logs retail-up retail-up-yolo retail-up-prod retail-down retail-logs

setup:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt


model-setup:
	mkdir -p tmp/model/ssd_mobilenet_v2/1
	curl -L -o tmp/model.tar.gz http://download.tensorflow.org/models/object_detection/ssd_mobilenet_v2_coco_2018_03_29.tar.gz
	tar -xzvf tmp/model.tar.gz -C tmp/model
	mv tmp/model/ssd_mobilenet_v2_coco_2018_03_29/saved_model/saved_model.pb tmp/model/ssd_mobilenet_v2/1
	rm tmp/model.tar.gz
	rm -rf tmp/model/ssd_mobilenet_v2_coco_2018_03_29


test:
	$(PYTHON) -m pytest -q


smoke-test:
	@echo "Checking /object-count"
	curl --fail -F "threshold=0.9" -F "file=@resources/images/boy.jpg" http://localhost:5000/object-count
	@echo ""
	@echo "Checking /object-predictions"
	curl --fail -F "threshold=0.9" -F "file=@resources/images/boy.jpg" http://localhost:5000/object-predictions
	@echo ""
	@echo "Smoke test passed"


retail-smoke-test:
	@echo "Checking FastAPI health"
	curl --fail --retry 20 --retry-delay 1 --retry-connrefused http://127.0.0.1:8010/health
	@echo ""
	@echo "Checking Next.js UI"
	curl --fail --retry 20 --retry-delay 1 --retry-connrefused http://127.0.0.1:3001
	@echo ""
	@echo "Retail stack smoke test passed"


run-dev:
	PYTHONPATH=. $(PYTHON) -m counter.entrypoints.webapp


run-prod:
	ENV=prod COUNT_REPO=mongo PYTHONPATH=. $(PYTHON) -m counter.entrypoints.webapp


run-prod-postgres:
	ENV=prod COUNT_REPO=postgres PYTHONPATH=. $(PYTHON) -m counter.entrypoints.webapp


compose-up:
	$(COMPOSE) up --build -d


compose-up-postgres:
	COUNT_REPO=postgres $(COMPOSE) up --build -d


compose-up-prod:
	ENV=prod COUNT_REPO=mongo $(COMPOSE) --profile prod up --build -d


compose-down:
	$(COMPOSE) down


compose-logs:
	$(COMPOSE) logs -f app


retail-up:
	$(RETAIL_COMPOSE) up --build -d backend frontend mlflow


retail-up-yolo:
	DETECTOR_MODE=yolo $(RETAIL_COMPOSE) up --build -d backend frontend mlflow


retail-up-prod:
	DETECTOR_MODE=tfserving $(RETAIL_COMPOSE) --profile retail-prod up --build -d backend frontend mlflow retail-tfserving


retail-down:
	$(RETAIL_COMPOSE) --profile retail-prod stop backend frontend mlflow retail-postgres retail-tfserving


retail-logs:
	$(RETAIL_COMPOSE) logs -f backend frontend mlflow
