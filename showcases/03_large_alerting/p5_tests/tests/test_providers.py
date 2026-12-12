import socket

import pytest

from app.models import MetricKind, ProviderError
from app.service import ProviderAdapter, SimulatedMarketProvider, SimulatedWeatherProvider


def test_weather_provider_locations_and_metrics():
    p = SimulatedWeatherProvider()
    ms = p.fetchMeasurements()
    assert len(ms) == 6
    ids = {m.metric for m in ms}
    for loc in ('Zurich', 'Berlin', 'London'):
        for name in ('temperature', 'wind'):
            assert f'Weather:{loc}:{name}' in ids


def test_market_provider_symbols():
    p = SimulatedMarketProvider()
    ms = p.fetchMeasurements()
    assert len(ms) == 5
    ids = {m.metric for m in ms}
    for sym in ('AAPL', 'MSFT', 'GOOG', 'AMZN', 'TSLA'):
        assert f'Market:{sym}:price' in ids


def test_weather_provider_failure():
    p = SimulatedWeatherProvider(fail=True)
    with pytest.raises(ProviderError):
        p.fetchMeasurements()


def test_market_provider_failure():
    p = SimulatedMarketProvider(fail=True)
    with pytest.raises(ProviderError):
        p.fetchMeasurements()


def test_providers_make_no_network_calls(monkeypatch):
    def boom(*a, **k):
        raise AssertionError('network call attempted')

    monkeypatch.setattr(socket, 'socket', boom)
    monkeypatch.setattr(socket, 'create_connection', boom)
    SimulatedWeatherProvider().fetchMeasurements()
    SimulatedMarketProvider().fetchMeasurements()


def test_provider_adapter_interface():
    assert hasattr(ProviderAdapter, 'fetchMeasurements')
    assert issubclass(SimulatedWeatherProvider, ProviderAdapter)
    assert issubclass(SimulatedMarketProvider, ProviderAdapter)
