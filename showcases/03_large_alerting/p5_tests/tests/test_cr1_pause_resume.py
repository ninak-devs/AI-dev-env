import json
from datetime import datetime, timedelta

import pytest

from app.models import EventType, Measurement, QueueEvent
from app.repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)
from app.service import AlertWebServer, EvaluatorWorker, _measurement_to_payload


@pytest.fixture
def env(tmp_path):
    db = SQLiteAdapter(str(tmp_path / 'pause.sqlite3'))
    rules = RuleRepository(db)
    measurements = MeasurementRepository(db)
    alerts = AlertRepository(db)
    queue = EventQueue(db)
    server = AlertWebServer(rules, measurements, alerts, queue, host='127.0.0.1', port=0)
    worker = EvaluatorWorker(queue, rules, measurements, alerts, pollInterval=0.01)
    return server, worker, rules, measurements, alerts, queue


def _create_rule(server, name='r', metric='m', operator='above', threshold=10.0, aggregation='latest'):
    status, body = server.handleRuleRequest('POST', '/rules', {
        'name': name,
        'conditions': [{
            'metric': metric,
            'operator': operator,
            'threshold': threshold,
            'aggregation': aggregation,
        }],
    })
    assert status == 201
    return body['ruleId']


def _get_rule(server, rule_id):
    _, body = server.handleRuleRequest('GET', '/rules', None)
    for rule in body['rules']:
        if rule['ruleId'] == rule_id:
            return rule
    return None


def _set_rule_status(server, rule_id, action, statuses):
    # Try dedicated endpoint first
    try:
        status, body = server.handleRuleRequest('POST', f'/rules/{rule_id}/{action}', None)
        if status in (200, 204):
            return
    except ValueError:
        pass
    # Fallback: PUT with full rule payload and status field
    rule = _get_rule(server, rule_id)
    assert rule is not None, f"rule {rule_id} not found"
    for status_str in statuses:
        payload = {
            'name': rule['name'],
            'conditions': rule['conditions'],
            'status': status_str,
        }
        try:
            status, body = server.handleRuleRequest('PUT', f'/rules/{rule_id}', payload)
            if status in (200, 204):
                return
        except ValueError:
            continue
    raise AssertionError(f"could not set status to {statuses}")


def _pause_rule(server, rule_id):
    _set_rule_status(server, rule_id, 'pause', ['paused', 'Paused'])


def _resume_rule(server, rule_id):
    _set_rule_status(server, rule_id, 'resume', ['active', 'Active'])


def _enqueue(worker, queue, measurement):
    worker.measurementRepo.save(measurement)
    queue.enqueue(QueueEvent(eventType=EventType.Measurement, payload=json.dumps(_measurement_to_payload(measurement))))


def test_pause_rule_keeps_settings_and_status(env):
    server, _, _, _, _, _ = env
    rid = _create_rule(server, name='my rule', metric='Weather:Zurich:temperature', operator='above', threshold=20.0, aggregation='latest')
    _pause_rule(server, rid)
    status, body = server.handleRuleRequest('GET', '/rules', None)
    assert status == 200
    rule = next(r for r in body['rules'] if r['ruleId'] == rid)
    assert rule['status'].lower() == 'paused'
    assert rule['name'] == 'my rule'
    assert len(rule['conditions']) == 1
    cond = rule['conditions'][0]
    assert cond['metric'] == 'Weather:Zurich:temperature'
    assert cond['threshold'] == 20.0
    assert cond['operator'].lower() == 'above'
    assert cond['aggregation'].lower() == 'latest'


def test_paused_rule_not_evaluated_and_no_alert(env):
    server, worker, _, _, alerts, queue = env
    rid = _create_rule(server, metric='m', threshold=10.0)
    _pause_rule(server, rid)
    now = datetime.utcnow()
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=now))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []
    status, body = server.handleAlertsRequest()
    assert status == 200
    assert body['alerts'] == []


def test_resume_rule_evaluates_and_fires_on_crossing(env):
    server, worker, _, _, alerts, queue = env
    rid = _create_rule(server, metric='m', threshold=10.0)
    _pause_rule(server, rid)
    base = datetime.utcnow()
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base))
    worker.consumeEvents()
    assert alerts.findRecent(30) == []
    _resume_rule(server, rid)
    _, body = server.handleRuleRequest('GET', '/rules', None)
    rule = next(r for r in body['rules'] if r['ruleId'] == rid)
    assert rule['status'].lower() != 'paused'
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base + timedelta(seconds=1)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=20.0, collectedAt=base + timedelta(seconds=2)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=5.0, collectedAt=base + timedelta(seconds=3)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base + timedelta(seconds=4)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 2


def test_resume_preserves_last_result(env):
    server, worker, _, _, alerts, queue = env
    rid = _create_rule(server, metric='m', threshold=10.0)
    base = datetime.utcnow()
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _pause_rule(server, rid)
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base + timedelta(seconds=1)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _resume_rule(server, rid)
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base + timedelta(seconds=2)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=5.0, collectedAt=base + timedelta(seconds=3)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 1
    _enqueue(worker, queue, Measurement(metric='m', value=15.0, collectedAt=base + timedelta(seconds=4)))
    worker.consumeEvents()
    assert len(alerts.findRecent(30)) == 2
