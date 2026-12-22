"""Локальная модерация (kind-стенд): разбор webhook MinIO, оценки NudeNet, ответы сервера."""

import pytest
from local import server
from local.local_vision import NudeNetVision, scores_from_detections
from moderation import PermanentError, Settings, TransientError


def minio_event(key: str, event: str = "s3:ObjectCreated:Put", bucket: str = "raw-uploads"):
    return {
        "EventName": event,
        "Key": f"{bucket}/{key}",
        "Records": [
            {"eventName": event, "s3": {"bucket": {"name": bucket}, "object": {"key": key}}}
        ],
    }


def test_parse_minio_event_decodes_key():
    body = minio_event("products%2Fp1%2Fimg+1.png")
    assert server.parse_minio_event(body) == [("raw-uploads", "products/p1/img 1.png")]


def test_parse_minio_event_skips_other_events():
    assert server.parse_minio_event(minio_event("products/a.png", "s3:ObjectRemoved:Delete")) == []
    assert server.parse_minio_event({}) == []
    assert server.parse_minio_event({"Records": [{"eventName": "s3:ObjectCreated:Put"}]}) == []


def test_scores_from_detections():
    detections = [
        {"class": "FACE_FEMALE", "score": 0.95},
        {"class": "FEMALE_BREAST_COVERED", "score": 0.9},
        {"class": "BUTTOCKS_EXPOSED", "score": 0.61},
        {"class": "FEMALE_BREAST_EXPOSED", "score": 0.73},
    ]
    assert scores_from_detections(detections) == {"adult": 0.73, "gruesome": 0.0}
    assert scores_from_detections([]) == {"adult": 0.0, "gruesome": 0.0}


class FakeDetector:
    def __init__(self, detections):
        self.detections = detections

    def detect(self, image):
        return self.detections


def test_classify_with_detector():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    ok, png = cv2.imencode(".png", np.zeros((8, 8, 3), np.uint8))
    assert ok
    vision = NudeNetVision(FakeDetector([{"class": "ANUS_EXPOSED", "score": 0.8, "box": [1, 2]}]))
    scores, raw = vision.classify(png.tobytes(), "image/png")
    assert scores["adult"] == 0.8
    assert raw["detections"] == [{"class": "ANUS_EXPOSED", "score": 0.8, "box": [1, 2]}]


def test_classify_rejects_garbage():
    pytest.importorskip("cv2")
    with pytest.raises(PermanentError):
        NudeNetVision(FakeDetector([])).classify(b"not an image", "image/png")


@pytest.fixture
def app():
    settings = Settings(database_url="postgresql://unused", processed_bucket="processed-data")
    return server.App(settings, storage=None, vision=None, token="secret")


def test_authorization(app):
    assert app.authorized("Bearer secret")
    assert not app.authorized("Bearer wrong")
    assert not app.authorized(None)
    app.token = ""
    assert app.authorized(None)


def test_handle_event_ok(app, monkeypatch):
    monkeypatch.setattr(server, "process_object", lambda bucket, key, **kw: "approved")
    assert app.handle_event(minio_event("products/a.png")) == (200, {"products/a.png": "approved"})


@pytest.mark.parametrize("error", [TransientError("s3 down"), RuntimeError("db down")])
def test_handle_event_failure_asks_minio_to_retry(app, monkeypatch, error):
    def fail(bucket, key, **kw):
        raise error

    monkeypatch.setattr(server, "process_object", fail)
    status, _ = app.handle_event(minio_event("products/a.png"))
    assert status == 503
