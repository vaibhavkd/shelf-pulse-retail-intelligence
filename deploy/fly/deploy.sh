#!/usr/bin/env bash
set -Eeuo pipefail

project_root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$project_root"

context="$(bash deploy/fly/prepare-context.sh)"
cleanup() {
    rm -rf "$context"
}
trap cleanup EXIT

fly deploy "$context" --ha=false "$@"
