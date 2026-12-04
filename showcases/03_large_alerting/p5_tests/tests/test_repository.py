import sqlite3

import pytest

from app.models import (
    Alert,
    AlertStatus,
    Event,
    EventStatus,
    Measurement,
    MeasurementState,
    NotFoundError,
    Rule,
    RuleType,
    ValidationError,
    iso_before,
)
from app.repository import EventQueue, Repository


@pytest.fixture
def repo(tmp_path):
    return Repository(str(tmp_path / "test.db"))


@pytest.fixture
def queue(tmp_path):
    return EventQueue(str(tmp_path / "test.db"))


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "test.db")
    return Repository(path), EventQueue(path)


def test_schema_tables(repo):
    with repo.connect() as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert {
        "users",
        "metrics",
        "rules",
        "measurements",
        "events",
        "alerts",
    } <= tables


def test_users_no_email_column(repo):
    with repo.connect() as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
    assert "email" not in columns


def test_user_crud(repo):
    user = repo.createUser("alice")
    assert user.username == "alice"
    assert repo.getUser("alice").username == "alice"
    assert [u.username for u in repo.listUsers()] == ["alice"]
    repo.deleteUser("alice")
    assert repo.getUser("alice") is None


def test_delete_user_cascade(repo):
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
    )
    repo.saveAlert(alert)
    repo.deleteUser("alice")
    assert repo.listRules("alice") == []
    assert repo.listAlerts("alice") == []
    assert repo.getUser("alice") is None


def test_delete_unknown_user(repo):
    with pytest.raises(NotFoundError):
        repo.deleteUser("nobody")


def test_rule_crud(repo):
    repo.createUser("alice")
    rule = Rule(
        metricId="weather:Zurich:temperature",
        type=RuleType.Threshold,
        threshold=0,
        direction="below",
        username="alice",
    )
    saved = repo.saveRule(rule)
    assert saved.ruleId > 0
    fetched = repo.getRule(saved.ruleId)
    assert fetched.metricId == "weather:Zurich:temperature"
    assert fetched.threshold == 0
    assert fetched.direction == "below"
    fetched.threshold = -5
    repo.saveRule(fetched)
    assert repo.getRule(saved.ruleId).threshold == -5
    repo.deleteRule(saved.ruleId)
    assert repo.getRule(saved.ruleId) is None


def test_rule_unknown_metric(repo):
    repo.createUser("alice")
    rule = Rule(
        metricId="unknown:metric",
        type=RuleType.Threshold,
        threshold=0,
        username="alice",
    )
    with pytest.raises(ValidationError):
        repo.saveRule(rule)


def test_measurement_persist(repo):
    measurement = Measurement(
        value=12.5,
        metricId="weather:Zurich:temperature",
        state=MeasurementState.Fresh,
    )
    saved = repo.saveMeasurement(measurement)
    assert saved.measurementId > 0
    fetched = repo.getMeasurement(saved.measurementId)
    assert fetched.value == 12.5
    assert fetched.state is MeasurementState.Fresh
    latest = repo.latestMeasurement("weather:Zurich:temperature")
    assert latest.measurementId == saved.measurementId


def test_event_queue_at_least_once(db):
    repo, queue = db
    event = Event(eventType="measurement", payload={"metricId": "m"})
    queue.enqueue(event)
    first = queue.dequeuePending()
    assert first is not None
    assert first.eventId == event.eventId
    second = queue.dequeuePending()
    assert second.eventId == event.eventId
    queue.markProcessed(event.eventId)
    assert queue.dequeuePending() is None


def test_alert_status_constraint(repo):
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
    with repo.connect() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE alerts SET status='Bogus' WHERE alertId=?",
                (alert.alertId,),
            )


def test_purge_measurements(repo):
    old = Measurement(
        value=1,
        metricId="m",
        collectedAt=iso_before(hours=25),
    )
    new = Measurement(
        value=2,
        metricId="m",
        collectedAt=iso_before(hours=1),
    )
    repo.saveMeasurement(old)
    repo.saveMeasurement(new)
    result = repo.purgeExpired()
    assert result["measurements"] == 1
    assert repo.getMeasurement(old.measurementId) is None
    assert repo.getMeasurement(new.measurementId) is not None


def test_purge_alerts(repo):
    repo.createUser("alice")
    rule = Rule(
        metricId="weather:Zurich:temperature",
        type=RuleType.Threshold,
        threshold=0,
        username="alice",
    )
    repo.saveRule(rule)
    old = Alert(
        ruleId=rule.ruleId,
        username="alice",
        metricId=rule.metricId,
        triggerValue=1,
        triggeredAt=iso_before(days=31),
    )
    new = Alert(
        ruleId=rule.ruleId,
        username="alice",
        metricId=rule.metricId,
        triggerValue=2,
        triggeredAt=iso_before(days=1),
    )
    repo.saveAlert(old)
    repo.saveAlert(new)
    result = repo.purgeExpired()
    assert result["alerts"] == 1
    alerts = repo.listAlerts("alice")
    assert len(alerts) == 1
    assert alerts[0].alertId == new.alertId


def test_purge_events(queue):
    old = Event(
        eventType="measurement",
        status=EventStatus.Processed,
        createdAt=iso_before(hours=25),
    )
    new = Event(
        eventType="measurement",
        status=EventStatus.Processed,
        createdAt=iso_before(hours=1),
    )
    pending = Event(
        eventType="measurement",
        status=EventStatus.Pending,
        createdAt=iso_before(hours=25),
    )
    queue.enqueue(old)
    queue.enqueue(new)
    queue.enqueue(pending)
    removed = queue.purgeOlderThan(24)
    assert removed == 1
    assert queue.dequeuePending().eventId == pending.eventId


def test_persistence_across_reopen(tmp_path):
    path = str(tmp_path / "persist.db")
    repo1 = Repository(path)
    repo1.createUser("alice")
    repo2 = Repository(path)
    assert repo2.getUser("alice") is not None
