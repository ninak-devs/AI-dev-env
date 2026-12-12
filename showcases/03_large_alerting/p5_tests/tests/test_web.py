from datetime import datetime

import pytest

from app.models import Alert, Condition, Measurement, Operator, Rule, StaleStatus
from app.repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)
from app.service import AlertWebServer, _page


@pytest.fixture
def web(tmp_path):
    db = SQLiteAdapter(str(tmp_path / 'w.sqlite3'))
    rules = RuleRepository(db)
    measurements = MeasurementRepository(db)
    alerts = AlertRepository(db)
    queue = EventQueue(db)
    server = AlertWebServer(rules, measurements, alerts, queue, host='127.0.0.1', port=0)
    return server, rules, measurements, alerts, queue


def test_create_rule(web):
    server, rules, _, _, _ = web
    status, body = server.handleRuleRequest('POST', '/rules', {'name': 'r', 'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1}]})
    assert status == 201
    assert body['name'] == 'r'
    assert len(rules.findActive()) == 1


def test_create_rule_invalid(web):
    server, _, _, _, _ = web
    with pytest.raises(ValueError):
        server.handleRuleRequest('POST', '/rules', {'conditions': []})


def test_edit_rule(web):
    server, rules, _, _, _ = web
    status, body = server.handleRuleRequest('POST', '/rules', {'name': 'r', 'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1}]})
    rid = body['ruleId']
    status, body = server.handleRuleRequest('PUT', f'/rules/{rid}', {'name': 'r2', 'conditions': [{'metric': 'm', 'operator': 'below', 'threshold': 2}]})
    assert status == 200
    assert body['name'] == 'r2'
    assert rules.findActive()[0].conditions[0].operator is Operator.Below


def test_delete_rule(web):
    server, rules, _, _, _ = web
    _, body = server.handleRuleRequest('POST', '/rules', {'name': 'r', 'conditions': [{'metric': 'm', 'operator': 'above', 'threshold': 1}]})
    rid = body['ruleId']
    status, _ = server.handleRuleRequest('DELETE', f'/rules/{rid}', None)
    assert status == 204
    assert rules.findActive() == []


def test_metrics_with_stale_badge(web):
    server, _, measurements, _, _ = web
    measurements.save(Measurement(metric='Weather:Zurich:temperature', value=20.0))
    measurements.markMetricStale('Weather:Zurich:temperature')
    status, body = server.handleMetricsRequest()
    assert status == 200
    assert body['metrics'][0]['stale'] is True
    assert body['metrics'][0]['value'] == 20.0


def test_metrics_fresh_no_badge(web):
    server, _, measurements, _, _ = web
    measurements.save(Measurement(metric='Weather:Zurich:temperature', value=20.0))
    _, body = server.handleMetricsRequest()
    assert body['metrics'][0]['stale'] is False


def test_alerts_history(web):
    server, _, _, alerts, _ = web
    alerts.save(Alert(ruleId='r', metric='m', observedValue=1.0, threshold=0.5))
    status, body = server.handleAlertsRequest()
    assert status == 200
    assert len(body['alerts']) == 1
    assert body['alerts'][0]['ruleId'] == 'r'
    assert 'triggeredAt' in body['alerts'][0]


def test_page_contains_data_delayed(web):
    server, _, measurements, _, _ = web
    measurements.save(Measurement(metric='Weather:Zurich:temperature', value=20.0))
    measurements.markMetricStale('Weather:Zurich:temperature')
    html = _page(server)
    assert 'data delayed' in html
    assert 'Weather:Zurich:temperature' in html


def test_page_contains_alert_history(web):
    server, _, _, alerts, _ = web
    alerts.save(Alert(ruleId='r', metric='m', observedValue=1.0, threshold=0.5))
    html = _page(server)
    assert 'Alert history' in html
    assert 'r' in html


def test_unknown_method(web):
    server, _, _, _, _ = web
    status, body = server.handleRuleRequest('PATCH', '/rules', None)
    assert status == 405
