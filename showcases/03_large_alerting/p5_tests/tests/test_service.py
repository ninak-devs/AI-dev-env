import json
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pytest

from app.models import (
    Alert,
    AlertStatus,
    Config,
    Event,
    Measurement,
    MeasurementState,
    ProviderAdapter,
    ProviderError,
    Rule,
    RuleType,
    utcnow,
)
from app.repository import EventQueue, Repository
from app.service import CollectorWorker, EvaluatorWorker, WebServer


@pytest.fixture
def config(tmp_path):
    return Config(
        collectionInterval=0.1,
        retryBackoff=[0.0, 0.0, 0.0],
        frontendRefresh=1.0,
        dbPath=str(tmp_path / "test.db"),
        port=0,
        failureRate=0.0,
    )


@pytest.fixture
def repo(config):
    return Repository(config.dbPath)


@pytest.fixture
def queue(config):
    return EventQueue(config.dbPath)


class FakeProvider(ProviderAdapter):
    def __init__(self, metricIds, fail=False):
        self._metricIds = metricIds
        self.fail = fail
        self.calls = 0

    def metricIds(self):
        return list(self._metricIds)

    def fetch(self, metricId):
        self.calls += 1
        if self.fail:
            raise ProviderError("fail")
        return Measurement(
            value=42.0,
            metricId=metricId,
            state=MeasurementState.Fresh,
        )


def test_collector_success(config, repo, queue):
    provider = FakeProvider(["m1"])
    collector = CollectorWorker(config, repo, queue, providers=[provider])
    collector.collectOnce()
    latest = repo.latestMeasurement("m1")
    assert latest is not None
    assert latest.value == 42.0
    assert latest.state is MeasurementState.Fresh
    event = queue.dequeuePending()
    assert event is not None
    assert event.payload["metricId"] == "m1"


def test_collector_failure_marks_stale(config, repo, queue):
    provider = FakeProvider(["m1"], fail=True)
    collector = CollectorWorker(config, repo, queue, providers=[provider])
    collector.collectOnce()
    latest = repo.latestMeasurement("m1")
    assert latest is not None
    assert latest.state is MeasurementState.Stale
    assert provider.calls == 4
    event = queue.dequeuePending()
    assert event is not None
    assert event.payload["state"] == "Stale"


def test_collector_stale_cleared_on_success(config, repo, queue):
    provider = FakeProvider(["m1"], fail=True)
    collector = CollectorWorker(config, repo, queue, providers=[provider])
    collector.collectOnce()
    assert repo.latestMeasurement("m1").state is MeasurementState.Stale
    provider.fail = False
    collector.collectOnce()
    assert repo.latestMeasurement("m1").state is MeasurementState.Fresh


def _save_and_consume(
    repo,
    queue,
    evaluator,
    metricId,
    value,
    collectedAt=None,
    state=MeasurementState.Fresh,
):
    measurement = Measurement(
        value=value,
        metricId=metricId,
        collectedAt=collectedAt or utcnow(),
        state=state,
    )
    repo.saveMeasurement(measurement)
    event = Event(
        eventType="measurement",
        payload={
            "metricId": metricId,
            "measurementId": measurement.measurementId,
            "value": value,
            "collectedAt": measurement.collectedAt,
            "state": state.value,
        },
    )
    queue.enqueue(event)
    pending = queue.dequeuePending()
    evaluator.consumeEvent(pending)
    return measurement


def test_evaluator_threshold_crossing(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.Threshold,
        threshold=120,
        direction="above",
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)

    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 119)
    assert len(repo.listAlerts("alice")) == 0

    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 121)
    alerts = repo.listAlerts("alice")
    assert len(alerts) == 1
    assert alerts[0].status is AlertStatus.Pending

    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 122)
    assert len(repo.listAlerts("alice")) == 1

    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 119)
    assert len(repo.listAlerts("alice")) == 1

    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 121)
    assert len(repo.listAlerts("alice")) == 2


