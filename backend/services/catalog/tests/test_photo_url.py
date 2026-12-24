from urllib.parse import parse_qs, urlsplit

from app import storage


def test_private_photo_link(monkeypatch):
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://127.0.0.1:19000")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-only")
    monkeypatch.setenv("S3_PROCESSED_BUCKET", "processed-data")
    storage._client.cache_clear()
    try:
        url = urlsplit(storage.presign_get("products/test.png"))
        assert url.path == "/processed-data/products/test.png"
        assert parse_qs(url.query)["X-Amz-Expires"] == ["900"]
        monkeypatch.delenv("S3_PROCESSED_BUCKET")
        assert storage.presign_get("products/test.png") is None
    finally:
        storage._client.cache_clear()
