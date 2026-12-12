import json
import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional

from .models import (
    Alert,
    AlertStatus,
    EventType,
    Measurement,
    MeasurementStatus,
    Metric,
    MetricKind,
    QueueEvent,
    QueueEventStatus,
    Rule,
    RuleStatus,
    StaleStatus,
    condition_from_dict,
    condition_to_dict,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
  metricId TEXT PRIMARY KEY, name TEXT, kind TEXT,
  locationOrSymbol TEXT, staleStatus TEXT);
CREATE TABLE IF NOT EXISTS measurements (
  measurementId TEXT PRIMARY KEY, metric TEXT, value REAL,
  sourceTimestamp TEXT, collectedAt TEXT, staleFlag TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS rules (
  ruleId TEXT PRIMARY KEY, name TEXT, status TEXT, lastResult INTEGER,
  createdAt TEXT, conditions TEXT);
CREATE TABLE IF NOT EXISTS alerts (
  alertId TEXT PRIMARY KEY, ruleId TEXT, metric TEXT, observedValue REAL,
  threshold REAL, triggeredAt TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS queue (
  eventId TEXT PRIMARY KEY, eventType TEXT, payload TEXT, status TEXT,
  createdAt TEXT, consumedAt TEXT);
CREATE INDEX IF NOT EXISTS idx_measurements_metric ON measurements(metric, collectedAt);
CREATE INDEX IF NOT EXISTS idx_queue_status ON queue(status, eventType);
"""


def _dt(value):
    return datetime.fromisoformat(value) if value else None


def _metric_parts(metric_id: str):
    parts = metric_id.split(":", 2)
    if len(parts) == 3:
        try:
            return MetricKind(parts[0]), parts[1], parts[2]
        except ValueError:
            pass
    return MetricKind.Weather, metric_id, metric_id


class SQLiteAdapter:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.executescript(SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def executescript(self, sql: str) -> None:
        conn = self._connect()
        try:
            conn.executescript(sql)
            conn.commit()
        finally:
            conn.close()

    def execute(self, sql: str, params: Optional[List] = None) -> List:
        conn = self._connect()
        try:
            cur = conn.execute(sql, params or [])
            rows = cur.fetchall() if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()


class RuleRepository:
    def __init__(self, db: SQLiteAdapter):
        self.db = db

    def _row(self, row) -> Rule:
        conditions = [condition_from_dict(d) for d in json.loads(row["conditions"] or "[]")]
        return Rule(
            ruleId=row["ruleId"],
            name=row["name"],
            status=RuleStatus(row["status"]),
            lastResult=bool(row["lastResult"]),
            createdAt=_dt(row["createdAt"]),
            conditions=conditions,
        )

    def save(self, rule: Rule) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO rules VALUES (?,?,?,?,?,?)",
            [
                rule.ruleId,
                rule.name,
                rule.status.value,
                int(rule.lastResult),
                rule.createdAt.isoformat(),
                json.dumps([condition_to_dict(c) for c in rule.conditions]),
            ],
        )

    def findActive(self, metric: Optional[str] = None) -> List[Rule]:
        rows = self.db.execute(
            "SELECT * FROM rules WHERE status=? ORDER BY createdAt",
            [RuleStatus.Active.value],
        )
        rules = [self._row(r) for r in rows]
        if metric is None:
            return rules
        return [r for r in rules if any(c.metric == metric for c in r.conditions)]

    def findVisible(self, metric: Optional[str] = None) -> List[Rule]:
        rows = self.db.execute(
            "SELECT * FROM rules WHERE status<>? ORDER BY createdAt",
            [RuleStatus.Deleted.value],
        )
        rules = [self._row(r) for r in rows]
        if metric is None:
            return rules
        return [r for r in rules if any(c.metric == metric for c in r.conditions)]

    def findById(self, ruleId: str) -> Optional[Rule]:
        rows = self.db.execute("SELECT * FROM rules WHERE ruleId=?", [ruleId])
        return self._row(rows[0]) if rows else None

    def updateStatus(self, ruleId: str, status: RuleStatus) -> None:
        self.db.execute(
            "UPDATE rules SET status=? WHERE ruleId=?", [status.value, ruleId]
        )

    def updateLastResult(self, ruleId: str, result: bool) -> None:
        self.db.execute(
            "UPDATE rules SET lastResult=? WHERE ruleId=?", [int(result), ruleId]
        )

    def delete(self, ruleId: str) -> None:
        self.db.execute(
            "UPDATE rules SET status=? WHERE ruleId=?",
            [RuleStatus.Deleted.value, ruleId],
        )


class MeasurementRepository:
    def __init__(self, db: SQLiteAdapter):
        self.db = db

    def _ensure_metric(self, metric_id: str) -> None:
        kind, location, name = _metric_parts(metric_id)
        self.db.execute(
            "INSERT OR IGNORE INTO metrics VALUES (?,?,?,?,?)",
            [metric_id, name, kind.value, location, StaleStatus.Fresh.value],
        )

    def _row(self, row) -> Measurement:
        return Measurement(
            measurementId=row["measurementId"],
            metric=row["metric"],
            value=row["value"],
            sourceTimestamp=_dt(row["sourceTimestamp"]),
            collectedAt=_dt(row["collectedAt"]),
            staleFlag=StaleStatus(row["staleFlag"]),
            status=MeasurementStatus(row["status"]),
        )

    def save(self, measurement: Measurement) -> None:
        self._ensure_metric(measurement.metric)
        self.db.execute(
            "INSERT OR REPLACE INTO measurements VALUES (?,?,?,?,?,?,?)",
            [
                measurement.measurementId,
                measurement.metric,
                measurement.value,
                measurement.sourceTimestamp.isoformat(),
                measurement.collectedAt.isoformat(),
                measurement.staleFlag.value,
                measurement.status.value,
            ],
        )

    def findWindow(self, metric: str, windowMinutes: int) -> List[Measurement]:
        cutoff = (datetime.utcnow() - timedelta(minutes=windowMinutes)).isoformat()
        rows = self.db.execute(
            "SELECT * FROM measurements WHERE metric=? AND collectedAt>=? AND status=? "
            "ORDER BY collectedAt",
            [metric, cutoff, MeasurementStatus.Stored.value],
        )
        return [self._row(r) for r in rows]

    def findCurrentMetrics(self) -> List[Metric]:
        rows = self.db.execute("SELECT * FROM metrics ORDER BY metricId")
        return [
            Metric(
                metricId=r["metricId"],
                name=r["name"],
                kind=MetricKind(r["kind"]),
                locationOrSymbol=r["locationOrSymbol"],
                staleStatus=StaleStatus(r["staleStatus"]),
            )
            for r in rows
        ]

    def markMetricStale(self, metric: str) -> None:
        self._ensure_metric(metric)
        self.db.execute(
            "UPDATE metrics SET staleStatus=? WHERE metricId=?",
            [StaleStatus.Stale.value, metric],
        )

    def markMetricFresh(self, metric: str) -> None:
        self._ensure_metric(metric)
        self.db.execute(
            "UPDATE metrics SET staleStatus=? WHERE metricId=?",
            [StaleStatus.Fresh.value, metric],
        )

    def purgeOlderThan(self, hours: int) -> None:
        cutoff = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
        self.db.execute("DELETE FROM measurements WHERE collectedAt<?", [cutoff])


class AlertRepository:
    def __init__(self, db: SQLiteAdapter):
        self.db = db

    def _row(self, row) -> Alert:
        return Alert(
            alertId=row["alertId"],
            ruleId=row["ruleId"],
            metric=row["metric"],
            observedValue=row["observedValue"],
            threshold=row["threshold"],
            triggeredAt=_dt(row["triggeredAt"]),
            status=AlertStatus(row["status"]),
        )

    def save(self, alert: Alert) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO alerts VALUES (?,?,?,?,?,?,?)",
            [
                alert.alertId,
                alert.ruleId,
                alert.metric,
                alert.observedValue,
                alert.threshold,
                alert.triggeredAt.isoformat(),
                alert.status.value,
            ],
        )

    def findRecent(self, days: int) -> List[Alert]:
        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
        rows = self.db.execute(
            "SELECT * FROM alerts WHERE triggeredAt>=? ORDER BY triggeredAt DESC",
            [cutoff],
        )
        return [self._row(r) for r in rows]

    def markDelivered(self, alert: Alert) -> None:
        alert.deliver()
        self.db.execute(
            "UPDATE alerts SET status=? WHERE alertId=?",
            [alert.status.value, alert.alertId],
        )

    def purgeOlderThan(self, days: int) -> None:
        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
        self.db.execute("DELETE FROM alerts WHERE triggeredAt<?", [cutoff])


class EventQueue:
    def __init__(self, db: SQLiteAdapter):
        self.db = db

    def _row(self, row) -> QueueEvent:
        return QueueEvent(
            eventId=row["eventId"],
            eventType=EventType(row["eventType"]),
            payload=row["payload"],
            status=QueueEventStatus(row["status"]),
            createdAt=_dt(row["createdAt"]),
            consumedAt=_dt(row["consumedAt"]),
        )

    def enqueue(self, event: QueueEvent) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO queue VALUES (?,?,?,?,?,?)",
            [
                event.eventId,
                event.eventType.value,
                event.payload,
                event.status.value,
                event.createdAt.isoformat(),
                event.consumedAt.isoformat() if event.consumedAt else None,
            ],
        )

    def dequeue(self, eventType: Optional[EventType] = None) -> Optional[QueueEvent]:
        if eventType is None:
            rows = self.db.execute(
                "SELECT * FROM queue WHERE status=? ORDER BY createdAt LIMIT 1",
                [QueueEventStatus.Pending.value],
            )
        else:
            rows = self.db.execute(
                "SELECT * FROM queue WHERE status=? AND eventType=? "
                "ORDER BY createdAt LIMIT 1",
                [QueueEventStatus.Pending.value, eventType.value],
            )
        return self._row(rows[0]) if rows else None

    def markConsumed(self, event: QueueEvent) -> None:
        event.markConsumed()
        self.db.execute(
            "UPDATE queue SET status=?, consumedAt=? WHERE eventId=?",
            [event.status.value, event.consumedAt.isoformat(), event.eventId],
        )
