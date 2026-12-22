"""Бесплатная замена Yandex Vision (классификатор moderation): open-source детектор NudeNet.

NudeNet (ONNX, модель 320n ~12 МБ, работает на CPU) находит на фото части тела с метками
вида FEMALE_BREAST_EXPOSED. Оценка "adult" = максимальная уверенность среди откровенных
меток — та же шкала 0..1, что у Vision, поэтому пороги и decide() из moderation.py
работают без изменений. "gruesome" (насилие) NudeNet не определяет — всегда 0.
"""

from __future__ import annotations

from typing import Any

from moderation import PermanentError

# Метки NudeNet, которые считаются контентом 18+ (COVERED, лица, ступни и т.п. не блокируют)
EXPLICIT_CLASSES = frozenset(
    {
        "FEMALE_BREAST_EXPOSED",
        "FEMALE_GENITALIA_EXPOSED",
        "MALE_GENITALIA_EXPOSED",
        "BUTTOCKS_EXPOSED",
        "ANUS_EXPOSED",
    }
)
MODEL_NAME = "nudenet-320n"


def scores_from_detections(detections: list[dict[str, Any]]) -> dict[str, float]:
    adult = max(
        (float(d["score"]) for d in detections if d.get("class") in EXPLICIT_CLASSES),
        default=0.0,
    )
    return {"adult": round(adult, 4), "gruesome": 0.0}


def _plain(detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """numpy-типы -> обычные числа: ответ модели сохраняется в БД как JSONB."""
    return [
        {
            "class": str(d.get("class")),
            "score": round(float(d.get("score", 0.0)), 4),
            "box": [int(v) for v in d.get("box", [])],
        }
        for d in detections
    ]


class NudeNetVision:
    """Реализует протокол moderation.Vision: classify(image, mime) -> (scores, raw)."""

    def __init__(self, detector: Any = None):
        self._detector = detector

    def _get_detector(self) -> Any:
        if self._detector is None:
            # Импорт здесь: onnxruntime/opencv нужны только при реальной классификации
            from nudenet import NudeDetector

            self._detector = NudeDetector()
        return self._detector

    def classify(self, image: bytes, mime_type: str) -> tuple[dict[str, float], dict]:
        import cv2
        import numpy as np

        # IMREAD_COLOR: PNG с альфа-каналом и webp приводятся к 3 каналам BGR
        mat = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
        if mat is None:
            raise PermanentError(f"Не удалось декодировать изображение ({mime_type})")
        detections = _plain(self._get_detector().detect(mat))
        return scores_from_detections(detections), {"model": MODEL_NAME, "detections": detections}