def test_evaluator_percent_change(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=30,
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    base_time = datetime.now(timezone.utc) - timedelta(minutes=60)

    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        100,
        collectedAt=base_time.isoformat(),
    )
    assert len(repo.listAlerts("alice")) == 0

    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        106,
        collectedAt=(base_time + timedelta(minutes=30)).isoformat(),
    )
    assert len(repo.listAlerts("alice")) == 1

    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        107,
        collectedAt=(base_time + timedelta(minutes=31)).isoformat(),
    )
    assert len(repo.listAlerts("alice")) == 1

    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        104,
        collectedAt=(base_time + timedelta(minutes=32)).isoformat(),
    )
    assert len(repo.listAlerts("alice")) == 1


def test_evaluator_percent_change_below_threshold(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=30,
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    base_time = datetime.now(timezone.utc) - timedelta(minutes=60)

    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        100,
        collectedAt=base_time.isoformat(),
    )
    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        104,
        collectedAt=(base_time + timedelta(minutes=30)).isoformat(),
    )
    assert len(repo.listAlerts("alice")) == 0


def test_evaluator_no_baseline(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=30,
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    _save_and_consume(repo, queue, evaluator, "stock:ABC:price", 106)
    assert len(repo.listAlerts("alice")) == 0


def test_evaluator_stale_skips(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.Threshold,
        threshold=120,
        direction="above",
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        121,
        state=MeasurementState.Stale,
    )
    assert len(repo.listAlerts("alice")) == 0


def test_evaluator_resumes_after_stale(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.Threshold,
        threshold=120,
        direction="above",
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        121,
        state=MeasurementState.Stale,
    )
    assert len(repo.listAlerts("alice")) == 0
    _save_and_consume(
        repo,
        queue,
        evaluator,
        "stock:ABC:price",
        121,
        state=MeasurementState.Fresh,
    )
    assert len(repo.listAlerts("alice")) == 1


def test_evaluator_idempotent(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.Threshold,
        threshold=120,
        direction="above",
        username="alice",
    )
    repo.saveRule(rule)
    evaluator = EvaluatorWorker(config, repo, queue)
    measurement = Measurement(value=121, metricId="stock:ABC:price")
    repo.saveMeasurement(measurement)
    event = Event(
        eventType="measurement",
        payload={
            "metricId": "stock:ABC:price",
            "measurementId": measurement.measurementId,
            "value": 121,
            "collectedAt": measurement.collectedAt,
            "state": "Fresh",
        },
    )
    queue.enqueue(event)
    pending = queue.dequeuePending()
    evaluator.consumeEvent(pending)
    assert len(repo.listAlerts("alice")) == 1
    evaluator.consumeEvent(pending)
    assert len(repo.listAlerts("alice")) == 1
    assert queue.dequeuePending() is None


def test_web_health(config, repo, queue):
    web = WebServer(config, repo, queue)
    status, payload, content_type = web.handleRequest("GET", "/health", {}, {})
    assert status == 200
    assert payload["status"] == "healthy"
    assert payload["database"] == "ok"


def test_web_metrics(config, repo, queue):
    measurement = Measurement(
        value=12.5,
        metricId="weather:Zurich:temperature",
        state=MeasurementState.Fresh,
    )
    repo.saveMeasurement(measurement)
    web = WebServer(config, repo, queue)
    status, payload, content_type = web.handleRequest("GET", "/api/metrics", {}, {})
    assert status == 200
    metrics = payload["metrics"]
    assert len(metrics) == 15
    zurich = next(
        m for m in metrics if m["metricId"] == "weather:Zurich:temperature"
    )
    assert zurich["value"] == 12.5
    assert zurich["stale"] is False


def test_web_metrics_stale(config, repo, queue):
    measurement = Measurement(
        value=12.5,
        metricId="weather:Zurich:temperature",
        state=MeasurementState.Stale,
    )
    repo.saveMeasurement(measurement)
    web = WebServer(config, repo, queue)
    status, payload, content_type = web.handleRequest("GET", "/api/metrics", {}, {})
    zurich = next(
        m for m in payload["metrics"] if m["metricId"] == "weather:Zurich:temperature"
    )
    assert zurich["stale"] is True


def test_web_rules_crud(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricId": "weather:Zurich:temperature",
        "type": "Threshold",
        "direction": "below",
        "threshold": 0,
        "percentChange": 0,
        "windowMinutes": 0,
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 201
    rule_id = payload["ruleId"]
    assert payload["state"] == "Armed"

    status, payload, content_type = web.handleRequest(
        "GET", "/api/rules", {"username": ["alice"]}, {}
    )
    assert status == 200
    assert len(payload["rules"]) == 1

    update = dict(body)
    update["threshold"] = -5
    status, payload, content_type = web.handleRequest(
        "PUT", f"/api/rules/{rule_id}", {}, update
    )
    assert status == 200
    assert payload["threshold"] == -5

    status, payload, content_type = web.handleRequest(
        "DELETE", f"/api/rules/{rule_id}", {}, {}
    )
    assert status == 204
    assert repo.getRule(rule_id) is None


def test_web_rule_validation_non_numeric(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricId": "weather:Zurich:temperature",
        "type": "Threshold",
        "threshold": "abc",
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 400
    assert "threshold" in payload["error"].lower()


def test_web_rule_validation_percent_zero(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricId": "stock:ABC:price",
        "type": "PercentChange",
        "percentChange": 0,
        "windowMinutes": 30,
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 400


def test_web_rule_validation_window_zero(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricId": "stock:ABC:price",
        "type": "PercentChange",
        "percentChange": 5,
        "windowMinutes": 0,
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 400


def test_web_rule_validation_unknown_metric(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricId": "unknown:metric",
        "type": "Threshold",
        "threshold": 0,
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 400


def test_web_rule_validation_combined_metric(config, repo, queue):
    web = WebServer(config, repo, queue)
    body = {
        "username": "alice",
        "metricIds": ["weather:Zurich:temperature", "stock:ABC:price"],
        "type": "Threshold",
        "threshold": 0,
    }
    status, payload, content_type = web.handleRequest("POST", "/api/rules", {}, body)
    assert status == 400


def test_web_alerts_delivery(config, repo, queue):
    repo.createUser("alice")
    rule = Rule(
        metricId="weather:Zurich:temperature",
        type=RuleType.Threshold,
        threshold=0,
        username="alice",
    )
    repo.saveRule(rule)
    alert = Alert(
        ruleId=rule.ruleId,
        username="alice",
        metricId=rule.metricId,
        triggerValue=1.0,
        status=AlertStatus.Pending,
    )
    repo.saveAlert(alert)
    web = WebServer(config, repo, queue)
    status, payload, content_type = web.handleRequest(
        "GET", "/api/alerts", {"username": ["alice"]}, {}
    )
    assert status == 200
    assert len(payload["alerts"]) == 1
    assert payload["alerts"][0]["status"] == "Pending"
    alerts = repo.listAlerts("alice")
    assert alerts[0].status is AlertStatus.Delivered


def test_web_frontend_refresh(config, repo, queue):
    web = WebServer(config, repo, queue)
    status, html, content_type = web.handleRequest("GET", "/", {}, {})
    assert status == 200
    assert "text/html" in content_type
    assert "REFRESH_SECONDS = 1.0" in html
    assert "setInterval(refreshAll" in html
    assert "STALE" in html


def test_web_users(config, repo, queue):
    web = WebServer(config, repo, queue)
    status, payload, content_type = web.handleRequest(
        "POST", "/api/users", {}, {"username": "alice"}
    )
    assert status == 201
    assert payload["username"] == "alice"

    status, payload, content_type = web.handleRequest("GET", "/api/users", {}, {})
    assert status == 200
    assert len(payload["users"]) == 1

    status, payload, content_type = web.handleRequest(
        "DELETE", "/api/users/alice", {}, {}
    )
    assert status == 204
    assert repo.getUser("alice") is None


def test_http_health(config, repo, queue):
    web = WebServer(config, repo, queue)
    thread = threading.Thread(target=web.serve, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if web._httpd is not None:
                break
            time.sleep(0.01)
        assert web._httpd is not None
        port = web._httpd.server_address[1]
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=5
        ) as response:
            assert response.status == 200
            data = json.loads(response.read())
            assert data["status"] == "healthy"
    finally:
        web.shutdown()
        thread.join(timeout=5)
