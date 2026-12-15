# Shelf Pulse Retail Intelligence

Shelf Pulse is a retail shelf-auditing prototype. Upload a shelf image, review AI-estimated visible products, and compare the results with a configurable store and shelf catalog. It includes workspace accounts and roles, audit history, hypothetical inventory projections, and MLflow tracking for OpenAI calls.

> **Prototype notice:** Product identification and visible counts are estimates, not verified inventory. The behind-the-front-row projection is hypothetical and depends on explicit shelf and item-size assumptions. Review results before acting on them.

## Features

- Analyze shelf images with OpenAI vision and review item evidence and expected-item assessments.
- Manage stores, shelves, expected products, and shelf-level dimensions by workspace.
- Keep visible counts separate from estimated shelf capacity and hypothetical stock behind the front row.
- Organize audits, teams, users, and roles within workspaces.
- Track model requests and results with MLflow.
- Run a local Docker Compose stack or deploy the retail app to one Fly.io Machine.

## Run locally

### Requirements

- Docker and Docker Compose
- An OpenAI API key with access to the configured vision model and billing enabled

### Start

1. Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. Adjust `OPENAI_MODEL` if needed.
2. From the repository root, start the retail services:

   ```bash
   make retail-up
   make retail-smoke-test
   ```

3. Open the frontend at [http://localhost:3001](http://localhost:3001). On a new database, create the initial administrator and workspace promptly.

The local retail stack uses separate ports and a separate PostgreSQL volume from the original object-counter demo. To stop the retail services, run `make retail-down`. To follow their logs, run `make retail-logs`.

| Service | Local address |
| --- | --- |
| Shelf Pulse UI | http://localhost:3001 |
| FastAPI API | http://localhost:8010 |
| FastAPI OpenAPI docs | http://localhost:8010/docs |
| MLflow UI | http://localhost:5050 |
| Retail PostgreSQL | localhost:5433 |

### Configuration

The main local settings are in `.env.example`:

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | API key for image analysis and generated recommendations |
| `OPENAI_MODEL` | OpenAI model name; defaults to `gpt-4o` |
| `MLFLOW_ENABLED` | Enable or disable tracking |
| `MLFLOW_LOG_IMAGES` | Retain uploaded images as MLflow artifacts |
| `MLFLOW_LOG_CONTENT` | Retain prompts and model outputs as MLflow artifacts |
| `MLFLOW_EXPERIMENT_NAME` | MLflow experiment name |

Never commit `.env` or expose API keys in the browser. Shell environment variables override values from `.env`.

## Audits and estimates

To try the platform, upload one of the sample shelf images in [test_data](test_data/), such as `img-1-Colourful Supermarket Beverage Display.png` or `img-2-Supermarket Beverage Shelf with Stock Gaps.png`.

The OpenAI mode attempts to identify products visible in the image. Expected products are optional context; they do not create detections. The system does not return calibrated confidence or bounding boxes in this mode. An item not identified in an image is not evidence that it is out of stock.

Shelf capacity and hidden-stock projections are separate, assumption-based estimates. Capacity uses level width and depth with an assumed item footprint and 80% usable area. The hidden-stock projection treats visible items as one front row and assumes similar items are placed behind them based on average shelf depth and item footprint. These estimates can be inaccurate when shelves are partially empty, items vary in size, or the image already shows multiple rows. No projection is produced without visible counts and saved shelf dimensions. Prior audit snapshots are retained; changing the catalog affects future audits.

## MLflow and data handling

Open `http://localhost:5050`, select the `shelf-pulse-openai` experiment, and view **Runs** after an OpenAI operation. Depending on configuration, runs can include request and response artifacts and original shelf images. Tracking is best-effort: an unavailable MLflow service or backend restart can lose telemetry without failing an audit.

**Privacy:** Images, prompts, and outputs may contain sensitive information. MLflow does not enforce Shelf Pulse workspace permissions, and the local MLflow UI is available to anyone who can access the host. Image and content logging are enabled by default in the sample configuration. Set `MLFLOW_LOG_IMAGES=false` and/or `MLFLOW_LOG_CONTENT=false` to stop retaining those artifacts for new calls; this does not remove existing artifacts.

## Deploy to Fly.io

A single-Machine Fly deployment guide is at [deploy/fly/README.md](deploy/fly/README.md). After installing and authenticating with `flyctl`, deploy code changes from the repository root with:

```bash
bash deploy/fly/deploy.sh
```

This packages the app with its adjacent `object-counter-main/counter` dependency, deploys one Machine, and cleans up the temporary build context. The Fly setup has a persistent volume but is a single point of failure; it is intended for demonstration, not production. Back up PostgreSQL and MLflow data independently. Do not scale this configuration to multiple Machines.

## Tests

Run the backend and project tests from the repository root:

```bash
.venv/bin/python -m pytest -q tests backend/tests
```

Run the frontend type check if frontend dependencies are installed:

```bash
frontend/node_modules/.bin/tsc --noEmit --incremental false -p frontend/tsconfig.json
```

## API overview

- `GET /health`
- `POST /api/v1/auth/bootstrap`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`
- `GET /api/v1/workspaces` and workspace catalog, member, team, audit-history, and summary routes
- `POST /api/v1/retail/audit`
- `POST /api/v1/workspaces/{workspace_id}/audits/{run_id}/recommendations`

See the interactive API documentation at `/docs` when the backend is running.
