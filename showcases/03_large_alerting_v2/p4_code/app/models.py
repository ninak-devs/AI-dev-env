from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import List, Optional


class ProviderError(Exception):
    pass


class RuleStatus(Enum):
    Active = "Active"
    Paused = "Paused"
    Deleted = "Deleted"


class AlertStatus(Enum):
    Pending = "Pending"
    Delivered = "Delivered"
    Purged = "Purged"


class QueueEventStatus(Enum):
    Pending = "Pending"
    Consumed = "Consumed"


class StaleStatus(Enum):
    Fresh = "Fresh"
    Stale = "Stale"


class MeasurementStatus(Enum):
    Stored = "Stored"
    Purged = "Purged"


class Operator(Enum):
    Above = "Above"
    Below = "Below"


class Aggregation(Enum):
    Latest = "Latest"
    Average = "Average"


class MetricKind(Enum):
    Weather = "Weather"
    Market = "Market"


class EventType(Enum):
    Measurement = "Measurement"
    Alert = "Alert"


def _uid() -> str:
    return uuid.uuid4().hex


def metric_id(kind: MetricKind, location_or_symbol: str, name: str) -> str:
    return f"{kind.value}:{location_or_symbol}:{name}"


@dataclass
class Condition:
    conditionId: str = field(default_factory=_uid)
    metric: str = ""
    operator: Operator = Operator.Above
    threshold: float = 0.0
    aggregation: Aggregation = Aggregation.Latest
    windowMinutes: int = 5

    def evaluate(self, measurements: List["Measurement"]) -> bool:
        series = sorted(
            (m for m in measurements if m.metric == self.metric),
            key=lambda m: m.collectedAt,
        )
        if not series:
            return False
        if self.aggregation is Aggregation.Latest:
            value = series[-1].value
        else:
            value = sum(m.value for m in series) / len(series)
        if self.operator is Operator.Above:
            return value > self.threshold
        return value < self.threshold


@dataclass
class Rule:
    ruleId: str = field(default_factory=_uid)
    name: str = ""
    status: RuleStatus = RuleStatus.Active
    lastResult: bool = False
    createdAt: datetime = field(default_factory=datetime.utcnow)
    conditions: List[Condition] = field(default_factory=list)

    def evaluate(self, measurement: "Measurement") -> bool:
        return self.isSatisfied([measurement])

    def isSatisfied(self, measurements: List["Measurement"]) -> bool:
        if not self.conditions:
            return False
        return all(c.evaluate(measurements) for c in self.conditions)

    def recordEvaluation(self, result: bool) -> None:
        self.lastResult = result


@dataclass
class Metric:
    metricId: str = ""
    name: str = ""
    kind: MetricKind = MetricKind.Weather
    locationOrSymbol: str = ""
    staleStatus: StaleStatus = StaleStatus.Fresh

    def markStale(self) -> None:
        self.staleStatus = StaleStatus.Stale

    def clearStale(self) -> None:
        self.staleStatus = StaleStatus.Fresh


@dataclass
class Measurement:
    measurementId: str = field(default_factory=_uid)
    metric: str = ""
    value: float = 0.0
    sourceTimestamp: datetime = field(default_factory=datetime.utcnow)
    collectedAt: datetime = field(default_factory=datetime.utcnow)
    staleFlag: StaleStatus = StaleStatus.Fresh
    status: MeasurementStatus = MeasurementStatus.Stored

    def isWithinWindow(self, windowMinutes: int) -> bool:
        return self.collectedAt >= datetime.utcnow() - timedelta(minutes=windowMinutes)


@dataclass
class Alert:
    alertId: str = field(default_factory=_uid)
    ruleId: str = ""
    metric: str = ""
    observedValue: float = 0.0
    threshold: float = 0.0
    triggeredAt: datetime = field(default_factory=datetime.utcnow)
    status: AlertStatus = AlertStatus.Pending

    def deliver(self) -> None:
        self.status = AlertStatus.Delivered


@dataclass
class QueueEvent:
    eventId: str = field(default_factory=_uid)
    eventType: EventType = EventType.Measurement
    payload: str = ""
    status: QueueEventStatus = QueueEventStatus.Pending
    createdAt: datetime = field(default_factory=datetime.utcnow)
    consumedAt: Optional[datetime] = None

    def markConsumed(self) -> None:
        self.status = QueueEventStatus.Consumed
        self.consumedAt = datetime.utcnow()


def condition_to_dict(condition: Condition) -> dict:
    return {
        "conditionId": condition.conditionId,
        "metric": condition.metric,
        "operator": condition.operator.value,
        "threshold": condition.threshold,
        "aggregation": condition.aggregation.value,
        "windowMinutes": condition.windowMinutes,
    }


def condition_from_dict(data: dict) -> Condition:
    return Condition(
        conditionId=data["conditionId"],
        metric=data["metric"],
        operator=Operator(data["operator"]),
        threshold=float(data["threshold"]),
        aggregation=Aggregation(data["aggregation"]),
        windowMinutes=int(data["windowMinutes"]),
    )
