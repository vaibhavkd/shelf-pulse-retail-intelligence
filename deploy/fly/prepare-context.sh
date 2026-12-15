#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
project="$(cd "$(dirname "$0")/../.." && pwd)"
counter="${COUNTER_SOURCE:-$project/../object-counter-main/counter}"
[[ -f "$counter/adapters/object_detector.py" && -f "$counter/domain/models.py" ]] || { echo 'Set COUNTER_SOURCE to the original counter package directory.' >&2; exit 1; }
context="$(mktemp -d "${TMPDIR:-/tmp}/shelf-pulse-fly.XXXXXXXX")"
trap 'rm -rf "$context"' ERR
mkdir -p "$context/backend" "$context/frontend" "$context/deploy/fly" "$context/counter/adapters" "$context/counter/domain"
cp "$project/.dockerignore" "$project/fly.toml" "$context/"
cp "$project/backend/requirements.txt" "$context/backend/"
cp -R "$project/backend/app" "$context/backend/"
cp "$project/frontend/package.json" "$project/frontend/next.config.mjs" "$project/frontend/next-env.d.ts" "$project/frontend/tsconfig.json" "$context/frontend/"
[[ ! -f "$project/frontend/package-lock.json" ]] || cp "$project/frontend/package-lock.json" "$context/frontend/"
cp -R "$project/frontend/app" "$context/frontend/"
[[ ! -d "$project/frontend/public" ]] || cp -R "$project/frontend/public" "$context/frontend/"
cp "$project/deploy/fly/Dockerfile" "$project/deploy/fly/start.sh" "$project/deploy/fly/nginx.conf" "$context/deploy/fly/"
cp "$counter/__init__.py" "$context/counter/"
cp "$counter/adapters/__init__.py" "$counter/adapters/object_detector.py" "$counter/adapters/mscoco_label_map.json" "$context/counter/adapters/"
cp "$counter/domain/__init__.py" "$counter/domain/models.py" "$counter/domain/ports.py" "$counter/domain/predictions.py" "$context/counter/domain/"
printf '%s\n' "$context"