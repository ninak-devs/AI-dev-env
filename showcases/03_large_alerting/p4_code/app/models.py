"""Domain model, enumerations, provider adapters and the rule engine.

Only the Python standard library is used.
"""

from __future__ import annotations

import enum
import logging
import os
import random
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def utcnow() -> str:
    """Return the current UTC time as a sortable ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def iso_before(
    seconds: float = 0.0,
    minutes: float = 0.0,
    hours: float = 0.0,
    days: float = 0.0,
) -> str:
    """Return an ISO-8601 timestamp ``delta`` before now."""
    delta = timedelta(seconds=seconds, minutes=minutes, hours=hours, days=days)
    return (datetime.now(timezone.utc) - delta).isoformat()


def _is_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return value == value and value not in (float("inf"), float("-inf"))


# ---------------------------------------------------------------------------
# exceptions
# ---------------------------------------------------------------------------
class AppError(Exception):
    """Base class for every application level error."""


class ValidationError(AppError):
    """Raised when external input does not satisfy the domain rules."""


class ProviderError(AppError):
    """Raised by a provider adapter when a value cannot be fetched."""


class NotFoundError(AppError):
    """Raised when a requested entity does not exist."""


# ---------------------------------------------------------------------------
# enumerations
# ---------------------------------------------------------------------------
class RuleState(enum.Enum):
    Armed = "Armed"
    Triggered = "Triggered"


class MeasurementState(enum.Enum):
    Fresh = "Fresh"
    Stale = "Stale"


class EventStatus(enum.Enum):
    Pending = "Pending"
    Processed = "Processed"


class AlertStatus(enum.Enum):
    Pending = "Pending"
    Delivered = "Delivered"


class RuleType(enum.Enum):
    Threshold = "Threshold"
    PercentChange = "PercentChange"


# ---------------------------------------------------------------------------
# domain classes
# ---------------------------------------------------------------------------
@dataclass
class User:
    """A user identified by username only (no email, no password)."""

    username: str
    createdAt: str = field(default_factory=utcnow)
    _repository: Any = field(default=None, repr=False, compare=False)

    def createRule(self) -> "Rule":
        """Return a new, unvalidated rule owned by this user."""
        return Rule(username=self.username)

    def deleteAccount(self) -> None:
        """Delete this user together with all of their rules and alerts."""
        if self._repository is None:
            raise AppError("user is not attached to a repository")
        self._repository.deleteUser(self.username)


@dataclass
class Rule:
    """A threshold or percent-change rule on a single metric."""

    ruleId: int = 0
    metricId: str = ""
    type: RuleType = RuleType.Threshold
    threshold: float = 0.0
    percentChange: float = 0.0
    windowMinutes: int = 0
    state: RuleState = RuleState.Armed
    username: str = ""
    direction: str = "above"
    baselineValue: Optional[float] = field(default=None, repr=False, compare=False)

    def validate(self) -> None:
        """Validate the rule definition, raising :class:`ValidationError`."""
        if not isinstance(self.metricId, str) or not self.metricId.strip():
            raise ValidationError("metricId is required")
        if "," in self.metricId:
            raise ValidationError(
                "a rule must reference exactly one metric; combined weather and "
                "stock conditions are not supported"
            )
        if not isinstance(self.type, RuleType):
            raise ValidationError("type must be a RuleType")
        if self.type is RuleType.Threshold:
            if not _is_number(self.threshold):
                raise ValidationError("threshold must be numeric")
            if self.direction not in ("above", "below"):
                raise ValidationError("direction must be 'above' or 'below'")
        else:
            if not _is_number(self.percentChange) or float(self.percentChange) <= 0:
                raise ValidationError("percentChange must be greater than 0")
            if (
                isinstance(self.windowMinutes, bool)
                or not isinstance(self.windowMinutes, int)
                or self.windowMinutes <= 0
            ):
                raise ValidationError("windowMinutes must be a positive integer")

    def evaluate(self, measurement: "Measurement") -> None:
        """Update this rule's state for the given measurement."""
        if measurement.state is MeasurementState.Stale:
            return
        engine = RuleEngine()
        condition = engine.evaluate(self, measurement)
        if condition and self.state is RuleState.Armed:
            self.state = RuleState.Triggered
        elif not condition and self.state is RuleState.Triggered:
            engine.rearm(self)


