from datetime import datetime, timedelta

import pytest

from app.models import (
    Alert,
    AlertStatus,
    Condition,
    EventType,
    Measurement,
    MeasurementStatus,
    MetricKind,
    Operator,
    QueueEvent,
    QueueEventStatus,
    Rule,
    RuleStatus,
    StaleStatus,
    metric_id,
)
from app.repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)


@pytest.fixture
def db(tmp_path):
    return SQLiteAdapter(str(tmp_path / 'test.sqlite3'))


@pytest.fixture
def repos(db):
    return (RuleRepository(db), MeasurementRepository(db), AlertRepository(db), EventQueue(db))


def test_rule_save_and_find(repos):
    rules, _, _, _ = repos
    r = Rule(name='r1', conditions=[Condition(metric='m', operator=Operator.Above, threshold=1.0)])
    rules.save(r)
    found = rules.findActive()
    assert len(found) == 1
    assert found[0].ruleId == r.ruleId
    assert found[0].name == 'r1'
    assert found[0].conditions[0].metric == 'm'


def test_rule_find_active_by_metric(repos):
    rules, _, _, _ = repos
    r1 = Rule(conditions=[Condition(metric='a')])
    r2 = Rule(conditions=[Condition(metric='b')])
    rules.save(r1)
    rules.save(r2)
    assert [r.ruleId for r in rules.findActive('a')] == [r1.ruleId]
    assert [r.ruleId for r in rules.findActive('b')] == [r2.ruleId]
    assert rules.findActive('c') == []


def test_rule_update_last_result(repos):
    rules, _, _, _ = repos
    r = Rule()
    rules.save(r)
    rules.updateLastResult(r.ruleId, True)
    assert rules.findActive()[0].lastResult is True


def test_rule_delete(repos):
    rules, _, _, _ = repos
    r = Rule()
    rules.save(r)
    rules.delete(r.ruleId)
    assert rules.findActive() == []


def test_measurement_save_and_find_window(repos):
    _, measurements, _, _ = repos
    now = datetime.utcnow()
    m = Measurement(metric='Weather:Zurich:temperature', value=20.0, collectedAt=now)
    measurements.save(m)
    found = measurements.findWindow('Weather:Zurich:temperature', 5)
    assert len(found) == 1
    assert found[0].value == 20.0


def test_measurement_window_excludes_old(repos):
    _, measurements, _, _ = repos
    now = datetime.utcnow()
    old = Measurement(metric='m', value=1.0, collectedAt=now - timedelta(minutes=10))
    new = Measurement(metric='m', value=2.0, collectedAt=now)
    measurements.save(old)
    measurements.save(new)
    found = measurements.findWindow('m', 5)
    assert [m.value for m in found] == [2.0]


def test_measurement_find_current_metrics(repos):
    _, measurements, _, _ = repos
    measurements.save(Measurement(metric='Weather:Zurich:temperature', value=20.0))
    metrics = measurements.findCurrentMetrics()
    assert len(metrics) == 1
    assert metrics[0].metricId == 'Weather:Zurich:temperature'
    assert metrics[0].staleStatus is StaleStatus.Fresh


def test_measurement_mark_stale_and_fresh(repos):
    _, measurements, _, _ = repos
    measurements.save(Measurement(metric='m', value=1.0))
    measurements.markMetricStale('m')
    assert measurements.findCurrentMetrics()[0].staleStatus is StaleStatus.Stale
    measurements.markMetricFresh('m')
    assert measurements.findCurrentMetrics()[0].staleStatus is StaleStatus.Fresh


def test_measurement_purge(repos):
    _, measurements, _, _ = repos
    now = datetime.utcnow()
    measurements.save(Measurement(metric='m', value=1.0, collectedAt=now - timedelta(hours=47)))
    measurements.save(Measurement(metric='m', value=2.0, collectedAt=now - timedelta(hours=49)))
    measurements.purgeOlderThan(48)
    found = measurements.findWindow('m', 48 * 60)
    assert len(found) == 1
    assert found[0].value == 1.0


def test_alert_save_and_find_recent(repos):
    _, _, alerts, _ = repos
    a = Alert(ruleId='r', metric='m', observedValue=1.0, threshold=0.5)
    alerts.save(a)
    found = alerts.findRecent(30)
    assert len(found) == 1
    assert found[0].alertId == a.alertId


def test_alert_mark_delivered(repos):
    _, _, alerts, _ = repos
    a = Alert()
    alerts.save(a)
    alerts.markDelivered(a)
    assert alerts.findRecent(30)[0].status is AlertStatus.Delivered


def test_alert_purge(repos):
    _, _, alerts, _ = repos
    now = datetime.utcnow()
    alerts.save(Alert(triggeredAt=now - timedelta(days=29)))
    alerts.save(Alert(triggeredAt=now - timedelta(days=31)))
    alerts.purgeOlderThan(30)
    found = alerts.findRecent(30)
    assert len(found) == 1


def test_event_queue_enqueue_dequeue_consume(repos):
    _, _, _, queue = repos
    e = QueueEvent(eventType=EventType.Measurement, payload='{}')
    queue.enqueue(e)
    got = queue.dequeue(EventType.Measurement)
    assert got is not None
    assert got.eventId == e.eventId
    queue.markConsumed(got)
    assert queue.dequeue(EventType.Measurement) is None


def test_event_queue_filters_by_type(repos):
    _, _, _, queue = repos
    q1 = QueueEvent(eventType=EventType.Measurement, payload='m')
    q2 = QueueEvent(eventType=EventType.Alert, payload='a')
    queue.enqueue(q1)
    queue.enqueue(q2)
    assert queue.dequeue(EventType.Alert).eventId == q2.eventId
    assert queue.dequeue(EventType.Measurement).eventId == q1.eventId
