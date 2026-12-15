from datetime import datetime
from pydantic import BaseModel


class BoxModel(BaseModel):
    xmin: float
    ymin: float
    xmax: float
    ymax: float


class PredictionModel(BaseModel):
    class_name: str
    score: float
    box: BoxModel


class ObjectCountModel(BaseModel):
    object_class: str
    count: int


class CountResponseModel(BaseModel):
    current_objects: list[ObjectCountModel]
    total_objects: list[ObjectCountModel]


class PredictionResponseModel(BaseModel):
    count: int
    predictions: list[PredictionModel]


class RetailAuditResponseModel(BaseModel):
    run_id: str
    created_at: datetime
    store_id: str
    shelf_id: str
    total_detections: int
    missing_classes: list[str]
    share_of_shelf: dict[str, float]
    counts_by_class: list[ObjectCountModel]
    detector_mode: str = "unknown"
    model: str | None = None
    simulated: bool = False
    analysis_notes: str = ""
    expected_assessments: list[dict[str, str]] = []
    item_evidence: list[dict[str, str]] = []
    sample_shelf_estimate: dict | None = None
    inventory_projection: dict | None = None


class DashboardKpiModel(BaseModel):
    total_runs: int
    avg_detections_per_run: float
    avg_oos_rate: float | None


class DashboardResponseModel(BaseModel):
    kpis: DashboardKpiModel
    top_classes: list[ObjectCountModel]
    recent_runs: list[RetailAuditResponseModel]
