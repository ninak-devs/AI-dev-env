from datetime import datetime, timedelta
import json

import pytest

from app.models import (
    Aggregation,
    Alert,
    Condition,
    EventType,
    Measurement,
    Operator,
    QueueEvent,
    Rule,
    StaleStatus,
)
from app.repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)
from app.service import EvaluatorWorker, _measurement_to_payload


@pytest.fixture
def env(tmp_path):
    db = SQLiteAdapter(str(tmp_path / 'e.sqlite3'))
    rules = RuleRepository(db)
    measurements = MeasurementRepository(db)
    alerts = AlertRepository(db)
    queue = EventQueue(db)
    worker = EvaluatorWorker(queue, rules, measurements, alerts, pollInterval=0.01)
    return worker, rules, measurements, alerts, queue


def _enqueue(worker, queue, measurement):
    worker.measurementRepo.save(measurement)
    queue.enqueue(QueueEvent(eventType=EventType.Measurement, payload=json.dumps(_measurement_to_payload(measurement))))


def test_latest_above_fires_once_on_crossing(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=10.0, aggregation=Aggregation.Latest)])
    rules.save(rule)
    now = datetime.utcnow()
    _enqueue(worker, queue, Measurement(metric='m', value=5.0, collectedAt=now))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=now))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=20.0, collectedAt=now))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1


def test_new_alert_after_false_then_true(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=10.0)])
    rules.save(rule)
    now = datetime.utcnow()
    for v in (15.0, 5.0, 15.0):
        _enqueue(worker, queue, Measurement(metric='m', value=v, collectedAt=now))
        worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 2


def test_two_condition_and_requires_both(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[
        Condition(metric='a', operator=Operator.Above, threshold=10.0),
        Condition(metric='b', operator=Operator.Above, threshold=10.0),
    ])
    rules.save(rule)
    now = datetime.utcnow()
    measurements.save(Measurement(metric='b', value=5.0, collectedAt=now))
    _enqueue(worker, queue, Measurement(metric='a', value=15.0, collectedAt=now))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []
    measurements.save(Measurement(metric='b', value=15.0, collectedAt=now))
    _enqueue(worker, queue, Measurement(metric='a', value=15.0, collectedAt=now))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1


def test_average_aggregation_uses_window(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=15.0, aggregation=Aggregation.Average, windowMinutes=5)])
    rules.save(rule)
    now = datetime.utcnow()
    for v in (10.0, 20.0, 30.0):
        measurements.save(Measurement(metric='m', value=v, collectedAt=now))
    _enqueue(worker, queue, Measurement(metric='m', value=30.0, collectedAt=now))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1


def test_average_excludes_old_measurements(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=15.0, aggregation=Aggregation.Average, windowMinutes=5)])
    rules.save(rule)
    now = datetime.utcnow()
    measurements.save(Measurement(metric='m', value=100.0, collectedAt=now - timedelta(minutes=10)))
    measurements.save(Measurement(metric='m', value=10.0, collectedAt=now))
    _enqueue(worker, queue, Measurement(metric='m', value=10.0, collectedAt=now))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []


def test_stale_measurement_skipped(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=10.0)])
    rules.save(rule)
    now = datetime.utcnow()
    m = Measurement(metric='m', value=15.0, collectedAt=now, staleFlag=StaleStatus.Stale)
    measurements.save(m)
    queue.enqueue(QueueEvent(eventType=EventType.Measurement, payload=json.dumps(_measurement_to_payload(m))))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []


def test_alert_event_enqueued(env):
    worker, rules, measurements, alerts, queue = env
    rule = Rule(conditions=[Condition(metric='m', operator=Operator.Above, threshold=10.0)])
    rules.save(rule)
    now = datetime.utcnow()
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=now))
    worker.consumeEvents()
    alert_event = queue.dequeue(EventType.Alert)
    assert alert_event is not None
    assert alerts.findRecent(30)[0].ruleId == rule.ruleId
