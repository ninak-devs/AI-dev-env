from datetime import datetime, timedelta

import pytest

from app.models import Alert, Condition, EventType, Measurement, Operator, QueueEvent, Rule
from app.repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)


def test_restart_persistence(tmp_path):
    path = str(tmp_path / 'p.sqlite3')
    db = SQLiteAdapter(path)
    rules = RuleRepository(db)
    measurements = MeasurementRepository(db)
    alerts = AlertRepository(db)
    queue = EventQueue(db)
    r = Rule(name='persist', conditions=[Condition(metric='m', operator=Operator.Above, threshold=1.0)])
    rules.save(r)
    measurements.save(Measurement(metric='m', value=5.0))
    alerts.save(Alert(ruleId=r.ruleId, metric='m', observedValue=5.0, threshold=1.0))
    queue.enqueue(QueueEvent(eventType=EventType.Measurement, payload='{}'))
    db2 = SQLiteAdapter(path)
    rules2 = RuleRepository(db2)
    measurements2 = MeasurementRepository(db2)
    alerts2 = AlertRepository(db2)
    queue2 = EventQueue(db2)
    assert len(rules2.findActive()) == 1
    assert len(measurements2.findWindow('m', 60)) == 1
    assert len(alerts2.findRecent(30)) == 1
    assert queue2.dequeue(EventType.Measurement) is not None


def test_deleted_rule_absent_after_restart(tmp_path):
    path = str(tmp_path / 'p2.sqlite3')
    db = SQLiteAdapter(path)
    rules = RuleRepository(db)
    r = Rule()
    rules.save(r)
    rules.delete(r.ruleId)
    db2 = SQLiteAdapter(path)
    assert RuleRepository(db2).findActive() == []


def test_rules_not_purged_by_age(tmp_path):
    path = str(tmp_path / 'p3.sqlite3')
    db = SQLiteAdapter(path)
    rules = RuleRepository(db)
    r = Rule(createdAt=datetime.utcnow() - timedelta(days=365))
    rules.save(r)
    MeasurementRepository(db).purgeOlderThan(48)
    AlertRepository(db).purgeOlderThan(30)
    assert len(rules.findActive()) == 1
