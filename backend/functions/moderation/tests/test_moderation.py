import io
import json
import urllib.error

import pytest
from moderation import (
    PermanentError,
    Settings,
    TransientError,
    VisionClient,
    decide,
    parse_event,
    parse_vision_response,
    process_object,
)

RAW = "raw-test"


def run(catalog, storage, vision, settings, pid, iid):
    key = catalog.key(pid, iid)
    storage.put(RAW, key)
    return process_object(RAW, key, settings=settings, storage=storage, vision=vision)


# --- полный поток ---


def test_approved_photo_activates_product(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)

    assert run(catalog, storage, vision, settings, pid, iid) == "approved"

    key = catalog.key(pid, iid)
    assert catalog.image_row(iid) == ("approved", key)
    assert storage.copies == [(RAW, key, "processed-test")]
    assert catalog.product_status(pid) == "active"
    [(verdict, scores, error)] = catalog.moderations(iid)
    assert verdict == "approved"
    assert scores["adult"] == 0.01
    assert error is None


def test_rejected_photo_rejects_product(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)
    vision.scores["adult"] = 0.93

    assert run(catalog, storage, vision, settings, pid, iid) == "rejected"

    assert catalog.image_row(iid) == ("rejected", None)
    assert storage.copies == []  # в processed-data не попадает
    assert catalog.product_status(pid) == "rejected"


def test_product_waits_for_all_photos(catalog, storage, vision, settings):
    pid = catalog.product()
    first, second = catalog.image(pid), catalog.image(pid)

    run(catalog, storage, vision, settings, pid, first)
    assert catalog.product_status(pid) == "pending_moderation"

    run(catalog, storage, vision, settings, pid, second)
    assert catalog.product_status(pid) == "active"


def test_draft_product_status_unchanged(catalog, storage, vision, settings):
    """Фото проверяется до публикации: товар остаётся draft, publish сделает его active."""
    pid = catalog.product(status="draft")
    iid = catalog.image(pid)
    run(catalog, storage, vision, settings, pid, iid)
    assert catalog.image_row(iid)[0] == "approved"
    assert catalog.product_status(pid) == "draft"


def test_active_product_not_touched_by_new_photo_rejection(catalog, storage, vision, settings):
    pid = catalog.product(status="active")
    catalog.image(pid, status="approved")
    new = catalog.image(pid)
    vision.scores["gruesome"] = 0.8
    assert run(catalog, storage, vision, settings, pid, new) == "rejected"
    assert catalog.product_status(pid) == "active"  # покупатели видят только одобренные фото


# --- идемпотентность и пропуски ---


def test_duplicate_event_is_ignored(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)
    run(catalog, storage, vision, settings, pid, iid)
    assert run(catalog, storage, vision, settings, pid, iid) == "skipped:done"
    assert vision.calls == 1
    assert len(catalog.moderations(iid)) == 1


def test_unknown_object_skipped(catalog, storage, vision, settings):
    storage.put(RAW, "products/x/unknown.jpg")
    result = process_object(
        RAW, "products/x/unknown.jpg", settings=settings, storage=storage, vision=vision
    )
    assert result == "skipped:unknown"
    assert vision.calls == 0


def test_image_deleted_during_moderation(catalog, storage, vision, settings, db):
    pid = catalog.product()
    iid = catalog.image(pid)

    class DeletingVision(type(vision)):
        def classify(self, image, mime_type):
            db.execute("DELETE FROM catalog.product_images WHERE id = %s", (iid,))
            return super().classify(image, mime_type)

    assert run(catalog, storage, DeletingVision(), settings, pid, iid) == "skipped:deleted"


# --- ошибки ---


def test_transient_error_raises_and_keeps_pending(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)
    vision.error = TransientError("Vision HTTP 503")
    with pytest.raises(TransientError):
        run(catalog, storage, vision, settings, pid, iid)
    assert catalog.image_row(iid)[0] == "pending"
    assert catalog.moderations(iid) == []


def test_copy_failure_keeps_pending(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)
    storage.fail_copy = True
    with pytest.raises(TransientError):
        run(catalog, storage, vision, settings, pid, iid)
    assert catalog.image_row(iid)[0] == "pending"


