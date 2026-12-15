from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from openai import OpenAIError

from counter.domain.models import Box, Prediction
from app.catalog import CatalogResponse, CatalogUpdate, catalog_shelf_estimate, get_catalog, update_catalog
from app.db import init_db
from app.detector import DetectorService
from app.inventory_estimate import project_inventory
from app.openai_vision import analyze_image
from app.platform import current_user, membership, router as platform_router, save_scoped_audit
from app.sample_catalog import sample_stores
from app.schemas import (
    CountResponseModel,
    ObjectCountModel,
    PredictionModel,
    PredictionResponseModel,
    RetailAuditResponseModel,
)
from app.settings import get_allowed_origins, settings

app = FastAPI(title=settings.api_title, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(platform_router)


@app.middleware("http")
async def validate_mutation_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in get_allowed_origins():
        return JSONResponse(status_code=403, content={"detail": "Origin not allowed."})
    return await call_next(request)


def _validate_threshold(threshold: float) -> None:
    if threshold < 0 or threshold > 1:
        raise HTTPException(status_code=400, detail="threshold must be between 0 and 1")


def _synthetic_predictions_from_expected(expected: list[str], threshold: float) -> list[Prediction]:
    # In fake mode, create deterministic pseudo detections so demo audits can reflect retail classes.
    predictions: list[Prediction] = []
    if not expected:
        return [
            Prediction(
                class_name="cat",
                score=max(threshold, 0.9),
                box=Box(xmin=0.1, ymin=0.1, xmax=0.4, ymax=0.4),
            )
        ]

    for idx, class_name in enumerate(expected):
        row = idx // 3
        col = idx % 3
        xmin = 0.05 + (col * 0.3)
        ymin = 0.05 + (row * 0.22)
        xmax = min(xmin + 0.22, 0.98)
        ymax = min(ymin + 0.18, 0.98)
        predictions.append(
            Prediction(
                class_name=class_name,
                score=max(threshold, 0.9),
                box=Box(xmin=xmin, ymin=ymin, xmax=xmax, ymax=ymax),
            )
        )
    return predictions


@app.on_event("startup")
def startup_event() -> None:
    init_db()


@app.get("/health")
def health() -> dict[str, str | bool]:
    return {"status": "ok", "detector_mode": settings.detector_mode, "model": settings.openai_model if settings.detector_mode.lower() == "openai" else "", "mlflow_image_logging": settings.mlflow_enabled and settings.mlflow_log_images, "mlflow_content_logging": settings.mlflow_enabled and settings.mlflow_log_content}


@app.get("/api/v1/retail/sample-catalog")
def retail_sample_catalog(user: dict = Depends(current_user)):
    """Return shared, fictional stores and shelves, not workspace master data."""
    return sample_stores()


@app.get("/api/v1/workspaces/{workspace_id}/catalog", response_model=CatalogResponse)
def workspace_catalog(workspace_id: UUID, user: dict = Depends(current_user)):
    membership(workspace_id, user)
    return get_catalog(workspace_id)


@app.put("/api/v1/workspaces/{workspace_id}/catalog", response_model=CatalogResponse)
def replace_workspace_catalog(workspace_id: UUID, data: CatalogUpdate, user: dict = Depends(current_user)):
    membership(workspace_id, user, ("admin", "manager"))
    result = update_catalog(workspace_id, data)
    if result is None:
        raise HTTPException(status_code=409, detail="Catalog version conflict; reload and retry.")
    return result


@app.post("/api/v1/inference/object-count", response_model=CountResponseModel)
async def object_count(
    file: UploadFile = File(...),
    threshold: float = Form(0.5),
    user: dict = Depends(current_user),
):
    _validate_threshold(threshold)
    if settings.detector_mode.lower() == "openai":
        raise HTTPException(status_code=400, detail="OpenAI estimates do not provide bounding boxes. Use the retail audit endpoint.")
    image_bytes = await file.read()
    detector_service = DetectorService()
    current_counts = detector_service.count_predictions(image_bytes, threshold)
    current_objects = [ObjectCountModel(**asdict(item)) for item in current_counts]
    return CountResponseModel(current_objects=current_objects, total_objects=current_objects)


@app.post("/api/v1/inference/predictions", response_model=PredictionResponseModel)
async def predictions(
    file: UploadFile = File(...),
    threshold: float = Form(0.5),
    user: dict = Depends(current_user),
):
    _validate_threshold(threshold)
    if settings.detector_mode.lower() == "openai":
        raise HTTPException(status_code=400, detail="OpenAI estimates do not provide bounding boxes. Use the retail audit endpoint.")
    image_bytes = await file.read()
    detector_service = DetectorService()
    items = detector_service.list_predictions(image_bytes, threshold)
    prediction_models = [PredictionModel(**asdict(item)) for item in items]
    return PredictionResponseModel(count=len(prediction_models), predictions=prediction_models)


@app.post("/api/v1/retail/audit", response_model=RetailAuditResponseModel)
async def retail_audit(
    file: UploadFile = File(...),
    store_id: str = Form(...),
    shelf_id: str = Form(...),
    workspace_id: UUID = Form(...),
    expected_classes: str = Form(""),
    use_sample_shelf: bool = Form(False),
    threshold: float = Form(0.5),
    user: dict = Depends(current_user),
):
    member = await run_in_threadpool(membership, workspace_id, user, ("admin", "manager", "analyst"))
    _validate_threshold(threshold)
    shelf_estimate = await run_in_threadpool(catalog_shelf_estimate, workspace_id, store_id, shelf_id) if use_sample_shelf else None
    if use_sample_shelf and shelf_estimate is None:
        raise HTTPException(status_code=400, detail="Unknown workspace catalog store and shelf combination.")
    image_bytes = await file.read(10 * 1024 * 1024 + 1)
    expected = [item.strip() for item in expected_classes.split(",") if item.strip()]
    if settings.detector_mode.lower() == "openai":
        if not settings.openai_api_key:
            raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured on the backend.")
        audit_id = str(uuid4())
        metadata = {"workspace_id": str(workspace_id), "user_id": str(user["id"]), "audit_id": audit_id}
        if member["team_id"]:
            metadata["team_id"] = str(member["team_id"])
        try:
            analysis = await run_in_threadpool(analyze_image, image_bytes, expected, metadata)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OpenAIError as exc:
            raise HTTPException(status_code=502, detail="OpenAI request failed. Check the API key, model access, and quota.") from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        counts = Counter()
        for item in analysis.items:
            if item.object_class.strip() and item.count > 0:
                counts[item.object_class.strip()] += item.count
        total = sum(counts.values())
        assessments = {item.item.casefold(): item for item in analysis.expected_assessments}
        expected_results = []
        for name in expected:
            item = assessments.get(name.casefold())
            expected_results.append({"item": name, "status": item.status if item else "uncertain",
                                     "evidence": item.evidence if item else "The model did not assess this item."})
        result = RetailAuditResponseModel(
            run_id=audit_id, created_at=datetime.now(timezone.utc), store_id=store_id, shelf_id=shelf_id,
            total_detections=total,
            missing_classes=[item["item"] for item in expected_results if item["status"] == "not_identified"],
            share_of_shelf={name: round(count / total * 100, 2) for name, count in counts.items()} if total else {},
            counts_by_class=[ObjectCountModel(object_class=name, count=count) for name, count in counts.items()],
            detector_mode="openai", model=settings.openai_model, simulated=False,
            analysis_notes=analysis.notes, expected_assessments=expected_results,
            item_evidence=[{"item": item.object_class, "evidence": item.evidence} for item in analysis.items],
            sample_shelf_estimate=shelf_estimate,
            inventory_projection=project_inventory(counts, shelf_estimate),
        )
        await run_in_threadpool(save_scoped_audit, workspace_id, user["id"], member["team_id"], result.model_dump(mode="json"))
        return result
    detector_service = DetectorService()
    if settings.detector_mode.lower() == "fake":
        filtered_predictions = _synthetic_predictions_from_expected(expected, threshold)
    else:
        filtered_predictions = detector_service.list_predictions(image_bytes, threshold)

    class_counter = Counter(pred.class_name for pred in filtered_predictions)
    total_detections = sum(class_counter.values())

    if total_detections > 0:
        share_of_shelf = {
            class_name: round((count_value / total_detections) * 100, 2)
            for class_name, count_value in class_counter.items()
        }
    else:
        share_of_shelf = {}

    missing_classes = [class_name for class_name in expected if class_name not in class_counter]

    counts_by_class = [
        ObjectCountModel(object_class=class_name, count=count_value)
        for class_name, count_value in class_counter.items()
    ]

    result = RetailAuditResponseModel(
        run_id=str(uuid4()),
        created_at=datetime.now(timezone.utc),
        store_id=store_id,
        shelf_id=shelf_id,
        total_detections=total_detections,
        missing_classes=missing_classes,
        share_of_shelf=share_of_shelf,
        counts_by_class=counts_by_class,
        detector_mode=settings.detector_mode,
        simulated=settings.detector_mode.lower() == "fake",
        sample_shelf_estimate=shelf_estimate,
        inventory_projection=project_inventory(class_counter, shelf_estimate),
    )
    await run_in_threadpool(save_scoped_audit, workspace_id, user["id"], member["team_id"], result.model_dump(mode="json"))
    return result
