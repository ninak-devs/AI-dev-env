from datetime import datetime

import pytest

from app.models import EventType, Measurement, ProviderError, StaleStatus
from app.repository import EventQueue, MeasurementRepository, SQLiteAdapter
from app.service import CollectorWorker, ProviderAdapter


class CountingProvider(ProviderAdapter):
    def __init__(self, fail_times=0, metric='m'):
        self.fail_times = fail_times
        self.calls = 0
        self.metricIds = [metric]
        self.metric = metric

    def fetchMeasurements(self):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ProviderError('fail')
        return [Measurement(metric=self.metric, value=1.0, collectedAt=datetime.utcnow())]


@pytest.fixture
def db(tmp_path):
    return SQLiteAdapter(str(tmp_path / 'c.sqlite3'))


def test_collector_stores_and_enqueues(db):
    measurements = MeasurementRepository(db)
    queue = EventQueue(db)
    provider = CountingProvider()
    worker = CollectorWorker([provider], measurements, queue, collectionInterval=0.01, retryBackoff=0)
    worker.collectCycle()
    assert len(measurements.findWindow('m', 60)) == 1
    event = queue.dequeue(EventType.Measurement)
    assert event is not None
    assert 'm' in event.payload


def test_collector_retries_exactly_three_times(db):
    measurements = MeasurementRepository(db)
    queue = EventQueue(db)
    provider = CountingProvider(fail_times=99)
    worker = CollectorWorker([provider], measurements, queue, retryBackoff=0, retries=3)
    worker.collectCycle()
    assert provider.calls == 3
    assert measurements.findCurrentMetrics()[0].staleStatus is StaleStatus.Stale
    assert queue.dequeue(EventType.Measurement) is None


def test_collector_marks_stale_after_failures(db):
    measurements = MeasurementRepository(db)
    queue = EventQueue(db)
    provider = CountingProvider(fail_times=99)
    worker = CollectorWorker([provider], measurements, queue, retryBackoff=0, retries=3)
    worker.collectCycle()
    metrics = measurements.findCurrentMetrics()
    assert len(metrics) == 1
    assert metrics[0].staleStatus is StaleStatus.Stale


def test_collector_recovers_from_stale(db):
    measurements = MeasurementRepository(db)
    queue = EventQueue(db)
    provider = CountingProvider(fail_times=3)
    worker = CollectorWorker([provider], measurements, queue, retryBackoff=0, retries=3)
    worker.collectCycle()
    assert measurements.findCurrentMetrics()[0].staleStatus is StaleStatus.Stale
    worker.collectCycle()
    assert measurements.findCurrentMetrics()[0].staleStatus is StaleStatus.Fresh
    assert len(measurements.findWindow('m', 60)) == 1


def test_collector_uses_configured_retries(db):
    measurements = MeasurementRepository(db)
    queue = EventQueue(db)
    provider = CountingProvider(fail_times=99)
    worker = CollectorWorker([provider], measurements, queue, retryBackoff=0, retries=5)
    worker.collectCycle()
    assert provider.calls == 5
