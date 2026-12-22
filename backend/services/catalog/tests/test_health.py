def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers["X-Request-ID"]


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200


def test_request_id_propagated(client):
    r = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert r.headers["X-Request-ID"] == "abc123"


def test_metrics(client):
    client.get("/health")  # пробы в метрики не попадают
    client.get("/no-such-path")
    r = client.get("/metrics")
    assert r.status_code == 200
    assert 'http_requests_total{method="GET",path="unmatched",status="404"}' in r.text
    assert 'path="/health"' not in r.text
    assert "http_request_duration_seconds_bucket" in r.text
