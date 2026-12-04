import os

import pytest

from app.models import (
    Config,
    Measurement,
    MeasurementState,
    ProviderError,
    Rule,
    RuleEngine,
    RuleType,
    SimulatedStockProvider,
    SimulatedWeatherProvider,
    ValidationError,
)


def test_config_defaults(monkeypatch):
    for var in [
        "COLLECTION_INTERVAL_SECONDS",
        "RETRY_BACKOFF_SECONDS",
        "FRONTEND_REFRESH_SECONDS",
        "DB_PATH",
        "PORT",
        "FAILURE_RATE",
    ]:
        monkeypatch.delenv(var, raising=False)
    cfg = Config.load()
    assert cfg.collectionInterval == 10.0
    assert cfg.retryBackoff == [1.0, 2.0, 4.0]
    assert cfg.frontendRefresh == 10.0
    assert cfg.dbPath == "alerts.db"
    assert cfg.port == 8000
    assert cfg.failureRate == 0.0


def test_config_env_overrides(monkeypatch):
    monkeypatch.setenv("COLLECTION_INTERVAL_SECONDS", "1")
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "0.1,0.2,0.3")
    monkeypatch.setenv("FRONTEND_REFRESH_SECONDS", "2")
    monkeypatch.setenv("DB_PATH", "/tmp/x.db")
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("FAILURE_RATE", "0.5")
    cfg = Config.load()
    assert cfg.collectionInterval == 1.0
    assert cfg.retryBackoff == [0.1, 0.2, 0.3]
    assert cfg.frontendRefresh == 2.0
    assert cfg.dbPath == "/tmp/x.db"
    assert cfg.port == 9000
    assert cfg.failureRate == 0.5


def test_config_invalid_falls_back(monkeypatch):
    monkeypatch.setenv("COLLECTION_INTERVAL_SECONDS", "abc")
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "1,2")
    monkeypatch.setenv("FRONTEND_REFRESH_SECONDS", "-5")
    cfg = Config.load()
    assert cfg.collectionInterval == 10.0
    assert cfg.retryBackoff == [1.0, 2.0, 4.0]
    assert cfg.frontendRefresh == 10.0


def test_weather_provider_metrics():
    provider = SimulatedWeatherProvider()
    ids = provider.metricIds()
    assert len(ids) == 10
    for city in provider.CITIES:
        assert f"weather:{city}:temperature" in ids
        assert f"weather:{city}:wind" in ids


def test_stock_provider_metrics():
    provider = SimulatedStockProvider()
    ids = provider.metricIds()
    assert len(ids) == 5
    for symbol in provider.SYMBOLS:
        assert f"stock:{symbol}:price" in ids


def test_provider_failure_rate():
    provider = SimulatedWeatherProvider(failureRate=1.0)
    with pytest.raises(ProviderError):
        provider.fetch("weather:Zurich:temperature")


def test_provider_success():
    provider = SimulatedWeatherProvider(failureRate=0.0)
    measurement = provider.fetch("weather:Zurich:temperature")
    assert measurement.metricId == "weather:Zurich:temperature"
    assert measurement.state is MeasurementState.Fresh
    assert isinstance(measurement.value, float)


def test_threshold_non_numeric_rejected():
    rule = Rule(
        metricId="weather:Zurich:temperature",
        type=RuleType.Threshold,
        threshold="abc",
    )
    with pytest.raises(ValidationError):
        rule.validate()


def test_percent_change_zero_rejected():
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.PercentChange,
        percentChange=0,
        windowMinutes=30,
    )
    with pytest.raises(ValidationError):
        rule.validate()


def test_percent_change_window_zero_rejected():
    rule = Rule(
        metricId="stock:ABC:price",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=0,
    )
    with pytest.raises(ValidationError):
        rule.validate()


def test_combined_metric_rejected():
    rule = Rule(
        metricId="weather:Zurich:temperature,stock:ABC:price",
        type=RuleType.Threshold,
        threshold=0,
    )
    with pytest.raises(ValidationError):
        rule.validate()


def test_threshold_above():
    engine = RuleEngine()
    rule = Rule(
        metricId="m",
        type=RuleType.Threshold,
        threshold=120,
        direction="above",
    )
    measurement = Measurement(value=119, metricId="m")
    assert engine.evaluate(rule, measurement) is False
    measurement.value = 121
    assert engine.evaluate(rule, measurement) is True


def test_threshold_below():
    engine = RuleEngine()
    rule = Rule(
        metricId="m",
        type=RuleType.Threshold,
        threshold=0,
        direction="below",
    )
    measurement = Measurement(value=1, metricId="m")
    assert engine.evaluate(rule, measurement) is False
    measurement.value = -1
    assert engine.evaluate(rule, measurement) is True


def test_percent_change():
    engine = RuleEngine()
    rule = Rule(
        metricId="m",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=30,
    )
    rule.baselineValue = 100
    measurement = Measurement(value=106, metricId="m")
    assert engine.evaluate(rule, measurement) is True
    measurement.value = 104
    assert engine.evaluate(rule, measurement) is False


def test_percent_change_no_baseline():
    engine = RuleEngine()
    rule = Rule(
        metricId="m",
        type=RuleType.PercentChange,
        percentChange=5,
        windowMinutes=30,
    )
    rule.baselineValue = None
    measurement = Measurement(value=106, metricId="m")
    assert engine.evaluate(rule, measurement) is False


def test_stale_measurement_never_triggers():
    engine = RuleEngine()
    rule = Rule(
        metricId="m",
        type=RuleType.Threshold,
        threshold=0,
        direction="above",
    )
    measurement = Measurement(
        value=100,
        metricId="m",
        state=MeasurementState.Stale,
    )
    assert engine.evaluate(rule, measurement) is False