def test_permanent_error_rejects_with_reason(catalog, storage, vision, settings):
    pid = catalog.product()
    iid = catalog.image(pid)
    vision.error = PermanentError("Vision отклонил изображение: HTTP 400")
    assert run(catalog, storage, vision, settings, pid, iid) == "rejected"
    [(verdict, scores, error)] = catalog.moderations(iid)
    assert (verdict, scores) == ("rejected", {})
    assert "HTTP 400" in error
    assert catalog.product_status(pid) == "rejected"


def test_too_big_and_wrong_type(catalog, storage, vision, settings):
    pid = catalog.product()
    big, gif = catalog.image(pid), catalog.image(pid)
    settings.max_image_bytes = 10

    storage.put(RAW, catalog.key(pid, big), data=b"x" * 11)
    process_object(RAW, catalog.key(pid, big), settings=settings, storage=storage, vision=vision)
    assert "больше лимита" in catalog.moderations(big)[0][2]

    storage.put(RAW, catalog.key(pid, gif), data=b"GIF", content_type="image/gif")
    process_object(RAW, catalog.key(pid, gif), settings=settings, storage=storage, vision=vision)
    assert "Неподдерживаемый тип" in catalog.moderations(gif)[0][2]
    assert vision.calls == 0


# --- чистые функции ---


def test_decide_thresholds():
    s = Settings(database_url="", processed_bucket="", adult_threshold=0.5)
    assert decide({"adult": 0.49, "gruesome": 0.1}, s).verdict == "approved"
    d = decide({"adult": 0.5, "gruesome": 0.7}, s)
    assert d.verdict == "rejected"
    assert d.reasons == ["adult", "gruesome"]
    # водяные знаки и текст фото не блокируют
    assert decide({"text": 0.99, "watermarks": 0.99}, s).verdict == "approved"


def test_parse_event():
    event = {
        "messages": [
            {
                "event_metadata": {"event_type": "yandex.cloud.events.storage.ObjectCreate"},
                "details": {"bucket_id": "raw", "object_id": "products/1/a.jpg"},
            },
            {
                "event_metadata": {"event_type": "yandex.cloud.events.storage.ObjectDelete"},
                "details": {"bucket_id": "raw", "object_id": "products/1/b.jpg"},
            },
        ]
    }
    assert parse_event(event) == [("raw", "products/1/a.jpg")]
    assert parse_event(json.dumps(event)) == [("raw", "products/1/a.jpg")]
    assert parse_event({}) == []


VISION_OK = {
    "results": [
        {
            "results": [
                {
                    "classification": {
                        "properties": [
                            {"name": "adult", "probability": 0.0123},
                            {"name": "gruesome", "probability": 0.002},
                            {"name": "text", "probability": 0.51},
                            {"name": "watermarks", "probability": 0.03},
                        ]
                    }
                }
            ]
        }
    ]
}


def test_parse_vision_response():
    assert parse_vision_response(VISION_OK) == {
        "adult": 0.0123,
        "gruesome": 0.002,
        "text": 0.51,
        "watermarks": 0.03,
    }
    with pytest.raises(PermanentError):
        parse_vision_response({"results": [{"error": {"message": "bad image"}}]})
    with pytest.raises(TransientError):
        parse_vision_response({"unexpected": True})


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_vision_client_request(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["auth"] = request.headers["Authorization"]
        sent["body"] = json.loads(request.data)
        return _Response(json.dumps(VISION_OK).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    scores, raw = VisionClient("t0ken", folder_id="b1g").classify(b"\x01\x02", "image/png")

    assert sent["url"] == "https://vision.api.cloud.yandex.net/vision/v1/batchAnalyze"
    assert sent["auth"] == "Bearer t0ken"
    spec = sent["body"]["analyzeSpecs"][0]
    assert spec["content"] == "AQI="
    assert spec["mimeType"] == "image/png"
    assert spec["features"] == [
        {"type": "CLASSIFICATION", "classificationConfig": {"model": "moderation"}}
    ]
    assert sent["body"]["folderId"] == "b1g"
    assert scores["text"] == 0.51
    assert raw == VISION_OK


@pytest.mark.parametrize(("code", "error"), [(400, PermanentError), (503, TransientError)])
def test_vision_client_http_errors(monkeypatch, code, error):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, code, "err", {}, io.BytesIO(b"details"))

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(error):
        VisionClient("t").classify(b"x", "image/jpeg")
