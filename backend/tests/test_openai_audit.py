import base64
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
pytest.importorskip("fastapi")
pytest.importorskip("openai")
pytest.importorskip("pydantic_settings")
httpx = pytest.importorskip("httpx")

from fastapi.testclient import TestClient
from openai import APIConnectionError, OpenAI
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main, openai_vision, observability
from app.detector import DetectorService
from app.openai_vision import ExpectedAssessment, VisibleItem, VisionAnalysis


@pytest.fixture
def authenticated(monkeypatch):
    user_id = uuid4()
    main.app.dependency_overrides[main.current_user] = lambda: {"id": user_id}
    monkeypatch.setattr(main, "membership", lambda *args: {"role": "analyst", "team_id": None})
    yield
    main.app.dependency_overrides.clear()


@pytest.fixture
def image_bytes():
    image = BytesIO()
    Image.new("RGB", (4, 4), "red").save(image, format="PNG")
    return image.getvalue()


@pytest.fixture
def analysis():
    return VisionAnalysis(
        items=[VisibleItem(object_class="water bottle", count=3, evidence="Visible bottles")],
        expected_assessments=[ExpectedAssessment(item="cola", status="uncertain", evidence="Label unreadable")],
        notes="Counts are approximate.",
    )


def test_vision_sends_image_and_requests_structured_output(monkeypatch, image_bytes, analysis):
    captured = {}

    def parse(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(status="completed", output_parsed=analysis)

    monkeypatch.setattr(openai_vision.settings, "openai_api_key", "test-key")
    monkeypatch.setattr(openai_vision, "OpenAI", lambda **kwargs: SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    assert openai_vision.analyze_image(image_bytes, ["cola"]) == analysis
    contents = captured["input"][1]["content"]
    assert base64.b64decode(contents[1]["image_url"].split(",", 1)[1]) == image_bytes
    assert captured["text_format"] is VisionAnalysis
    assert captured["store"] is False


def test_invalid_image_and_incomplete_response(monkeypatch, image_bytes):
    monkeypatch.setattr(openai_vision.settings, "openai_api_key", "test-key")
    with pytest.raises(ValueError, match="valid supported image"):
        openai_vision.analyze_image(b"not an image", [])
    monkeypatch.setattr(openai_vision, "OpenAI", lambda **kwargs: SimpleNamespace(
        responses=SimpleNamespace(parse=lambda **kwargs: SimpleNamespace(status="incomplete", output_parsed=None))))
    with pytest.raises(RuntimeError, match="complete analysis"):
        openai_vision.analyze_image(image_bytes, [])


def test_real_sdk_serializes_and_parses_response(monkeypatch, image_bytes, analysis):
    import json

    events = []
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    monkeypatch.setattr(observability.settings, "mlflow_log_content", True)
    monkeypatch.setattr(observability.settings, "mlflow_log_images", True)
    monkeypatch.setattr(observability, "_enqueue", events.append)
    def handle(request):
        body = json.loads(request.content)
        assert body["text"]["format"]["type"] == "json_schema"
        assert body["input"][1]["content"][1]["image_url"].startswith("data:image/png;base64,")
        return httpx.Response(200, json={
            "id": "resp_test", "object": "response", "created_at": 0, "status": "completed",
            "model": "gpt-4o", "output": [{"id": "msg_test", "type": "message", "role": "assistant",
                "status": "completed", "content": [{"type": "output_text", "text": analysis.model_dump_json(), "annotations": []}]}],
        })

    monkeypatch.setattr(openai_vision.settings, "openai_api_key", "test-key")
    client = OpenAI(api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(openai_vision, "OpenAI", lambda **kwargs: client)
    assert openai_vision.analyze_image(image_bytes, ["cola"]) == analysis
    assert events[0].image == image_bytes
    request = json.loads(events[0].request_json)
    assert "cola" in request["input"][1]["content"][0]["text"]
    assert request["input"][0]["role"] == "system"
    assert request["input"][1]["content"][1]["image_url"] == "See input/shelf_image artifact"
    assert json.loads(events[0].response_json)["id"] == "resp_test"
    assert json.loads(events[0].parsed_output_json) == analysis.model_dump()


def test_audit_uses_estimates_not_expected_classes(monkeypatch, image_bytes, analysis, authenticated):
    saved = []
    from app.sample_catalog import sample_estimate
    monkeypatch.setattr(main, "catalog_shelf_estimate", lambda *args: sample_estimate("store-001", "shelf-a1"))
    monkeypatch.setattr(main.settings, "detector_mode", "openai")
    monkeypatch.setattr(main.settings, "openai_api_key", "test-key")
    monkeypatch.setattr(main, "analyze_image", lambda data, expected, metadata: analysis)
    monkeypatch.setattr(main, "save_scoped_audit", lambda workspace, user, team, result: saved.append(result))
    client = TestClient(main.app)
    response = client.post("/api/v1/retail/audit", data={"workspace_id": str(uuid4()), "store_id": "store-001", "shelf_id": "shelf-a1", "expected_classes": "cola,juice", "use_sample_shelf": "true"}, files={"file": ("shelf.png", image_bytes, "image/png")})
    assert response.status_code == 200
    result = response.json()
    assert result["counts_by_class"] == [{"object_class": "water bottle", "count": 3}]
    assert result["total_detections"] == 3
    assert result["sample_shelf_estimate"]["estimated_capacity"] == 86
    assert result["inventory_projection"]["estimated_total"] == 9
    assert saved[0]["sample_shelf_estimate"] == result["sample_shelf_estimate"]
    assert result["expected_assessments"][1]["status"] == "uncertain"
    assert result["missing_classes"] == []
    assert result["simulated"] is False and saved[0]["run_id"] == result["run_id"]


def test_missing_key_and_provider_failure_do_not_fallback(monkeypatch, image_bytes, authenticated):
    monkeypatch.setattr(main.settings, "detector_mode", "openai")
    monkeypatch.setattr(main.settings, "openai_api_key", "")
    client = TestClient(main.app)
    args = {"data": {"workspace_id": str(uuid4()), "store_id": "s", "shelf_id": "a"}, "files": {"file": ("shelf.png", image_bytes, "image/png")}}
    assert client.post("/api/v1/retail/audit", **args).status_code == 503
    monkeypatch.setattr(main.settings, "openai_api_key", "test-key")
    def fail(*args):
        raise APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))
    monkeypatch.setattr(main, "analyze_image", fail)
    assert client.post("/api/v1/retail/audit", **args).status_code == 502


def test_yolo_failure_never_falls_back_to_fake(monkeypatch):
    monkeypatch.setattr(main.settings, "detector_mode", "yolo")
    detector = DetectorService()
    def fail(image):
        raise RuntimeError("detector unavailable")
    monkeypatch.setattr(detector, "_predict_with_yolo", fail)
    with pytest.raises(RuntimeError, match="detector unavailable"):
        detector.list_predictions(b"image", 0.5)