@dataclass
class Metric:
    """A single measurable series (e.g. temperature in Zurich)."""

    metricId: str
    kind: str
    location: str
    unit: str
    _latest: Optional["Measurement"] = field(default=None, repr=False, compare=False)

    def latestMeasurement(self) -> Optional["Measurement"]:
        return self._latest


@dataclass
class Measurement:
    """A value collected for a metric at a point in time."""

    measurementId: int = 0
    value: float = 0.0
    collectedAt: str = field(default_factory=utcnow)
    state: MeasurementState = MeasurementState.Fresh
    metricId: str = ""

    def isStale(self) -> bool:
        return self.state is MeasurementState.Stale


@dataclass
class Event:
    """A measurement event travelling through the SQLite event queue."""

    eventId: int = 0
    eventType: str = "measurement"
    status: EventStatus = EventStatus.Pending
    processedAt: Optional[str] = None
    createdAt: str = field(default_factory=utcnow)
    payload: Dict[str, Any] = field(default_factory=dict)

    def markProcessed(self) -> None:
        self.status = EventStatus.Processed
        self.processedAt = utcnow()


@dataclass
class Alert:
    """An alert produced when a rule crosses from false to true."""

    alertId: int = 0
    triggerValue: float = 0.0
    triggeredAt: str = field(default_factory=utcnow)
    status: AlertStatus = AlertStatus.Pending
    ruleId: int = 0
    username: str = ""
    metricId: str = ""
    measurementAt: str = ""

    def markDelivered(self) -> None:
        self.status = AlertStatus.Delivered


# ---------------------------------------------------------------------------
# provider adapters
# ---------------------------------------------------------------------------
class ProviderAdapter:
    """Interface every metric provider must implement."""

    def fetch(self, metricId: str) -> Measurement:  # pragma: no cover - interface
        raise NotImplementedError

    def metricIds(self) -> List[str]:  # pragma: no cover - interface
        raise NotImplementedError


class SimulatedWeatherProvider(ProviderAdapter):
    """Random-walk weather provider for five cities (no network calls)."""

    CITIES = ("Zurich", "London", "New York", "Tokyo", "Sydney")
    KINDS = ("temperature", "wind")
    UNITS = {"temperature": "C", "wind": "km/h"}
    BASE = {"temperature": 15.0, "wind": 12.0}
    STEP = {"temperature": 1.5, "wind": 2.0}

    def __init__(self, failureRate: float = 0.0, rng: Optional[random.Random] = None) -> None:
        self.failureRate = max(0.0, min(1.0, float(failureRate)))
        self._rng = rng if rng is not None else random.Random()
        self._values: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._metricIds = [
            f"weather:{city}:{kind}" for city in self.CITIES for kind in self.KINDS
        ]
        self._metricIdSet = set(self._metricIds)

    def metricIds(self) -> List[str]:
        return list(self._metricIds)

    def fetch(self, metricId: str) -> Measurement:
        if metricId not in self._metricIdSet:
            raise ValidationError(f"unknown weather metric: {metricId}")
        if self._rng.random() < self.failureRate:
            raise ProviderError(f"simulated weather provider failure for {metricId}")
        kind = metricId.split(":")[2]
        with self._lock:
            current = self._values.get(metricId, self.BASE[kind])
            step = self.STEP[kind]
            value = current + self._rng.uniform(-step, step)
            if kind == "wind":
                value = max(0.0, value)
            self._values[metricId] = value
        return Measurement(
            value=round(value, 2),
            collectedAt=utcnow(),
            state=MeasurementState.Fresh,
            metricId=metricId,
        )


