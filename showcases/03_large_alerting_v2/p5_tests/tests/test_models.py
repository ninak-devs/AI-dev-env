from datetime import datetime, timedelta

import pytest

from app.models import (
    Aggregation,
    Alert,
    AlertStatus,
    Condition,
    EventType,
    Measurement,
    MeasurementStatus,
    Metric,
    MetricKind,
    Operator,
    ProviderError,
    QueueEvent,
    QueueEventStatus,
    Rule,
    RuleStatus,
    StaleStatus,
    condition_from_dict,
    condition_to_dict,
    metric_id,
)


def test_metric_id_format():
    assert metric_id(MetricKind.Weather, 'Zurich', 'temperature') == 'Weather:Zurich:temperature'
    assert metric_id(MetricKind.Market, 'AAPL', 'price') == 'Market:AAPL:price'


def test_condition_latest_above():
    m = Measurement(metric='m', value=15.0, collectedAt=datetime.utcnow())
    c = Condition(metric='m', operator=Operator.Above, threshold=10.0, aggregation=Aggregation.Latest)
    assert c.evaluate([m]) is True
    m2 = Measurement(metric='m', value=5.0, collectedAt=datetime.utcnow())
    assert c.evaluate([m2]) is False


def test_condition_latest_below():
    m = Measurement(metric='m', value=5.0, collectedAt=datetime.utcnow())
    c = Condition(metric='m', operator=Operator.Below, threshold=10.0, aggregation=Aggregation.Latest)
    assert c.evaluate([m]) is True


def test_condition_average():
    now = datetime.utcnow()
    ms = [Measurement(metric='m', value=v, collectedAt=now) for v in (10, 20, 30)]
    c = Condition(metric='m', operator=Operator.Above, threshold=15.0, aggregation=Aggregation.Average, windowMinutes=5)
    assert c.evaluate(ms) is True
    c2 = Condition(metric='m', operator=Operator.Above, threshold=25.0, aggregation=Aggregation.Average, windowMinutes=5)
    assert c2.evaluate(ms) is False


def test_condition_empty_series_false():
    c = Condition(metric='m', operator=Operator.Above, threshold=0.0)
    assert c.evaluate([]) is False


def test_rule_is_satisfied_and():
    now = datetime.utcnow()
    m1 = Measurement(metric='a', value=15.0, collectedAt=now)
    m2 = Measurement(metric='b', value=15.0, collectedAt=now)
    rule = Rule(conditions=[
        Condition(metric='a', operator=Operator.Above, threshold=10.0),
        Condition(metric='b', operator=Operator.Above, threshold=10.0),
    ])
    assert rule.isSatisfied([m1, m2]) is True
    m2b = Measurement(metric='b', value=5.0, collectedAt=now)
    assert rule.isSatisfied([m1, m2b]) is False


def test_rule_no_conditions_false():
    assert Rule().isSatisfied([]) is False


def test_rule_record_evaluation():
    r = Rule()
    assert r.lastResult is False
    r.recordEvaluation(True)
    assert r.lastResult is True


def test_metric_stale_toggle():
    m = Metric()
    assert m.staleStatus is StaleStatus.Fresh
    m.markStale()
    assert m.staleStatus is StaleStatus.Stale
    m.clearStale()
    assert m.staleStatus is StaleStatus.Fresh


def test_measurement_is_within_window():
    m = Measurement(collectedAt=datetime.utcnow() - timedelta(minutes=10))
    assert m.isWithinWindow(5) is False
    assert m.isWithinWindow(15) is True


def test_alert_deliver():
    a = Alert()
    assert a.status is AlertStatus.Pending
    a.deliver()
    assert a.status is AlertStatus.Delivered


def test_queue_event_mark_consumed():
    e = QueueEvent()
    assert e.status is QueueEventStatus.Pending
    e.markConsumed()
    assert e.status is QueueEventStatus.Consumed
    assert e.consumedAt is not None


def test_condition_roundtrip():
    c = Condition(metric='m', operator=Operator.Below, threshold=3.5, aggregation=Aggregation.Average, windowMinutes=10)
    d = condition_to_dict(c)
    c2 = condition_from_dict(d)
    assert c2.metric == c.metric
    assert c2.operator is c.operator
    assert c2.threshold == c.threshold
    assert c2.aggregation is c.aggregation
    assert c2.windowMinutes == c.windowMinutes
