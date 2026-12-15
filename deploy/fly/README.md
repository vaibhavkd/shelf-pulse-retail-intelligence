# Single-Machine Fly.io demo

This separate deployment runs Next.js, FastAPI, PostgreSQL, MLflow and nginx in one image, not Docker Compose. Only nginx is publicly routed; PostgreSQL uses a local Unix socket and MLflow listens on localhost. The application login is public and the prototype has no rate limiting or MFA; it is not production-ready. On a fresh database the first visitor can create the initial administrator, so restrict network access until setup is complete.

**Cost and data:** One always-on Machine and a 10 GB volume incur Fly charges, and OpenAI calls incur separate charges. Check current pricing before deployment. This is a single point of failure, including during deploys. PostgreSQL and MLflow share one persistent volume. Daily snapshots are not a backup strategy: create and test independent PostgreSQL backups and MLflow artifact backups. The volume is not replicated, so disk or host failure can cause downtime or data loss. Scaling to multiple Machines creates independent databases and must not be used for this design.

MLflow stores prompts, outputs, and original images by default; these may contain sensitive information. MLflow does not enforce workspace permissions and is not exposed through public nginx. Only trusted Fly organization administrators with Machine access should access it. Set `MLFLOW_LOG_IMAGES` and/or `MLFLOW_LOG_CONTENT` to `false` in the Fly config before deploying to disable logging of new sensitive artifacts; that does not remove existing artifacts.

## Deploy

1. Install [flyctl](https://fly.io/docs/flyctl/install/) and sign in with `fly auth login`. A Fly organization with billing is required. Choose a globally unique app name and a nearby region; edit `app` and `primary_region` in the root `fly.toml`. The default 2 GB RAM is an unbenchmarked starting point; monitor memory and increase it if needed. Confirm costs for your chosen region and size.
2. From the project root, create the app and stage secrets. Replace the example hostname with your selected app name. Enter the key privately when prompted; do not commit secrets or paste them into shell history. The `read` command below uses Bash.

   ```bash
   fly apps create YOUR-UNIQUE-APP-NAME
   fly secrets set --stage ALLOWED_ORIGINS=https://YOUR-UNIQUE-APP-NAME.fly.dev
   read -r -s -p 'OpenAI API key: ' key; echo
   printf 'OPENAI_API_KEY=%s\n' "$key" | fly secrets import --stage
   unset key
   ```

   Add any custom HTTPS origins, comma-separated, to `ALLOWED_ORIGINS` before using them. The OpenAI key must be permitted to use the configured model.
3. This repository's detector imports the original assignment's `counter` package. The preparation script creates an isolated temporary build context using the adjacent `object-counter-main/counter` directory, excluding `.env`, credentials and data. If that sibling is elsewhere, set `COUNTER_SOURCE` to the absolute path of its `counter` directory. Deploy the prepared context (not the project root), and remove it afterward:

   ```bash
   bash deploy/fly/deploy.sh
   ```

   This script prepares a temporary, secret-free build context, deploys it, and removes it afterward. After code changes, run the same command again. It passes `--ha=false` to keep Fly from creating a second Machine. Fly stops the running Machine during updates. Don't delete the Fly volume when redeploying.
4. Visit the app's HTTPS URL and immediately create the initial administrator and workspace before allowing public access. Verify login, catalog editing and an audit. New Fly storage is empty: this procedure does **not** migrate local accounts, audits, catalog changes or MLflow history. Plan and test any data migration separately.

## Operations

Use `fly status` and `fly logs` to troubleshoot. `fly ssh console` provides administrative access to the Machine; from there, `curl http://127.0.0.1:5000/health` checks MLflow. The MLflow UI is intentionally not public. To view it from your computer, use an authenticated SSH local-forward over Fly's private network; don't expose its port publicly. Fly organization access is highly privileged and MLflow content is not workspace-isolated.

The OpenAI detector is the supported mode in this image. YOLO and TensorFlow Serving are not installed. The app expects the persistent Fly volume at `/data`, and refuses to start without it or `ALLOWED_ORIGINS`. The default local Postgres database uses peer authentication and no network listener; do not point `POSTGRES_DSN` to an external server without adapting the startup script.