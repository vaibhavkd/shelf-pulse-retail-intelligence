from io import BytesIO

import numpy as np
from PIL import Image

from counter.adapters.object_detector import FakeObjectDetector, TFSObjectDetector
from counter.domain.models import Box, Prediction
from counter.domain.predictions import over_threshold, count

from app.settings import settings


class DetectorService:
    def __init__(self) -> None:
        self.mode = settings.detector_mode.lower()
        if self.mode == "tfserving":
            self.detector = TFSObjectDetector(settings.tfs_host, settings.tfs_port, settings.model_name)
        elif self.mode == "yolo":
            self.detector = None
            self._yolo_model = None
        elif self.mode == "fake":
            self.detector = FakeObjectDetector()
        else:
            raise ValueError(f"Detector mode '{self.mode}' does not support bounding-box inference")

    def _ensure_yolo_model(self):
        if self._yolo_model is not None:
            return self._yolo_model

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                "DETECTOR_MODE=yolo requires ultralytics and torch dependencies in backend image."
            ) from exc

        self._yolo_model = YOLO(settings.yolo_model)
        return self._yolo_model

    def _predict_with_yolo(self, image_bytes: bytes):
        model = self._ensure_yolo_model()
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
        np_image = np.array(image)

        results = model.predict(np_image, conf=settings.yolo_confidence, verbose=False)
        predictions: list[Prediction] = []

        for result in results:
            names = result.names or {}
            boxes = result.boxes
            if boxes is None or boxes.xyxy is None:
                continue

            xyxyn = boxes.xyxyn.cpu().numpy()
            scores = boxes.conf.cpu().numpy()
            classes = boxes.cls.cpu().numpy().astype(int)

            for idx, bbox in enumerate(xyxyn):
                class_id = classes[idx]
                class_name = names.get(class_id, str(class_id))
                score = float(scores[idx])
                predictions.append(
                    Prediction(
                        class_name=class_name,
                        score=score,
                        box=Box(
                            xmin=float(bbox[0]),
                            ymin=float(bbox[1]),
                            xmax=float(bbox[2]),
                            ymax=float(bbox[3]),
                        ),
                    )
                )

        return predictions

    def list_predictions(self, image_bytes: bytes, threshold: float):
        if self.mode == "yolo":
            predictions = self._predict_with_yolo(image_bytes)
        else:
            image = BytesIO(image_bytes)
            predictions = self.detector.predict(image)
        return list(over_threshold(predictions, threshold))

    def count_predictions(self, image_bytes: bytes, threshold: float):
        filtered = self.list_predictions(image_bytes, threshold)
        return count(filtered)
