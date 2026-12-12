import os
import sys

from .repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
    SQLiteAdapter,
)
from .service import (
    AlertWebServer,
    CollectorWorker,
    EvaluatorWorker,
    Scheduler,
    SimulatedMarketProvider,
    SimulatedWeatherProvider,
)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


def _env_list(name: str, default) -> list:
    raw = os.environ.get(name)
    if not raw:
        return list(default)
    return [part.strip() for part in raw.split(",") if part.strip()]


def build(db_path=None):
    path = db_path or os.environ.get("ALERT_DB_PATH", "/data/alerts.sqlite3")
    db = SQLiteAdapter(path)
    return (
        db,
        RuleRepository(db),
        MeasurementRepository(db),
        AlertRepository(db),
        EventQueue(db),
    )


def main(argv=None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    role = args[0] if args else "web"
    _, rules, measurements, alerts, queue = build()

    if role == "collector":
        providers = [
            SimulatedWeatherProvider(
                _env_list("WEATHER_LOCATIONS", SimulatedWeatherProvider.LOCATIONS)
            ),
            SimulatedMarketProvider(
                _env_list("MARKET_SYMBOLS", SimulatedMarketProvider.SYMBOLS)
            ),
        ]
        CollectorWorker(
            providers,
            measurements,
            queue,
            collectionInterval=_env_float("COLLECTION_INTERVAL", 5.0),
            retryBackoff=_env_float("RETRY_BACKOFF", 0.5),
        ).run()
    elif role == "evaluator":
        scheduler = Scheduler(
            collectionInterval=_env_float("COLLECTION_INTERVAL", 5.0),
            pollInterval=_env_float("POLL_INTERVAL", 1.0),
            retryBackoff=_env_float("RETRY_BACKOFF", 0.5),
            purgeInterval=_env_float("PURGE_INTERVAL", 60.0),
            webAlertPollInterval=_env_float("WEB_ALERT_POLL_INTERVAL", 1.0),
            measurementRepo=measurements,
            alertRepo=alerts,
        )
        EvaluatorWorker(
            queue,
            rules,
            measurements,
            alerts,
            pollInterval=scheduler.pollInterval,
            scheduler=scheduler,
        ).run()
    elif role == "web":
        AlertWebServer(
            rules,
            measurements,
            alerts,
            queue,
            host=os.environ.get("WEB_HOST", "0.0.0.0"),
            port=_env_int("WEB_PORT", 8000),
            alertPollInterval=_env_float("WEB_ALERT_POLL_INTERVAL", 1.0),
        ).serve()
    else:
        raise SystemExit(f"unknown role: {role}")


if __name__ == "__main__":
    main()
