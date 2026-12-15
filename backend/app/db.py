import json
import time
from datetime import datetime
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from app.settings import settings


def _connect_with_retry(max_attempts: int = 12, sleep_seconds: float = 1.5):
    last_error = None
    for _ in range(max_attempts):
        try:
            return psycopg.connect(settings.postgres_dsn, autocommit=True)
        except psycopg.Error as error:  # pragma: no cover - startup race in containerized env
            last_error = error
            time.sleep(sleep_seconds)

    raise RuntimeError(f"Unable to connect to Postgres after {max_attempts} attempts") from last_error


def init_db() -> None:
    with _connect_with_retry() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS inference_runs (
                    run_id UUID PRIMARY KEY,
                    created_at TIMESTAMPTZ NOT NULL,
                    store_id TEXT NOT NULL,
                    shelf_id TEXT NOT NULL,
                    image_name TEXT NOT NULL,
                    threshold DOUBLE PRECISION NOT NULL,
                    detector_mode TEXT NOT NULL,
                    total_detections INTEGER NOT NULL,
                    missing_classes JSONB NOT NULL,
                    share_of_shelf JSONB NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS detections (
                    id BIGSERIAL PRIMARY KEY,
                    run_id UUID NOT NULL REFERENCES inference_runs(run_id) ON DELETE CASCADE,
                    class_name TEXT NOT NULL,
                    score DOUBLE PRECISION NOT NULL,
                    bbox_xmin DOUBLE PRECISION NOT NULL,
                    bbox_ymin DOUBLE PRECISION NOT NULL,
                    bbox_xmax DOUBLE PRECISION NOT NULL,
                    bbox_ymax DOUBLE PRECISION NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS vision_audits (
                    run_id UUID PRIMARY KEY,
                    created_at TIMESTAMPTZ NOT NULL,
                    store_id TEXT NOT NULL,
                    shelf_id TEXT NOT NULL,
                    result JSONB NOT NULL
                )
                """
            )
            cur.execute("""
                CREATE TABLE IF NOT EXISTS sp_users (
                    id UUID PRIMARY KEY, email TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL, password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE TABLE IF NOT EXISTS sp_sessions (
                    token_hash TEXT PRIMARY KEY, user_id UUID NOT NULL REFERENCES sp_users(id) ON DELETE CASCADE,
                    expires_at TIMESTAMPTZ NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sp_workspaces (
                    id UUID PRIMARY KEY, name TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE TABLE IF NOT EXISTS sp_workspace_catalogs (
                    workspace_id UUID PRIMARY KEY REFERENCES sp_workspaces(id) ON DELETE CASCADE,
                    version BIGINT NOT NULL CHECK (version >= 1),
                    stores JSONB NOT NULL CHECK (jsonb_typeof(stores) = 'array')
                );
                CREATE TABLE IF NOT EXISTS sp_teams (
                    id UUID PRIMARY KEY, workspace_id UUID NOT NULL REFERENCES sp_workspaces(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, UNIQUE(workspace_id, name), UNIQUE(workspace_id, id)
                );
                CREATE TABLE IF NOT EXISTS sp_memberships (
                    workspace_id UUID NOT NULL REFERENCES sp_workspaces(id) ON DELETE CASCADE,
                    user_id UUID NOT NULL REFERENCES sp_users(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'manager', 'analyst', 'viewer')),
                    team_id UUID, PRIMARY KEY(workspace_id, user_id),
                    FOREIGN KEY(workspace_id, team_id) REFERENCES sp_teams(workspace_id, id)
                );
                CREATE TABLE IF NOT EXISTS sp_audits (
                    run_id UUID PRIMARY KEY, workspace_id UUID NOT NULL REFERENCES sp_workspaces(id),
                    user_id UUID NOT NULL REFERENCES sp_users(id),
                    team_id UUID, created_at TIMESTAMPTZ NOT NULL, result JSONB NOT NULL,
                    insight JSONB, FOREIGN KEY(workspace_id, team_id) REFERENCES sp_teams(workspace_id, id)
                );
                CREATE INDEX IF NOT EXISTS sp_audits_workspace_created ON sp_audits(workspace_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS sp_audits_user ON sp_audits(workspace_id, user_id);
                CREATE TABLE IF NOT EXISTS sp_workspace_insights (
                    id UUID PRIMARY KEY, workspace_id UUID NOT NULL REFERENCES sp_workspaces(id),
                    user_id UUID NOT NULL REFERENCES sp_users(id),
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(), result JSONB NOT NULL
                );
            """)


def save_vision_audit(result: dict) -> None:
    with _connect_with_retry() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO vision_audits (run_id, created_at, store_id, shelf_id, result)
                   VALUES (%s, %s, %s, %s, %s::jsonb)""",
                (result["run_id"], result["created_at"], result["store_id"], result["shelf_id"],
                 json.dumps(result, default=str)),
            )


def fetch_vision_dashboard(store_id: str | None = None, limit: int = 10) -> dict:
    from collections import Counter

    with _connect_with_retry() as conn:
        conn.row_factory = dict_row
        with conn.cursor() as cur:
            cur.execute(
                "SELECT result FROM vision_audits WHERE (%s::text IS NULL OR store_id = %s) "
                "ORDER BY created_at DESC",
                (store_id, store_id),
            )
            runs = [row["result"] for row in cur.fetchall()]
    counts = Counter()
    for run in runs:
        for item in run["counts_by_class"]:
            counts[item["object_class"]] += item["count"]
    return {
        "kpis": {
            "total_runs": len(runs),
            "avg_detections_per_run": sum(run["total_detections"] for run in runs) / len(runs) if runs else 0,
            "avg_oos_rate": None,
        },
        "top_classes": [{"object_class": name, "count": count} for name, count in counts.most_common(5)],
        "recent_runs": runs[:limit],
    }


def save_audit_run(
    store_id: str,
    shelf_id: str,
    image_name: str,
    threshold: float,
    detector_mode: str,
    predictions: list,
    missing_classes: list[str],
    share_of_shelf: dict[str, float],
) -> tuple[str, datetime]:
    run_id = str(uuid4())
    created_at = datetime.utcnow()

    with _connect_with_retry() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO inference_runs (
                    run_id, created_at, store_id, shelf_id, image_name,
                    threshold, detector_mode, total_detections, missing_classes, share_of_shelf
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                """,
                (
                    run_id,
                    created_at,
                    store_id,
                    shelf_id,
                    image_name,
                    threshold,
                    detector_mode,
                    len(predictions),
                    json.dumps(missing_classes),
                    json.dumps(share_of_shelf),
                ),
            )

            for prediction in predictions:
                cur.execute(
                    """
                    INSERT INTO detections (
                        run_id, class_name, score, bbox_xmin, bbox_ymin, bbox_xmax, bbox_ymax
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        run_id,
                        prediction.class_name,
                        prediction.score,
                        prediction.box.xmin,
                        prediction.box.ymin,
                        prediction.box.xmax,
                        prediction.box.ymax,
                    ),
                )

    return run_id, created_at


def fetch_dashboard(store_id: str | None = None, limit: int = 10) -> dict:
    with _connect_with_retry() as conn:
        conn.row_factory = dict_row
        with conn.cursor() as cur:
            if store_id:
                cur.execute(
                    """
                    SELECT COUNT(*) AS total_runs,
                           COALESCE(AVG(total_detections), 0) AS avg_detections
                    FROM inference_runs
                    WHERE store_id = %s
                    """,
                    (store_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT COUNT(*) AS total_runs,
                           COALESCE(AVG(total_detections), 0) AS avg_detections
                    FROM inference_runs
                    """
                )
            kpis = cur.fetchone() or {"total_runs": 0, "avg_detections": 0}

            where_clause = "WHERE r.store_id = %s" if store_id else ""
            args = (store_id,) if store_id else tuple()

            cur.execute(
                f"""
                SELECT d.class_name, COUNT(*) AS count
                FROM detections d
                JOIN inference_runs r ON r.run_id = d.run_id
                {where_clause}
                GROUP BY d.class_name
                ORDER BY count DESC
                LIMIT 5
                """,
                args,
            )
            top_classes = cur.fetchall()

            if store_id:
                cur.execute(
                    """
                    SELECT run_id, created_at, store_id, shelf_id, total_detections, detector_mode,
                           missing_classes, share_of_shelf
                    FROM inference_runs
                    WHERE store_id = %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (store_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT run_id, created_at, store_id, shelf_id, total_detections, detector_mode,
                           missing_classes, share_of_shelf
                    FROM inference_runs
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            recent_runs = cur.fetchall()

    avg_oos_rate = 0.0
    if recent_runs:
        rates = []
        for run in recent_runs:
            missing = run["missing_classes"]
            denominator = max(len(missing) + len(run["share_of_shelf"]), 1)
            rates.append(len(missing) / denominator)
        avg_oos_rate = sum(rates) / len(rates)

    return {
        "kpis": {
            "total_runs": int(kpis["total_runs"]),
            "avg_detections_per_run": float(kpis["avg_detections"]),
            "avg_oos_rate": float(avg_oos_rate),
        },
        "top_classes": [
            {"object_class": row["class_name"], "count": int(row["count"])} for row in top_classes
        ],
        "recent_runs": recent_runs,
    }
