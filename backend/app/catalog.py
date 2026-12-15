"""Workspace catalog validation, persistence, and hypothetical shelf capacity."""

import math
from copy import deepcopy
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from psycopg.types.json import Jsonb

from app.db import _connect_with_retry
from app.sample_catalog import SAMPLE_STORES, shelf_estimate

CatalogText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Dimension = Annotated[float, Field(ge=0.001, le=10000, allow_inf_nan=False)]


def _invalid_text(value: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value)


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_control_characters(cls, value: Any) -> Any:
        if isinstance(value, str) and _invalid_text(value):
            raise ValueError("Control characters are not allowed")
        return value


class CatalogLevel(CatalogModel):
    name: CatalogText
    width_in: Dimension
    depth_in: Dimension
    footprint_sq_in: Dimension

    @field_validator("width_in", "depth_in", "footprint_sq_in", mode="before")
    @classmethod
    def numeric_dimensions(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Dimensions must be finite numbers")
        try:
            if not math.isfinite(value):
                raise ValueError("Dimensions must be finite numbers")
        except OverflowError as exc:
            raise ValueError("Dimensions must be finite numbers") from exc
        return value


class CatalogShelf(CatalogModel):
    id: CatalogText
    name: CatalogText
    expected_items: list[CatalogText] = Field(max_length=100)
    levels: list[CatalogLevel] = Field(max_length=50)
    # Existing clients may submit the computed GET field; it is never trusted or saved.
    estimate: Any = Field(default=None, exclude=True)

    @field_validator("expected_items")
    @classmethod
    def valid_items(cls, items: list[str]) -> list[str]:
        if any(_invalid_text(item) for item in items):
            raise ValueError("Control characters are not allowed")
        return items

    @model_validator(mode="after")
    def unique_levels(self):
        names = [level.name.casefold() for level in self.levels]
        if len(set(names)) != len(names):
            raise ValueError("Level names must be unique within a shelf")
        return self


class CatalogStore(CatalogModel):
    id: CatalogText
    name: CatalogText
    shelves: list[CatalogShelf] = Field(max_length=100)

    @model_validator(mode="after")
    def unique_shelves(self):
        ids = [shelf.id for shelf in self.shelves]
        if len(set(ids)) != len(ids):
            raise ValueError("Shelf IDs must be unique within a store")
        return self


class CatalogUpdate(CatalogModel):
    version: int = Field(strict=True, ge=1, le=9223372036854775806)
    stores: list[CatalogStore] = Field(max_length=100)

    @model_validator(mode="after")
    def validate_catalog(self):
        ids = [store.id for store in self.stores]
        if len(set(ids)) != len(ids):
            raise ValueError("Store IDs must be unique within a workspace")
        shelves = [shelf for store in self.stores for shelf in store.shelves]
        if len(shelves) > 5000 or sum(len(s.levels) for s in shelves) > 20000 or sum(len(s.expected_items) for s in shelves) > 20000:
            raise ValueError("Catalog exceeds the total shelf, level, or expected item limit")
        return self


class EstimatedLevel(CatalogLevel):
    area_sq_ft: float
    estimated_capacity: int
    reasoning: str


class ShelfEstimate(CatalogModel):
    source: str
    levels: list[EstimatedLevel]
    total_area_sq_ft: float
    estimated_capacity: int
    reasoning: str


class CatalogShelfResponse(CatalogModel):
    id: CatalogText
    name: CatalogText
    expected_items: list[CatalogText]
    levels: list[CatalogLevel]
    estimate: ShelfEstimate


class CatalogStoreResponse(CatalogModel):
    id: CatalogText
    name: CatalogText
    shelves: list[CatalogShelfResponse]


class CatalogResponse(CatalogModel):
    version: int
    stores: list[CatalogStoreResponse]


def _seed_catalog(conn, workspace_id: UUID) -> None:
    conn.execute("""INSERT INTO sp_workspace_catalogs (workspace_id, version, stores)
        VALUES (%s, 1, %s) ON CONFLICT (workspace_id) DO NOTHING""",
        (workspace_id, Jsonb(deepcopy(SAMPLE_STORES))))


def _response(version: int, stores: list[dict]) -> dict:
    # These are fresh database values; no estimate is ever stored as catalog input.
    for store in stores:
        for shelf in store["shelves"]:
            shelf["estimate"] = shelf_estimate(shelf)
    return {"version": version, "stores": stores}


def get_catalog(workspace_id: UUID) -> dict:
    with _connect_with_retry() as conn, conn.transaction():
        _seed_catalog(conn, workspace_id)
        row = conn.execute("SELECT version, stores FROM sp_workspace_catalogs WHERE workspace_id=%s", (workspace_id,)).fetchone()
    return _response(row[0], row[1])


def update_catalog(workspace_id: UUID, data: CatalogUpdate) -> dict | None:
    stores = [store.model_dump() for store in data.stores]
    with _connect_with_retry() as conn, conn.transaction():
        _seed_catalog(conn, workspace_id)
        row = conn.execute("""UPDATE sp_workspace_catalogs SET stores=%s, version=version+1
            WHERE workspace_id=%s AND version=%s RETURNING version, stores""",
            (Jsonb(stores), workspace_id, data.version)).fetchone()
    return _response(row[0], row[1]) if row else None


def catalog_shelf_estimate(workspace_id: UUID, store_id: str, shelf_id: str) -> dict | None:
    catalog = get_catalog(workspace_id)
    return next((shelf["estimate"] for store in catalog["stores"] if store["id"] == store_id
                 for shelf in store["shelves"] if shelf["id"] == shelf_id), None)