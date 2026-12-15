#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PGDATA=/data/postgres
export POSTGRES_DSN="${POSTGRES_DSN:-postgresql:///retail_intel?host=/run/postgresql&user=app}"
export ALLOWED_ORIGINS="${ALLOWED_ORIGINS:-}"
if [[ -z "$ALLOWED_ORIGINS" ]]; then
    echo 'ALLOWED_ORIGINS must contain the HTTPS application origin (and any other allowed origins).' >&2
    exit 1
fi
if ! mountpoint -q /data; then
    echo '/data must be a mounted persistent volume; refusing to initialize ephemeral storage.' >&2
    exit 1
fi

install -d -o postgres -g postgres -m 0700 "$PGDATA"
install -d -o app -g app -m 0700 /data/mlflow /data/mlflow/artifacts
install -d -o postgres -g app -m 0770 /run/postgresql
if [[ ! -s "$PGDATA/PG_VERSION" ]]; then
    if [[ -n "$(ls -A "$PGDATA")" ]]; then
        echo 'PostgreSQL directory is not empty but has no PG_VERSION; refusing to overwrite it.' >&2
        exit 1
    fi
    runuser -u postgres -- initdb -D "$PGDATA" --username=postgres --auth-local=peer --auth-host=reject
fi

pids=()
cleanup() {
    trap - EXIT TERM INT
    # Stop request handlers before the DB; each service has its own process group.
    for ((i=${#pids[@]}-1; i>=1; i--)); do
        kill -TERM -- "-${pids[i]}" 2>/dev/null || kill -TERM "${pids[i]}" 2>/dev/null || true
    done
    for ((i=${#pids[@]}-1; i>=1; i--)); do wait "${pids[i]}" 2>/dev/null || true; done
    if [[ ${#pids[@]} -gt 0 ]]; then
        runuser -u postgres -- pg_ctl -D "$PGDATA" -m fast -w -t 25 stop || kill -TERM -- "-${pids[0]}" 2>/dev/null || true
        wait "${pids[0]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

launch() { setsid "$@" & pids+=("$!"); }
wait_for() {
    local name="$1"; shift
    for ((attempt=0; attempt<120; attempt++)); do
        if "$@" >/dev/null 2>&1; then return 0; fi
        for pid in "${pids[@]}"; do
            if ! kill -0 "$pid" 2>/dev/null; then
                echo "$name startup failed: a service exited." >&2
                return 1
            fi
        done
        sleep 1
    done
    echo "$name did not become ready in 120 seconds." >&2
    return 1
}
pg_admin() { runuser -u postgres -- psql -h /run/postgresql -d postgres -v ON_ERROR_STOP=1 "$@"; }
http_ok() { curl --fail --silent --show-error --max-time 3 "$1" >/dev/null; }
db_ok() { runuser -u app -- psql -X -q -d "$POSTGRES_DSN" -c 'SELECT 1' >/dev/null; }

# No TCP listener and peer authentication: the app OS user can only log in as
# the app database role. Other local services run as that same unprivileged user.
launch runuser -u postgres -- postgres -D "$PGDATA" -c listen_addresses= -c unix_socket_directories=/run/postgresql -c unix_socket_permissions=0770 -c unix_socket_group=app
wait_for postgres runuser -u postgres -- pg_isready -h /run/postgresql -d postgres
if [[ "$(pg_admin -tAc "SELECT 1 FROM pg_roles WHERE rolname='app'")" != 1 ]]; then
    pg_admin -c 'CREATE ROLE app LOGIN'
fi
if [[ "$(pg_admin -tAc "SELECT 1 FROM pg_database WHERE datname='retail_intel'")" != 1 ]]; then
    pg_admin -c 'CREATE DATABASE retail_intel OWNER app'
fi
wait_for database db_ok

launch runuser -u app -- mlflow server --host 127.0.0.1 --port 5000 --backend-store-uri sqlite:////data/mlflow/mlflow.db --artifacts-destination /data/mlflow/artifacts --allowed-hosts localhost:5000,127.0.0.1:5000 --workers 1
wait_for mlflow http_ok http://127.0.0.1:5000/health
launch runuser -u app -- uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
wait_for backend http_ok http://127.0.0.1:8000/health
launch runuser -u app -- node /app/frontend/node_modules/next/dist/bin/next start /app/frontend -H 127.0.0.1 -p 3000
wait_for frontend http_ok http://127.0.0.1:3000/
launch nginx -g 'daemon off;'
wait_for proxy http_ok http://127.0.0.1:8080/health

# Persistent failure of any dependency fails the Machine rather than serving a
# misleadingly healthy backend. Individual transient probe failures are tolerated.
monitor() {
    local failures=0
    while sleep 10; do
        if db_ok && http_ok http://127.0.0.1:5000/health && http_ok http://127.0.0.1:8000/health && http_ok http://127.0.0.1:3000/ && http_ok http://127.0.0.1:8080/health; then
            failures=0
        else
            failures=$((failures+1))
            if (( failures >= 3 )); then echo 'Repeated dependency health check failure.' >&2; return 1; fi
        fi
    done
}
monitor & pids+=("$!")
echo 'All services are ready.'
set +e
wait -n "${pids[@]}"
status=$?
set -e
echo "A critical service exited (status $status); stopping the Machine." >&2
exit 1