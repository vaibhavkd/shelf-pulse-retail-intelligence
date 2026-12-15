import base64
import binascii
import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel, Field, StringConstraints, ValidationError


app = FastAPI(title="Shelf Pulse API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
DB_PATH = os.environ.get("SHELF_PULSE_DB", "shelf_pulse.db")


@contextmanager
def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db():
    with db() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS stores (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shelves (
                id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audits (
                id INTEGER PRIMARY KEY, shelf_id INTEGER NOT NULL REFERENCES shelves(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL, counts TEXT NOT NULL
            );
        """)


init_db()


class StoreInput(BaseModel):
    name: Name
    location: Name


class ShelfInput(BaseModel):
    store_id: int
    name: Name


class ProductCount(BaseModel):
    product: Name
    count: int = Field(ge=0, le=10000)


class VisionResult(BaseModel):
    products: list[ProductCount] = Field(max_length=100)


class AuditInput(BaseModel):
    shelf_id: int
    image: str = Field(max_length=7_000_000)


def require_row(connection, table, row_id):
    row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"{table[:-1].capitalize()} not found")
    return row


@app.get("/stores")
def list_stores():
    with db() as connection:
        return [dict(row) for row in connection.execute("SELECT * FROM stores ORDER BY name, id")]


@app.post("/stores", status_code=201)
def create_store(store: StoreInput):
    with db() as connection:
        cursor = connection.execute("INSERT INTO stores (name, location) VALUES (?, ?)", (store.name, store.location))
        return dict(require_row(connection, "stores", cursor.lastrowid))


@app.delete("/stores/{store_id}", status_code=204)
def delete_store(store_id: int):
    with db() as connection:
        require_row(connection, "stores", store_id)
        connection.execute("DELETE FROM stores WHERE id = ?", (store_id,))


@app.get("/shelves")
def list_shelves(store_id: int):
    with db() as connection:
        require_row(connection, "stores", store_id)
        return [dict(row) for row in connection.execute(
            "SELECT * FROM shelves WHERE store_id = ? ORDER BY name, id", (store_id,)
        )]


@app.post("/shelves", status_code=201)
def create_shelf(shelf: ShelfInput):
    with db() as connection:
        require_row(connection, "stores", shelf.store_id)
        cursor = connection.execute("INSERT INTO shelves (store_id, name) VALUES (?, ?)", (shelf.store_id, shelf.name))
        return dict(require_row(connection, "shelves", cursor.lastrowid))


@app.delete("/shelves/{shelf_id}", status_code=204)
def delete_shelf(shelf_id: int):
    with db() as connection:
        require_row(connection, "shelves", shelf_id)
        connection.execute("DELETE FROM shelves WHERE id = ?", (shelf_id,))


@app.get("/audits")
def list_audits(shelf_id: int):
    with db() as connection:
        require_row(connection, "shelves", shelf_id)
        rows = connection.execute(
            "SELECT * FROM audits WHERE shelf_id = ? ORDER BY id DESC", (shelf_id,)
        ).fetchall()
        return [{**dict(row), "counts": json.loads(row["counts"])} for row in rows]


def validate_image(image):
    try:
        header, data = image.split(",", 1)
        mime = header.removeprefix("data:").removesuffix(";base64")
        if header != f"data:{mime};base64" or mime not in ("image/jpeg", "image/png", "image/webp"):
            raise ValueError()
        raw = base64.b64decode(data, validate=True)
        if not raw or len(raw) > 5_000_000:
            raise ValueError()
        signatures = {
            "image/jpeg": raw.startswith(b"\xff\xd8\xff"),
            "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/webp": raw.startswith(b"RIFF") and raw[8:12] == b"WEBP",
        }
        if not signatures[mime]:
            raise ValueError()
    except (ValueError, binascii.Error):
        raise HTTPException(422, "Provide a JPEG, PNG, or WebP image under 5 MB") from None


@app.post("/audits", status_code=201)
def create_audit(audit: AuditInput):
    with db() as connection:
        require_row(connection, "shelves", audit.shelf_id)
    validate_image(audit.image)
    if not os.environ.get("OPENAI_API_KEY"):
        raise HTTPException(503, "Set OPENAI_API_KEY to analyze shelf images")
    model = os.environ.get("OPENAI_VISION_MODEL", "gpt-4o-mini")
    try:
        response = OpenAI().chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": (
                    'Count only individually visible product units in the shelf image. '
                    'Do not infer hidden stock. Return JSON: {"products": '
                    '[{"product": "name", "count": 1}]}. Use an empty list if none are visible.'
                )},
                {"role": "user", "content": [
                    {"type": "text", "text": "Identify and count visible products."},
                    {"type": "image_url", "image_url": {"url": audit.image}},
                ]},
            ],
        )
        result = VisionResult.model_validate_json(response.choices[0].message.content or "")
    except (ValidationError, ValueError, IndexError):
        raise HTTPException(502, "Vision service returned an invalid result") from None
    except Exception:
        logging.exception("Vision service request failed")
        raise HTTPException(502, "Vision service request failed") from None

    created_at = datetime.now(timezone.utc).isoformat()
    counts = [product.model_dump() for product in result.products]
    with db() as connection:
        require_row(connection, "shelves", audit.shelf_id)
        cursor = connection.execute(
            "INSERT INTO audits (shelf_id, created_at, counts) VALUES (?, ?, ?)",
            (audit.shelf_id, created_at, json.dumps(counts)),
        )
        audit_id = cursor.lastrowid
    if os.environ.get("MLFLOW_TRACKING_URI"):
        try:
            import mlflow

            mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
            mlflow.set_experiment("shelf-pulse")
            with mlflow.start_run():
                mlflow.log_param("vision_model", model)
                mlflow.log_metric("visible_units", sum(item["count"] for item in counts))
                mlflow.log_metric("product_types", len(counts))
        except Exception:
            logging.exception("MLflow tracking failed")
    return {"id": audit_id, "shelf_id": audit.shelf_id, "created_at": created_at, "counts": counts}
