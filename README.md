# NIQ Innovation Enablement - Object Counter Challenge

The goal of this repo is demonstrate how to apply Hexagonal Architecture in a ML based system.

This application consists in a Flask API that receives an image and a threshold and returns the number of objects detected in the image.

The application is composed of three layers:

- **entrypoints**: Exposes the API and receives the requests. It is also responsible for validating the requests and returning the responses.

- **adapters**: Communicates with external services. It is responsible for translating the domain objects to the external services objects and vice-versa.

- **domain**: Business logic. It is responsible for orchestrating the calls to the external services and for applying the business rules.

The model used in this example has been taken from 
[Kaggle](https://www.kaggle.com/models/google/mobilenet-v2/tensorFlow1/openimages-v4-ssd-mobilenet-v2/1)


## Instructions to setup the model (Unix)
```bash
mkdir -p tmp/model/ssd_mobilenet_v2/1
curl -L -o tmp/model.tar.gz \
  http://download.tensorflow.org/models/object_detection/ssd_mobilenet_v2_coco_2018_03_29.tar.gz
tar -xzvf tmp/model.tar.gz -C tmp/model
mv \
    tmp/model/ssd_mobilenet_v2_coco_2018_03_29/saved_model/saved_model.pb \
    tmp/model/ssd_mobilenet_v2/1
chmod -R 777 tmp/model
rm tmp/model.tar.gz
rm -rf tmp/model/ssd_mobilenet_v2_coco_2018_03_29
```

By the end you should have the following structure:
 ```
 tmp/
  model/
    ssd_mobilenet_v2/
        1/
        saved_model.pb
 ```

## Setup and run Tensorflow Serving

### For unix systems
```bash
num_physical_cores=$(lscpu --all --parse=SOCKET,CORE | grep -v '^#' | uniq | wc -l)

docker run --rm -d \
    --name=tfserving \
    -p 8501:8501 \
    --mount type=bind,source=$(pwd)/tmp/model,target=/models \
    -e OMP_NUM_THREADS=$num_physical_cores \
    -e TENSORFLOW_INTRA_OP_PARALLELISM=$num_physical_cores \
    -e MODEL_NAME=ssd_mobilenet_v2 \
    tensorflow/serving
```

### For Windows (Powershell)
```powershell
$num_physical_cores=(Get-WmiObject Win32_Processor | Select-Object NumberOfCores).NumberOfCores

docker run --rm -d `
    --name=tfserving `
    -p 8501:8501 `
    -v "$pwd\tmp\model:/models" `
    -e OMP_NUM_THREADS=$num_physical_cores `
    -e TENSORFLOW_INTRA_OP_PARALLELISM=$num_physical_cores `
    -e MODEL_NAME=ssd_mobilenet_v2 `
    tensorflow/serving
```

## Running MongoDB

```bash
docker run --rm --name test-mongo -p 27017:27017 -d mongo:latest
```

## Setup virtualenv (Python >= 3.10)

Unix:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=.
```

Powershell:
```powershell
python3 -m venv .venv
.venv\scripts\Activate.ps1
pip install -r requirements.txt
$Env:PYTHONPATH = "."
```

## Task automation (recommended)

```bash
make setup
make test
make run-dev
```

## One-command Docker stack (app + TF Serving + MongoDB + PostgreSQL)

Default compose mode uses the fake detector (`ENV=dev`) for broad compatibility and fast setup:

```bash
make compose-up
```

Run with PostgreSQL as the active `ObjectCountRepo` backend:

```bash
make compose-up-postgres
```

Run with real TensorFlow Serving (`ENV=prod`, MongoDB backend):

```bash
make model-setup
make compose-up-prod
```

Useful commands:

```bash
make smoke-test
make compose-logs
make compose-down
```

Notes:
- The API is exposed at `http://localhost:5000`.
- TensorFlow Serving is exposed at `http://localhost:8501` when using `make compose-up-prod`.
- For `compose-up`, the default counter backend is in-memory (dev mode).
- For `compose-up-postgres`, the app uses PostgreSQL persistence (still in dev mode with fake detector).
- If your machine uses the newer Compose plugin, run commands as `COMPOSE='docker compose' make compose-up`.


## Run the application

### Using fakes
```bash
python -m counter.entrypoints.webapp
```

### Using real services in docker containers

Unix
```bash
ENV=prod python -m counter.entrypoints.webapp
```
Powershell: 
```powershell
$env:ENV = "prod"
python -m counter.entrypoints.webapp
```

### Using real services with PostgreSQL as the count repository

```bash
ENV=prod \
COUNT_REPO=postgres \
POSTGRES_HOST=localhost \
POSTGRES_PORT=5432 \
POSTGRES_DB=prod_counter \
POSTGRES_USER=postgres \
POSTGRES_PASSWORD=postgres \
python -m counter.entrypoints.webapp
```

## Call the service

```bash
 curl -F "threshold=0.9" -F "file=@resources/images/boy.jpg" http://localhost:5000/object-count
 curl -F "threshold=0.9" -F "file=@resources/images/cat.jpg" http://localhost:5000/object-count
 curl -F "threshold=0.9" -F "file=@resources/images/food.jpg" http://localhost:5000/object-count 
 curl -F "threshold=0.9" -F "file=@resources/images/boy.jpg" http://localhost:5000/object-predictions
```

> [!TIP]
> If you face service connectivity issues on Windows, try replacing "localhost" with "127.0.0.1" globally

## Run the tests

```
pytest
```

## Assignment completion notes

The following items from the homework are now covered:

1. New endpoint for predictions over threshold: `POST /object-predictions`.
2. New relational repository adapter: `CountPostgresRepo` in `counter/adapters/count_repo.py`.
3. Source code review and improvements proposal: see below.
4. Implemented improvements:
    - Request validation for threshold and missing file in Flask entrypoint.
    - Better response serialization via explicit `asdict` conversion.
    - `Makefile` to automate setup/test/run flows.
5. Multi-model setup design notes: see next section.
6. Testing enhancements:
    - Added integration tests for new endpoint and validation behavior.
    - Added a domain test for the new prediction action.

## Proposed improvements

- Add explicit API schema docs (OpenAPI/Swagger) and request/response examples.
- Introduce structured logging and request correlation IDs.
- Add environment-based timeout/retry settings for TensorFlow Serving calls.
- Add CI pipeline (lint + tests) to validate changes automatically.
- Add containerized local stack for app + MongoDB/PostgreSQL + TF Serving.

## Extended retail intelligence stack (Next.js + FastAPI)

This repository now includes a full-stack retail intelligence prototype:

- `frontend/`: Next.js dashboard for shelf audit uploads and KPI visualization.
- `backend/`: FastAPI service for object inference, shelf audit, and dashboard APIs.
- `docker-compose.yml`: contains both independently runnable demos, with a separate retail PostgreSQL database.

### Two demos, one Compose file

The original assignment still uses `make compose-up`. The retail commands explicitly start only the extended services, on different ports. Existing retail PostgreSQL data stays in the `retail-intel_retail_postgres_data` volume. If the previous retail stack is still running, stop its containers before starting the merged stack to free ports 3001, 8010, and 5433; do not delete its volume.

### Start extended stack with OpenAI vision

Set `OPENAI_API_KEY` in the project-root `.env` file. Compose reads it automatically and passes it only to the backend. The file is ignored by Git and excluded from Docker build contexts; never commit your key or enter it in the browser. If the file is missing, copy `.env.example` to `.env`. Optionally change `OPENAI_MODEL` to a vision-capable model available to your account. An OpenAI API account with access and billing is required.

If `OPENAI_API_KEY` or `OPENAI_MODEL` is already set in your shell, that value takes precedence over `.env`. After changing the file, rerun `make retail-up` to recreate the backend with the updated values. Then run:

```bash
make retail-up
make retail-smoke-test
```

Open `http://localhost:3001`. On a fresh database the first visitor creates the initial administrator and workspace, so complete setup before granting anyone else access. Administrators can create users, add existing accounts to a workspace, assign roles and teams, rename a workspace, and remove members. A signed-in user can create another workspace. Temporary passwords must be shared securely; users can change their passwords in **My profile**.

Roles are scoped to each workspace:

- **Admin:** manage workspace, users, roles and teams; run and review audits.
- **Manager:** create teams, view members, run and review audits.
- **Analyst:** run audits and review all workspace history.
- **Viewer:** review workspace audits and team aggregates; cannot create audits.

All workspace members can see all audit results and team aggregates in that workspace; teams are for attribution and filtering, not data-access boundaries. Each audit stores its author and team at the time of creation, and **My audits** filters by the signed-in user. Generated AI suggestions are saved alongside the audit. The overview can also generate a saved workspace brief from up to 50 recent non-simulated audits. Both require human review and send audit text to OpenAI. History displays up to 100 recent records. Workspace and team totals include any simulated audits and should not be treated as inventory.

Images are sent to OpenAI and requests may incur charges; by default the retail stack also retains uploaded images in MLflow as described below. Counts and visible product identifications are estimates; a not-identified item is not proof of an out-of-stock SKU. Expected items are optional and cannot create detections. No calibrated confidence or bounding boxes are returned by this mode. Earlier unassigned audits remain in their original database tables but are not shown in the new workspace history; they are not automatically attributed to a user or workspace.

Each workspace starts with a fictional sample catalog. Open **Stores & Shelves** to view it; admins and managers can add, edit or remove stores, shelves, expected products, and level dimensions, then save the catalog. Changes apply to future audits in that workspace; previous audit snapshots are unchanged. The audit form also supports custom IDs. The per-level hypothetical capacity uses `floor(width inches × depth inches × 0.8 / assumed item footprint in square inches)`; total capacity is the sum of those level estimates. Square feet are width × depth / 144. Dimensions, representative footprints and 80% usable area are assumptions, not measurements or predictions of hidden stock. Product mix, height, packing, and image coverage are unknown. Visible counts and evidence remain separate image-based estimates.

Catalog editing accepts a level count and average width, depth and assumed item footprint. Existing different per-level values remain unchanged until those fields are edited; changing one replaces all levels with uniform averages upon saving. Audit details show a separate hypothetical total: all visible counts are treated as one front row, item depth is approximated as the square root of the average footprint, and the estimated row count is `max(1, floor(average shelf depth / assumed item depth))`. Visible counts per label are multiplied by that row count, assuming identical stock behind them. Shelf area alone cannot determine hidden inventory. The estimate can overcount partially empty shelves or images that already show rear rows and may exceed the capacity estimate. No projection is made without visible counts and saved dimensions. Older audits with saved shelf snapshots are projected on read without changing their stored results.

### MLflow observability

The retail stack starts MLflow at `http://localhost:5050`. Select the `shelf-pulse-openai` experiment and its **Runs** tab after making an OpenAI request. One run is recorded per image analysis, audit recommendation, or workspace brief. Runs include the operation, requested or returned model, workspace/user/team/audit IDs where applicable, provider-call latency, outcome and exception type, image size and dimensions for image requests, and input/output/total, cached and reasoning token counts when supplied by OpenAI. An audit ID correlates the image call with the saved audit; failed calls may have no corresponding saved audit. Latency measures the full SDK call including retries, not end-to-end web request time. SDK retries are not individually tracked. No price estimate is calculated. Missing usage is left absent, not zero.

Each run's **Artifacts** include `input/request.json` (system and user prompts, request settings, and output schema), `output/response.json` (the provider response when available), `output/parsed.json` (parsed output when available), and for image calls `input/shelf_image.*` (the original image). The request JSON refers to the image artifact instead of duplicating base64 bytes. Provider failures retain the request and exception type, but not exception messages or credentials. Existing runs cannot be backfilled.

**Images, prompts, and outputs are retained by default and can contain sensitive information. MLflow is not protected by Shelf Pulse login or workspace permissions**: anyone with access to the local UI can see data from all workspaces. Only use this configuration when authorized. The server is bound to localhost; add authentication, TLS, access controls, retention and deletion policies before wider deployment. The named Docker volume persists across restarts and has no automatic retention policy. The application displays a warning when content or image logging is enabled.

Set `MLFLOW_LOG_IMAGES=false` or `MLFLOW_LOG_CONTENT=false` in the project `.env` and rerun `make retail-up` to disable those artifacts for new calls; this does not remove previously stored data. `MLFLOW_ENABLED=false` disables all tracking, `MLFLOW_EXPERIMENT_NAME` changes the experiment, and `MLFLOW_PORT` changes the localhost UI port. Runs are best effort and queued in memory: an unavailable MLflow server, full queue, or backend restart can lose telemetry without failing an audit. Events are logged manually as tracking runs, not HTTP wire captures or distributed GenAI traces.

**Prototype security:** Retail ports bind to localhost by default; this is a local demonstration, not a production-ready identity system. There is no SSO, MFA, password reset, login rate limiting, email verification, audit log, or formal security review. Do not expose it publicly. For a production deployment use HTTPS, set `SESSION_COOKIE_SECURE=true`, configure appropriate allowed origins and database credentials, and add the missing controls. The original assignment stack is separate and does not inherit these restrictions.

### Single-Machine Fly.io demonstration

See [the Fly deployment guide](deploy/fly/README.md) for a single-Machine demonstration with a persistent volume. This is separate from the local Compose stack and is not production-ready.

For offline simulated results, explicitly set `DETECTOR_MODE=fake` before starting the retail stack; those results do not analyze the image and are labeled as simulated.

### Start extended stack with real TF Serving detector

```bash
make model-setup
make retail-up-prod
```

### Start extended stack with local YOLO detector (optional)

```bash
make retail-up-yolo
```

Notes:
- First startup downloads model weights (default: `yolov8n.pt`) and can take a few minutes.
- YOLO detects generic classes (e.g. `bottle`, `cup`) unless you train/fine-tune for SKU-level labels.
- If YOLO inference fails, the request fails; it never silently falls back to simulated detections.
- The baseline backend image installs only `backend/requirements.txt`; YOLO dependencies are listed separately in `backend/requirements-yolo.txt` for optional use.

### Extended stack service URLs

- Next.js UI: `http://localhost:3001`
- FastAPI backend: `http://localhost:8010`
- FastAPI docs: `http://localhost:8010/docs`
- MLflow UI: `http://localhost:5050`
- PostgreSQL: `localhost:5433`
- TF Serving (retail-prod profile): `localhost:8502`

Port overrides if needed:

```bash
BACKEND_PORT=8200 FRONTEND_PORT=3200 make retail-up
```

### Extended stack lifecycle

```bash
make retail-logs
make retail-down
```

### FastAPI endpoints

- `GET /health`
- `POST /api/v1/auth/bootstrap`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`
- `GET/PATCH /api/v1/me`, `POST /api/v1/me/password`
- `GET/POST /api/v1/workspaces`, workspace teams, members, summary and audit history
- `POST /api/v1/inference/object-count`
- `POST /api/v1/inference/predictions`
- `POST /api/v1/retail/audit` (requires a workspace ID and an authorized user)
- `POST /api/v1/workspaces/{workspace_id}/audits/{run_id}/recommendations`

The object-count and predictions endpoints require a bounding-box detector and are unavailable in OpenAI mode; use the retail audit endpoint instead. The original assignment endpoints are unchanged.

## Supporting multiple internal models

If multiple non-public models need to be served:

- Add a `ModelRegistry` abstraction (domain port) that maps `model_name` to model metadata and serving route.
- Accept `model_name` per request and validate against the registry.
- Support multiple detector adapters under a shared `ObjectDetector` interface, one per framework/runtime.
- Keep model-specific label maps and pre/post-processing in adapter-level components.
- Load credentials/endpoints from environment variables or a secure secret manager.
- Add per-model observability (latency, error rate, prediction counts) and health checks.