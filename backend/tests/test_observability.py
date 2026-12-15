import json
from types import SimpleNamespace
from pathlib import Path
import sys

import pytest
pytest.importorskip("pydantic_settings")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import observability


def test_usage_and_image_privacy(monkeypatch):
    events = []
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    monkeypatch.setattr(observability.settings, "mlflow_log_images", False)
    monkeypatch.setattr(observability, "_enqueue", events.append)
    usage = SimpleNamespace(input_tokens=42, output_tokens=7, total_tokens=49,
                            input_tokens_details=SimpleNamespace(cached_tokens=4),
                            output_tokens_details=SimpleNamespace(reasoning_tokens=2))
    response = SimpleNamespace(status="completed", output_parsed=object(), usage=usage, model="model-1")
    assert observability.observe_openai("audit", lambda: response, image=b"private", image_extension="png",
                                         metadata={"workspace_id": "w"}, image_metrics={"image_count": 1}) is response
    event = events[0]
    assert event.image is None and event.image_extension is None
    assert event.metrics == {"input_tokens": 42, "output_tokens": 7, "total_tokens": 49,
                             "cached_input_tokens": 4, "reasoning_tokens": 2, "image_count": 1}
    assert event.model == "model-1" and event.outcome == "success" and event.duration_ms >= 0
    monkeypatch.setattr(observability.settings, "mlflow_log_images", True)
    observability.observe_openai("audit", lambda: response, image=b"private", image_extension="png")
    assert events[1].image == b"private" and events[1].image_extension == "png"


def test_errors_and_incomplete_responses(monkeypatch):
    events = []
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    monkeypatch.setattr(observability, "_enqueue", events.append)
    def fail():
        raise ValueError("sensitive message")
    with pytest.raises(ValueError, match="sensitive message"):
        observability.observe_openai("audit", fail)
    assert events[0].error_type == "ValueError" and events[0].outcome == "failure"
    assert "sensitive message" not in repr(events[0])
    observability.observe_openai("audit", lambda: SimpleNamespace(status="incomplete", output_parsed=None))
    assert events[1].error_type == "IncompleteOrRefusedResponse"


def test_logging_failure_does_not_change_success_or_provider_error(monkeypatch):
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    def broken(event):
        raise RuntimeError("logging failed")
    monkeypatch.setattr(observability, "_enqueue", broken)
    response = SimpleNamespace(status="completed", output_parsed=object())
    assert observability.observe_openai("audit", lambda: response) is response
    def fail():
        raise ValueError("provider failure")
    with pytest.raises(ValueError, match="provider failure"):
        observability.observe_openai("audit", fail)


def test_content_snapshots_and_opt_out(monkeypatch):
    events = []
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    monkeypatch.setattr(observability.settings, "mlflow_log_content", True)
    monkeypatch.setattr(observability, "_enqueue", events.append)
    request = {"input": [{"role": "user", "content": [
        {"type": "input_text", "text": "private prompt"},
        {"type": "input_image", "image_url": "data:image/png;base64,c2VjcmV0"}]}]}
    from pydantic import BaseModel
    class Output(BaseModel):
        answer: str
    class Response(BaseModel):
        status: str
        output_parsed: Output
        output: list[str]
    response = Response(status="completed", output_parsed=Output(answer="private output"), output=["raw output"])
    observability.observe_openai("audit", lambda: response, request=request)
    event = events[0]
    assert json.loads(event.request_json)["input"][0]["content"][0]["text"] == "private prompt"
    assert "c2VjcmV0" not in event.request_json
    assert json.loads(event.response_json)["output"] == ["raw output"]
    assert json.loads(event.parsed_output_json) == {"answer": "private output"}
    monkeypatch.setattr(observability.settings, "mlflow_log_content", False)
    observability.observe_openai("audit", lambda: response, request=request)
    assert events[1].request_json is events[1].response_json is events[1].parsed_output_json is None


def test_failed_call_still_captures_prompt(monkeypatch):
    events = []
    monkeypatch.setattr(observability.settings, "mlflow_enabled", True)
    monkeypatch.setattr(observability.settings, "mlflow_log_content", True)
    monkeypatch.setattr(observability, "_enqueue", events.append)
    def fail():
        raise ValueError("secret exception")
    with pytest.raises(ValueError):
        observability.observe_openai("audit", fail, request={"input": "prompt"})
    assert json.loads(events[0].request_json) == {"input": "prompt"}
    assert events[0].response_json is None
    assert "secret exception" not in repr(events[0])