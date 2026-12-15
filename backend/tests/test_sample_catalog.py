from pathlib import Path
import sys
from uuid import uuid4

import pytest
pytest.importorskip("fastapi")
pytest.importorskip("pydantic_settings")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app import main
from app.sample_catalog import sample_estimate, sample_stores, shelf_estimate


def test_catalog_estimate_has_explained_per_level_calculation():
    catalog = sample_stores()
    shelf = catalog[0]["shelves"][0]
    result = shelf["estimate"]
    assert shelf["expected_items"] == ["water bottle", "cola", "juice"]
    assert [level["area_sq_ft"] for level in result["levels"]] == [4.0, 5.33, 6.0]
    assert [level["estimated_capacity"] for level in result["levels"]] == [28, 30, 28]
    assert result["total_area_sq_ft"] == 15.33
    assert result["estimated_capacity"] == 86
    assert "80%" in result["levels"][0]["reasoning"]
    assert "not a count of actual" in result["reasoning"]
    assert sample_estimate("store-002", "shelf-a1") is None
    shelf["expected_items"].append("mutation")
    assert "mutation" not in sample_stores()[0]["shelves"][0]["expected_items"]


def test_sample_audit_saves_snapshot_without_changing_visible_counts(monkeypatch):
    user_id = uuid4()
    workspace_id = uuid4()
    main.app.dependency_overrides[main.current_user] = lambda: {"id": user_id}
    monkeypatch.setattr(main, "membership", lambda *args: {"role": "analyst", "team_id": None})
    monkeypatch.setattr(main.settings, "detector_mode", "fake")
    monkeypatch.setattr(main, "catalog_shelf_estimate", lambda workspace, store, shelf:
                        shelf_estimate(sample_stores()[0]["shelves"][0])
                        if store == "store-001" and shelf == "shelf-a1" else None)
    saved = []
    monkeypatch.setattr(main, "save_scoped_audit", lambda workspace, user, team, result: saved.append(result))
    try:
        client = TestClient(main.app)
        assert client.get("/api/v1/retail/sample-catalog").json()[0]["id"] == "store-001"
        data = {"workspace_id": str(workspace_id), "store_id": "store-001", "shelf_id": "shelf-a1",
                "expected_classes": "cola,water bottle", "use_sample_shelf": "true"}
        response = client.post("/api/v1/retail/audit", data=data, files={"file": ("shelf.png", b"demo", "image/png")})
        assert response.status_code == 200
        result = response.json()
        assert result["total_detections"] == 2
        assert result["sample_shelf_estimate"]["estimated_capacity"] == 86
        assert result["sample_shelf_estimate"]["source"] == "catalog"
        assert saved[0]["sample_shelf_estimate"] == result["sample_shelf_estimate"]
        assert result["inventory_projection"]["estimated_total"] == 6
        assert saved[0]["inventory_projection"] == result["inventory_projection"]
        data["shelf_id"] = "shelf-c1"
        assert client.post("/api/v1/retail/audit", data=data, files={"file": ("shelf.png", b"demo", "image/png")}).status_code == 400
        data["use_sample_shelf"] = "false"
        assert client.post("/api/v1/retail/audit", data=data, files={"file": ("shelf.png", b"demo", "image/png")}).json()["sample_shelf_estimate"] is None
    finally:
        main.app.dependency_overrides.clear()
