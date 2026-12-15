# Shelf Pulse

A local-first retail shelf auditing workspace. Create stores and shelves, upload a shelf photo to count visible products with OpenAI vision, and explore a hypothetical stock scenario.

## Run locally

Requires Python 3.10+ and Node.js 20.9+. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
export OPENAI_API_KEY="your-key"
uvicorn main:app --app-dir backend --port 8000
```

In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. Create a store, add a shelf, select it, and upload a JPEG, PNG, or WebP image (maximum 5 MB). Image analysis requires an OpenAI API key and incurs provider charges. The default vision model is `gpt-4o-mini`; set `OPENAI_VISION_MODEL` to override it. The API docs are at http://localhost:8000/docs.

Stores, shelves, and audit results persist in `shelf_pulse.db` in the API's working directory; set `SHELF_PULSE_DB` to change the path. Deleting a store or shelf also deletes its associated audits. Photos are sent to OpenAI for analysis but are not stored by Shelf Pulse; consult your provider's data policies before uploading. AI counts can be wrong and include only visible units, not backroom or hidden inventory. Review results before acting.

The what-if projection subtracts a user-supplied daily sales assumption from the latest visible total, capped at zero. It is hypothetical, not a forecast or actual inventory, and does not account for replenishment.

Optionally set `MLFLOW_TRACKING_URI` to log the vision model, total visible units, and product-type count to MLflow. Images and product names are not logged. Tracking failures do not prevent audits from being saved.

This MVP has no authentication and is intended for trusted local use only. Do not expose the API or MLflow server to an untrusted network without appropriate authentication and access controls. The API permits browser requests from localhost port 3000; `NEXT_PUBLIC_API_URL` can override the frontend API URL at build/start time.

## Checks

```sh
cd backend && python -m unittest -v
cd ../frontend && npm run lint && npm run build
```
