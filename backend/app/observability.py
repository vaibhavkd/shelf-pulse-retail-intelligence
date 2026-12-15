"""Best-effort MLflow tracking of OpenAI requests, responses, and images."""

import json
import logging
import os
import queue
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from app.settings import settings

logger = logging.getLogger(__name__)
T = TypeVar("T")
_queue: queue.Queue = queue.Queue(maxsize=128)
_worker_lock = threading.Lock()
_worker: threading.Thread | None = None


@dataclass
class Event:
    operation: str
    model: str
    duration_ms: float
    outcome: str
    error_type: str | None
    metrics: dict[str, float]
    metadata: dict[str, str]
    image: bytes | None = None
    image_extension: str | None = None
    request_json: str | None = None
    response_json: str | None = None
    parsed_output_json: str | None = None


def _json_snapshot(value: Any) -> str:
    """Snapshot SDK/Pydantic values while keeping image data in its own artifact."""
    def convert(item: Any) -> Any:
        if hasattr(item, "model_dump"):
            return convert(item.model_dump(mode="json", warnings=False))
        if isinstance(item, dict):
            return {key: ("See input/shelf_image artifact" if key == "image_url" and
                          isinstance(val, str) and val.startswith("data:image/") else convert(val))
                    for key, val in item.items()}
        if isinstance(item, (list, tuple)):
            return [convert(val) for val in item]
        return item
    return json.dumps(convert(value), ensure_ascii=False, indent=2, default=str)


def _usage_metrics(response: Any) -> dict[str, float]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {}
    metrics = {}
    for name in ("input_tokens", "output_tokens", "total_tokens"):
        value = getattr(usage, name, None)
        if isinstance(value, (int, float)):
            metrics[name] = value
    for detail_name, field, metric in (
        ("input_tokens_details", "cached_tokens", "cached_input_tokens"),
        ("output_tokens_details", "reasoning_tokens", "reasoning_tokens"),
    ):
        value = getattr(getattr(usage, detail_name, None), field, None)
        if isinstance(value, (int, float)):
            metrics[metric] = value
    return metrics


def _write_event(event: Event) -> None:
    from mlflow import MlflowClient
    from mlflow.entities import Metric, Param, RunTag
    from mlflow.exceptions import MlflowException

    client = MlflowClient(tracking_uri=settings.mlflow_tracking_uri)
    experiment = client.get_experiment_by_name(settings.mlflow_experiment)
    if experiment is None:
        try:
            experiment_id = client.create_experiment(settings.mlflow_experiment)
        except MlflowException:
            experiment = client.get_experiment_by_name(settings.mlflow_experiment)
            if experiment is None:
                raise
            experiment_id = experiment.experiment_id
    else:
        experiment_id = experiment.experiment_id
    run = client.create_run(experiment_id, tags={"mlflow.runName": event.operation})
    run_id = run.info.run_id
    try:
        timestamp = int(time.time() * 1000)
        params = {"operation": event.operation, "model": event.model, **event.metadata}
        metrics = {"latency_ms": event.duration_ms, **event.metrics}
        tags = {"outcome": event.outcome}
        if event.error_type:
            tags["error_type"] = event.error_type
        client.log_batch(run_id, metrics=[Metric(k, float(v), timestamp, 0) for k, v in metrics.items()],
                         params=[Param(k, str(v)) for k, v in params.items()],
                         tags=[RunTag(k, v) for k, v in tags.items()])
        for path, content in (("input/request.json", event.request_json),
                              ("output/response.json", event.response_json),
                              ("output/parsed.json", event.parsed_output_json)):
            if content is not None:
                client.log_text(run_id, content, path)
        if event.image is not None and event.image_extension:
            with tempfile.TemporaryDirectory() as directory:
                path = os.path.join(directory, f"shelf_image.{event.image_extension}")
                with open(path, "wb") as image_file:
                    image_file.write(event.image)
                client.log_artifact(run_id, path, artifact_path="input")
    finally:
        client.set_terminated(run_id, status="FINISHED" if event.outcome == "success" else "FAILED")


def _consume() -> None:
    while True:
        event = _queue.get()
        try:
            _write_event(event)
        except Exception:
            # Do not log exception messages: they may contain credentials, URLs or content.
            logger.warning("MLflow event could not be recorded", exc_info=False)
        finally:
            _queue.task_done()


def _enqueue(event: Event) -> None:
    global _worker
    try:
        with _worker_lock:
            if _worker is None or not _worker.is_alive():
                _worker = threading.Thread(target=_consume, name="mlflow-events", daemon=True)
                _worker.start()
        _queue.put_nowait(event)
    except Exception:
        logger.warning("MLflow queue unavailable or full; event dropped")


def observe_openai(operation: str, call: Callable[[], T], *, metadata: dict[str, str] | None = None,
                   image: bytes | None = None, image_extension: str | None = None,
                   image_metrics: dict[str, float] | None = None,
                   request: dict[str, Any] | None = None) -> T:
    """Record one provider call; logging never changes its result or exception."""
    if not settings.mlflow_enabled:
        return call()
    started = time.perf_counter()
    response = None
    error_type = None
    try:
        response = call()
        if getattr(response, "status", None) != "completed" or getattr(response, "output_parsed", None) is None:
            error_type = "IncompleteOrRefusedResponse"
        return response
    except Exception as exc:
        error_type = type(exc).__name__
        raise
    finally:
        duration_ms = (time.perf_counter() - started) * 1000
        try:
            metrics = {**(image_metrics or {}), **_usage_metrics(response)}
            safe_metadata = dict(metadata or {})
            if getattr(response, "id", None):
                safe_metadata["provider_response_id"] = str(response.id)
            if getattr(response, "status", None):
                safe_metadata["provider_status"] = str(response.status)
            request_json = response_json = parsed_output_json = None
            if settings.mlflow_log_content:
                if request is not None:
                    request_json = _json_snapshot(request)
                if response is not None:
                    response_json = _json_snapshot(response)
                    if getattr(response, "output_parsed", None) is not None:
                        parsed_output_json = _json_snapshot(response.output_parsed)
            event = Event(operation=operation, model=str(getattr(response, "model", None) or settings.openai_model),
                          duration_ms=duration_ms,
                          outcome="failure" if error_type else "success", error_type=error_type,
                          metrics=metrics, metadata=safe_metadata,
                          image=image if settings.mlflow_log_images else None,
                          image_extension=image_extension if settings.mlflow_log_images else None,
                          request_json=request_json, response_json=response_json, parsed_output_json=parsed_output_json)
            _enqueue(event)
        except Exception:
            logger.warning("MLflow event could not be queued", exc_info=False)