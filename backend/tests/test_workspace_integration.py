"""Integration tests use only a disposable database named shelf_test_*.

Set TEST_POSTGRES_DSN to an empty, disposable PostgreSQL database to run these.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
pytest.importorskip("fastapi")
pytest.importorskip("openai")
pytest.importorskip("pydantic_settings")
pytest.importorskip("httpx")
import psycopg
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main, platform
from app.db import init_db
from app.openai_vision import VisionAnalysis, VisibleItem


@pytest.fixture
def clients(monkeypatch):
    dsn = os.environ.get("TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Set TEST_POSTGRES_DSN to a disposable shelf_test_* database")
    if not psycopg.conninfo.conninfo_to_dict(dsn).get("dbname", "").startswith("shelf_test_"):
        pytest.fail("Integration tests require a database named shelf_test_*")
    monkeypatch.setattr(main.settings, "postgres_dsn", dsn)
    monkeypatch.setattr(main.settings, "detector_mode", "openai")
    monkeypatch.setattr(main.settings, "openai_api_key", "test-key")
    monkeypatch.setattr(main, "analyze_image", lambda *args: VisionAnalysis(
        items=[VisibleItem(object_class="bottle", count=3, evidence="visible")], expected_assessments=[], notes="Estimated"))
    init_db()
    return TestClient(main.app), TestClient(main.app), TestClient(main.app)


def test_workspace_identity_history_and_permissions(clients, monkeypatch):
    admin, viewer, analyst = clients
    assert admin.get("/api/v1/auth/status").json()["setup_required"] is True
    assert admin.get("/api/v1/workspaces").status_code == 401
    assert admin.post("/api/v1/auth/bootstrap", json={"email": "admin@example.test", "password": "long-password", "name": "Admin", "workspace": "First"}).status_code == 200
    assert admin.post("/api/v1/auth/bootstrap", json={"email": "second@example.test", "password": "long-password", "name": "Other", "workspace": "Other"}).status_code == 403
    first = admin.get("/api/v1/workspaces").json()[0]["id"]
    base = f"/api/v1/workspaces/{first}"
    team = admin.post(f"{base}/teams", json={"name": "North"}).json()["id"]
    for role, client in [("viewer", viewer), ("analyst", analyst)]:
        response = admin.post(f"{base}/members", json={"email": f"{role}@example.test", "password": "long-password", "name": role, "role": role, "team_id": team})
        assert response.status_code == 200, response.text
        assert client.post("/api/v1/auth/login", json={"email": f"{role}@example.test", "password": "long-password"}).status_code == 200
    assert viewer.post(f"{base}/teams", json={"name": "Forbidden"}).status_code == 403
    assert viewer.get(f"{base}/members").status_code == 403
    upload = {"data": {"workspace_id": first, "store_id": "A", "shelf_id": "1"}, "files": {"file": ("image.png", b"image", "image/png")}}
    assert viewer.post("/api/v1/retail/audit", **upload).status_code == 403
    result = analyst.post("/api/v1/retail/audit", **upload)
    assert result.status_code == 200, result.text
    run_id = result.json()["run_id"]
    history = viewer.get(f"{base}/audits").json()
    assert len(history) == 1 and history[0]["user_name"] == "analyst" and history[0]["team_name"] == "North"
    assert len(analyst.get(f"{base}/audits?mine=true").json()) == 1
    assert len(admin.get(f"{base}/audits?mine=true").json()) == 0
    summary = admin.get(f"{base}/summary").json()
    assert summary["teams"][0]["audits"] == 1 and summary["teams"][0]["estimated_items"] == 3
    second = admin.post("/api/v1/workspaces", json={"name": "Second"}).json()["id"]
    assert viewer.get(f"/api/v1/workspaces/{second}/audits").status_code == 403
    assert admin.get(f"/api/v1/workspaces/{second}/audits").json() == []
    assert viewer.post(f"{base}/audits/{run_id}/recommendations").status_code == 403
    mock_response = SimpleNamespace(status="completed", output_parsed=platform.Recommendations(summary="Review", actions=["Check label"], limitations=["Estimated"]))
    monkeypatch.setattr(platform, "OpenAI", lambda **kwargs: SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: mock_response)))
    assert analyst.post(f"{base}/audits/{run_id}/recommendations").status_code == 200
    assert viewer.get(f"{base}/audits").json()[0]["insight"]["actions"] == ["Check label"]
    assert viewer.post(f"{base}/insights").status_code == 403
    assert analyst.post(f"{base}/insights").json()["audit_count"] == 1
    assert viewer.get(f"{base}/insights").json()["actions"] == ["Check label"]
    assert viewer.get(f"/api/v1/workspaces/{second}/insights").status_code == 403
    assert admin.post("/api/v1/auth/logout").status_code == 200
    assert admin.get("/api/v1/me").status_code == 401
    assert viewer.post("/api/v1/auth/logout", headers={"origin": "https://evil.example"}).status_code == 403


def test_catalog_postgres_isolation_concurrency_and_audit_snapshot(clients, monkeypatch):
    # Separate identities keep this test independent of bootstrap and other test data.
    workspace, other_workspace = uuid4(), uuid4()
    users = {role: uuid4() for role in ("admin", "manager", "analyst", "viewer", "outsider")}
    with psycopg.connect(os.environ["TEST_POSTGRES_DSN"], autocommit=True) as conn:
        for wid in (workspace, other_workspace):
            conn.execute("INSERT INTO sp_workspaces(id,name) VALUES (%s,%s)", (wid, str(wid)))
        for role, uid in users.items():
            conn.execute("INSERT INTO sp_users(id,email,name,password_hash) VALUES (%s,%s,%s,%s)",
                         (uid, f"{uid}@example.test", role, "unused"))
            wid = other_workspace if role == "outsider" else workspace
            conn.execute("INSERT INTO sp_memberships(workspace_id,user_id,role) VALUES (%s,%s,%s)",
                         (wid, uid, "admin" if role == "outsider" else role))
            conn.execute("INSERT INTO sp_sessions(token_hash,user_id,expires_at) VALUES (%s,%s,now()+interval '1 hour')",
                         (platform.token_hash(str(uid)), uid))
    sessions = {role: TestClient(main.app, cookies={platform.COOKIE: str(uid)}) for role, uid in users.items()}
    admin, manager, analyst, viewer, outsider = (sessions[r] for r in ("admin", "manager", "analyst", "viewer", "outsider"))
    path = f"/api/v1/workspaces/{workspace}/catalog"
    other_path = f"/api/v1/workspaces/{other_workspace}/catalog"

    # Concurrent first access seeds exactly once, with a consistent initial version.
    with ThreadPoolExecutor(max_workers=8) as pool:
        initial = list(pool.map(lambda _: admin.get(path), range(8)))
    assert all(r.status_code == 200 and r.json() == initial[0].json() for r in initial)
    original = initial[0].json()
    assert original["version"] == 1 and len(original["stores"]) == 2
    assert viewer.get(path).json() == original
    assert analyst.get(path).json() == original
    assert outsider.get(path).status_code == 403
    assert admin.get(other_path).status_code == 403
    assert TestClient(main.app).get(path).status_code == 401
    assert viewer.put(path, json=original).status_code == 403
    assert analyst.put(path, json=original).status_code == 403

    edited = deepcopy(original)
    shelf = edited["stores"][0]["shelves"][0]
    shelf["expected_items"] = ["new product"]
    shelf["levels"][0]["width_in"] = 24
    shelf["estimate"]["estimated_capacity"] = 9999
    first = manager.put(path, json=edited)
    assert first.status_code == 200, first.text
    current = first.json()
    assert current["version"] == 2
    assert current["stores"][0]["shelves"][0]["estimate"]["estimated_capacity"] == 72
    assert current["stores"][0]["shelves"][0]["estimate"]["source"] == "catalog"
    assert admin.put(path, json=edited).status_code == 409
    assert outsider.get(other_path).json() == original

    # Both contenders use the same version; compare-and-swap permits one winner.
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: admin.put(path, json=current).status_code, range(2)))
    assert sorted(statuses) == [200, 409]
    assert admin.get(path).json()["version"] == 3

    monkeypatch.setattr(main.settings, "detector_mode", "fake")
    upload = {"data": {"workspace_id": str(workspace), "store_id": "store-001", "shelf_id": "shelf-a1",
                       "use_sample_shelf": "true", "expected_classes": "new product"},
              "files": {"file": ("image.png", b"demo", "image/png")}}
    result = analyst.post("/api/v1/retail/audit", **upload)
    assert result.status_code == 200, result.text
    snapshot = result.json()["sample_shelf_estimate"]
    assert snapshot["estimated_capacity"] == 72
    assert result.json()["total_detections"] == 1
    empty = admin.put(path, json={"version": 3, "stores": []})
    assert empty.status_code == 200 and empty.json() == {"version": 4, "stores": []}
    assert admin.get(path).json() == empty.json()  # empty is not reseeded
    assert analyst.post("/api/v1/retail/audit", **upload).status_code == 400
    history = viewer.get(f"/api/v1/workspaces/{workspace}/audits").json()
    assert history[0]["result"]["sample_shelf_estimate"] == snapshot
    upload["data"]["use_sample_shelf"] = "false"
    assert analyst.post("/api/v1/retail/audit", **upload).json()["sample_shelf_estimate"] is None
    assert outsider.get(other_path).json() == original