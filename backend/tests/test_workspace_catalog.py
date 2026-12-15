from copy import deepcopy
from pathlib import Path
import sys
from uuid import uuid4

import pytest
pytest.importorskip("fastapi")
pytest.importorskip("pydantic_settings")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.catalog import CatalogUpdate, _response


def catalog_input():
    return {"version": 1, "stores": [{"id": "store", "name": "Store", "shelves": [{
        "id": "shelf", "name": "Shelf", "expected_items": ["Coffee"],
        "levels": [{"name": "Top", "width_in": 48, "depth_in": 12, "footprint_sq_in": 16}],
    }]}]}


def test_catalog_estimate_uses_edits_and_never_trusts_submitted_estimate():
    payload = catalog_input()
    shelf = payload["stores"][0]["shelves"][0]
    shelf["estimate"] = {"source": "forged", "estimated_capacity": 9999}
    data = CatalogUpdate.model_validate(payload)
    stores = [store.model_dump() for store in data.stores]
    assert "estimate" not in stores[0]["shelves"][0]
    estimate = _response(2, stores)["stores"][0]["shelves"][0]["estimate"]
    assert estimate["source"] == "catalog"
    assert estimate["estimated_capacity"] == 28
    assert estimate["total_area_sq_ft"] == 4
    assert "80%" in estimate["reasoning"]
    assert "not a count of actual" in estimate["reasoning"]
    assert "invented" not in estimate["reasoning"]


@pytest.mark.parametrize("value", [0, -1, 0.0001, 10001, float("nan"), float("inf"), True, "12", 10**400])
def test_reject_invalid_dimensions(value):
    payload = catalog_input()
    payload["stores"][0]["shelves"][0]["levels"][0]["width_in"] = value
    with pytest.raises(ValidationError):
        CatalogUpdate.model_validate(payload)


@pytest.mark.parametrize("mutation", [
    lambda p: p["stores"].append(deepcopy(p["stores"][0])),
    lambda p: p["stores"][0]["shelves"].append(deepcopy(p["stores"][0]["shelves"][0])),
    lambda p: p["stores"][0]["shelves"][0]["levels"].append({"name": " top ", "width_in": 1, "depth_in": 1, "footprint_sq_in": 1}),
    lambda p: p["stores"][0]["shelves"][0]["expected_items"].append("   "),
    lambda p: p["stores"][0]["shelves"][0]["expected_items"].append("x\u0000"),
    lambda p: p["stores"][0].update(name="x" * 101),
    lambda p: p["stores"][0]["shelves"][0].update(levels=[{"name": str(i), "width_in": 1, "depth_in": 1, "footprint_sq_in": 1} for i in range(51)]),
    lambda p: p["stores"][0]["shelves"][0].update(expected_items=["item"] * 101),
    lambda p: p.update(version=True),
    lambda p: p["stores"][0].update(unexpected="field"),
])
def test_reject_invalid_catalogs(mutation):
    payload = catalog_input()
    mutation(payload)
    with pytest.raises(ValidationError):
        CatalogUpdate.model_validate(payload)


def test_catalog_api_permissions_and_conflict(monkeypatch):
    workspace_id = uuid4()
    role = {"value": "viewer"}
    main.app.dependency_overrides[main.current_user] = lambda: {"id": uuid4()}

    def authorize(workspace, user, roles=None):
        from fastapi import HTTPException
        if workspace != workspace_id or (roles and role["value"] not in roles):
            raise HTTPException(403)
        return {"role": role["value"]}

    monkeypatch.setattr(main, "membership", authorize)
    monkeypatch.setattr(main, "get_catalog", lambda workspace: _response(1, deepcopy(catalog_input()["stores"])))
    monkeypatch.setattr(main, "update_catalog", lambda workspace, data: None)
    client = TestClient(main.app)
    path = f"/api/v1/workspaces/{workspace_id}/catalog"
    try:
        for member in ("viewer", "analyst", "manager", "admin"):
            role["value"] = member
            assert client.get(path).status_code == 200
            assert client.put(path, json=catalog_input()).status_code == (409 if member in ("manager", "admin") else 403)
        assert client.get(f"/api/v1/workspaces/{uuid4()}/catalog").status_code == 403
        assert client.put(path, json={**catalog_input(), "version": 0}).status_code == 422
    finally:
        main.app.dependency_overrides.clear()