class SimulatedStockProvider(ProviderAdapter):
    """Random-walk stock price provider for five symbols (no network calls)."""

    SYMBOLS = ("ABC", "DEF", "GHI", "JKL", "MNO")
    KINDS = ("price",)
    UNITS = {"price": "USD"}
    BASE = {"price": 100.0}
    STEP = {"price": 3.0}

    def __init__(self, failureRate: float = 0.0, rng: Optional[random.Random] = None) -> None:
        self.failureRate = max(0.0, min(1.0, float(failureRate)))
        self._rng = rng if rng is not None else random.Random()
        self._values: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._metricIds = [
            f"stock:{symbol}:{kind}" for symbol in self.SYMBOLS for kind in self.KINDS
        ]
        self._metricIdSet = set(self._metricIds)

    def metricIds(self) -> List[str]:
        return list(self._metricIds)

    def fetch(self, metricId: str) -> Measurement:
        if metricId not in self._metricIdSet:
            raise ValidationError(f"unknown stock metric: {metricId}")
        if self._rng.random() < self.failureRate:
            raise ProviderError(f"simulated stock provider failure for {metricId}")
        kind = metricId.split(":")[2]
        with self._lock:
            current = self._values.get(metricId, self.BASE[kind])
            step = self.STEP[kind]
            value = max(0.01, current + self._rng.uniform(-step, step))
            self._values[metricId] = value
        return Measurement(
            value=round(value, 2),
            collectedAt=utcnow(),
            state=MeasurementState.Fresh,
            metricId=metricId,
        )


# ---------------------------------------------------------------------------
# rule engine
# ---------------------------------------------------------------------------
class RuleEngine:
    """Stateless evaluation of rule conditions against a measurement."""

    def evaluate(self, rule: Rule, measurement: Measurement) -> bool:
        """Return ``True`` when the rule condition currently holds."""
        if measurement.state is MeasurementState.Stale:
            return False
        if rule.type is RuleType.Threshold:
            if rule.direction == "below":
                return float(measurement.value) < float(rule.threshold)
            return float(measurement.value) > float(rule.threshold)
        baseline = rule.baselineValue
        if baseline is None or float(baseline) == 0.0:
            return False
        change = abs(float(measurement.value) - float(baseline)) / abs(float(baseline)) * 100.0
        return change > float(rule.percentChange)

    def hasBaseline(self, rule: Rule) -> bool:
        return rule.baselineValue is not None

    def rearm(self, rule: Rule) -> None:
        rule.state = RuleState.Armed


# ---------------------------------------------------------------------------
# configuration
# ---------------------------------------------------------------------------
def _env_positive_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        logger.warning("invalid %s=%r, using default %s", name, raw, default)
        return default
    if value != value or value in (float("inf"), float("-inf")) or value <= 0:
        logger.warning("invalid %s=%r, using default %s", name, raw, default)
        return default
    return value


def _env_backoff(name: str, default: List[float]) -> List[float]:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return list(default)
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    if len(parts) != 3:
        logger.warning("invalid %s=%r, using default %s", name, raw, default)
        return list(default)
    values: List[float] = []
    for part in parts:
        try:
            value = float(part)
        except (TypeError, ValueError):
            logger.warning("invalid %s=%r, using default %s", name, raw, default)
            return list(default)
        if value != value or value in (float("inf"), float("-inf")) or value < 0:
            logger.warning("invalid %s=%r, using default %s", name, raw, default)
            return list(default)
        values.append(value)
    return values


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        logger.warning("invalid %s=%r, using default %s", name, raw, default)
        return default
    if value <= 0:
        return default
    return value


def _env_rate(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        logger.warning("invalid %s=%r, using default %s", name, raw, default)
        return default
    if value != value or value in (float("inf"), float("-inf")):
        return default
    return max(0.0, min(1.0, value))


@dataclass
class Config:
    """Runtime configuration read from environment variables."""

    collectionInterval: float = 10.0
    retryBackoff: List[float] = field(default_factory=lambda: [1.0, 2.0, 4.0])
    frontendRefresh: float = 10.0
    dbPath: str = "alerts.db"
    port: int = 8000
    failureRate: float = 0.0

    @classmethod
    def load(cls) -> "Config":
        return cls(
            collectionInterval=_env_positive_float("COLLECTION_INTERVAL_SECONDS", 10.0),
            retryBackoff=_env_backoff("RETRY_BACKOFF_SECONDS", [1.0, 2.0, 4.0]),
            frontendRefresh=_env_positive_float("FRONTEND_REFRESH_SECONDS", 10.0),
            dbPath=(os.environ.get("DB_PATH") or "alerts.db").strip() or "alerts.db",
            port=_env_int("PORT", 8000),
            failureRate=_env_rate("FAILURE_RATE", 0.0),
        )
