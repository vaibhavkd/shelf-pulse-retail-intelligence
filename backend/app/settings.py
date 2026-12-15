from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    api_title: str = "Retail Shelf Intelligence API"
    detector_mode: str = Field(default="fake", alias="DETECTOR_MODE")
    tfs_host: str = Field(default="tfserving", alias="TFS_HOST")
    tfs_port: int = Field(default=8501, alias="TFS_PORT")
    model_name: str = Field(default="ssd_mobilenet_v2", alias="MODEL_NAME")
    yolo_model: str = Field(default="yolov8n.pt", alias="YOLO_MODEL")
    yolo_confidence: float = Field(default=0.25, alias="YOLO_CONFIDENCE")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY", repr=False)
    openai_model: str = Field(default="gpt-4o", alias="OPENAI_MODEL")
    mlflow_enabled: bool = Field(default=False, alias="MLFLOW_ENABLED")
    mlflow_tracking_uri: str = Field(default="http://mlflow:5000", alias="MLFLOW_TRACKING_URI")
    mlflow_experiment: str = Field(default="shelf-pulse-openai", alias="MLFLOW_EXPERIMENT_NAME")
    mlflow_log_images: bool = Field(default=True, alias="MLFLOW_LOG_IMAGES")
    mlflow_log_content: bool = Field(default=True, alias="MLFLOW_LOG_CONTENT")
    session_cookie_secure: bool = Field(default=False, alias="SESSION_COOKIE_SECURE")
    postgres_dsn: str = Field(
        default="postgresql://postgres:postgres@postgres:5432/retail_intel",
        alias="POSTGRES_DSN",
    )
    allowed_origins: str = Field(
        default="http://localhost:3001,http://127.0.0.1:3001",
        alias="ALLOWED_ORIGINS",
    )

    class Config:
        populate_by_name = True


settings = Settings()


def get_allowed_origins() -> list[str]:
    return [origin.strip() for origin in settings.allowed_origins.split(",") if origin.strip()]
