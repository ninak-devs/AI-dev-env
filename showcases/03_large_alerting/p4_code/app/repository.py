"""SQLite persistence layer: :class:`Repository` and :class:`EventQueue`."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional

from .models import (
    Alert,
    AlertStatus,
    Event,
    EventStatus,
    Measurement,
    MeasurementState,
    Metric,
    NotFoundError,
    Rule,
    RuleState,
    RuleType,
    SimulatedStockProvider,
    SimulatedWeatherProvider,
    User,
    ValidationError,
    utcnow,
)

logger = logging.getLogger(__name__)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    createdAt TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metrics (
    metricId TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    location TEXT NOT NULL,
    unit TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rules (
    ruleId INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    metricId TEXT NOT NULL,
    type TEXT NOT NULL,
    threshold REAL NOT NULL DEFAULT 0,
    percentChange REAL NOT NULL DEFAULT 0,
    windowMinutes INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'Armed',
    direction TEXT NOT NULL DEFAULT 'above'
);
CREATE INDEX IF NOT EXISTS idx_rules_metric ON rules(metricId);
CREATE INDEX IF NOT EXISTS idx_rules_user ON rules(username);

CREATE TABLE IF NOT EXISTS measurements (
    measurementId INTEGER PRIMARY KEY AUTOINCREMENT,
    metricId TEXT NOT NULL,
    value REAL NOT NULL,
    collectedAt TEXT NOT NULL,
    state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_measurements_metric_time
    ON measurements(metricId, collectedAt);

CREATE TABLE IF NOT EXISTS events (
    eventId INTEGER PRIMARY KEY AUTOINCREMENT,
    eventType TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending',
    processedAt TEXT,
    createdAt TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_events_status ON events(status, eventId);

CREATE TABLE IF NOT EXISTS alerts (
    alertId INTEGER PRIMARY KEY AUTOINCREMENT,
    ruleId INTEGER NOT NULL,
    username TEXT NOT NULL,
    metricId TEXT NOT NULL,
    triggerValue REAL NOT NULL,
    triggeredAt TEXT NOT NULL,
    measurementAt TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Delivered'))
);
CREATE INDEX IF NOT EXISTS idx_alerts_user ON alerts(username, alertId);
"""


_BUSY_TIMEOUT_MS = 30000
_RETRY_ATTEMPTS = 10


def _isLockError(exc: sqlite3.OperationalError) -> bool:
    message = str(exc).lower()
    return "locked" in message or "busy" in message


def _executescriptWithRetry(conn: sqlite3.Connection, script: str) -> None:
    """Run a schema script, retrying while another process holds the lock."""
    delay = 0.05
    for attempt in range(_RETRY_ATTEMPTS):
        try:
            conn.executescript(script)
            return
        except sqlite3.OperationalError as exc:
            if attempt == _RETRY_ATTEMPTS - 1 or not _isLockError(exc):
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)


class _SqliteStore:
    """Shared connection handling for the SQLite backed stores."""

    def __init__(self, dbPath: str) -> None:
        if not isinstance(dbPath, str) or not dbPath.strip():
            raise ValidationError("dbPath must be a non-empty string")
        self.dbPath = dbPath
        directory = os.path.dirname(os.path.abspath(dbPath))
        if directory:
            os.makedirs(directory, exist_ok=True)

    @staticmethod
    def _enableWal(conn: sqlite3.Connection) -> None:
        """Switch to WAL mode, waiting for the lock if another process holds it."""
        delay = 0.05
        for attempt in range(_RETRY_ATTEMPTS):
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                return
            except sqlite3.OperationalError as exc:
                if attempt == _RETRY_ATTEMPTS - 1 or not _isLockError(exc):
                    raise
                time.sleep(delay)
                delay = min(delay * 2, 1.0)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.dbPath, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
            self._enableWal(conn)
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


class Repository(_SqliteStore):
    """Stores users, metrics, rules, measurements and alerts."""

    def __init__(self, dbPath: str = "alerts.db") -> None:
        super().__init__(dbPath)
        self._initSchema()

    # -- schema ------------------------------------------------------------
    def _initSchema(self) -> None:
        with self.connect() as conn:
            _executescriptWithRetry(conn, _SCHEMA)
        self._seedMetrics()

    def _seedMetrics(self) -> None:
        weather = SimulatedWeatherProvider()
        stocks = SimulatedStockProvider()
        rows: List[tuple] = []
        for metricId in weather.metricIds():
            _, city, kind = metricId.split(":")
            rows.append((metricId, kind, city, weather.UNITS[kind]))
        for metricId in stocks.metricIds():
            _, symbol, kind = metricId.split(":")
            rows.append((metricId, kind, symbol, stocks.UNITS[kind]))
        with self.connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO metrics(metricId, kind, location, unit) "
                "VALUES (?, ?, ?, ?)",
                rows,
            )

    # -- users -------------------------------------------------------------
    def createUser(self, username: str) -> User:
        if not isinstance(username, str) or not username.strip():
            raise ValidationError("username is required")
        username = username.strip()
        if len(username) > 64:
            raise ValidationError("username must be at most 64 characters")
        user = User(username=username)
        with self.connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users(username, createdAt) VALUES (?, ?)",
                (user.username, user.createdAt),
            )
            row = conn.execute(
                "SELECT username, createdAt FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        return User(username=row["username"], createdAt=row["createdAt"])

    def getUser(self, username: str) -> Optional[User]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT username, createdAt FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        if row is None:
            return None
        return User(username=row["username"], createdAt=row["createdAt"])

    def listUsers(self) -> List[User]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT username, createdAt FROM users ORDER BY username"
            ).fetchall()
        return [User(username=r["username"], createdAt=r["createdAt"]) for r in rows]

    def deleteUser(self, username: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM alerts WHERE username = ?", (username,))
            conn.execute("DELETE FROM rules WHERE username = ?", (username,))
            cursor = conn.execute("DELETE FROM users WHERE username = ?", (username,))
            if cursor.rowcount == 0:
                raise NotFoundError(f"user not found: {username}")

    # -- metrics -----------------------------------------------------------
    def findMetric(self, metricId: str) -> Optional[Metric]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT metricId, kind, location, unit FROM metrics WHERE metricId = ?",
                (metricId,),
            ).fetchone()
        if row is None:
            return None
        return Metric(
            metricId=row["metricId"],
            kind=row["kind"],
            location=row["location"],
            unit=row["unit"],
        )

    def listMetrics(self) -> List[Metric]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT metricId, kind, location, unit FROM metrics ORDER BY metricId"
            ).fetchall()
            metrics: List[Metric] = []
            for row in rows:
                metric = Metric(
                    metricId=row["metricId"],
                    kind=row["kind"],
                    location=row["location"],
                    unit=row["unit"],
                )
                metric._latest = self._latestMeasurement(conn, metric.metricId)
                metrics.append(metric)
        return metrics

    # -- measurements ------------------------------------------------------
    def saveMeasurement(self, measurement: Measurement) -> Measurement:
        if not isinstance(measurement, Measurement):
            raise ValidationError("measurement must be a Measurement")
        if not measurement.metricId:
            raise ValidationError("measurement.metricId is required")
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO measurements(metricId, value, collectedAt, state) "
                "VALUES (?, ?, ?, ?)",
                (
                    measurement.metricId,
                    float(measurement.value),
                    measurement.collectedAt,
                    measurement.state.value,
                ),
            )
            measurement.measurementId = int(cursor.lastrowid)
        return measurement

    def getMeasurement(self, measurementId: int) -> Optional[Measurement]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM measurements WHERE measurementId = ?",
                (int(measurementId),),
            ).fetchone()
        return self._rowToMeasurement(row) if row is not None else None

    def latestMeasurement(self, metricId: str) -> Optional[Measurement]:
        with self.connect() as conn:
            return self._latestMeasurement(conn, metricId)

    @staticmethod
    def _latestMeasurement(conn: sqlite3.Connection, metricId: str) -> Optional[Measurement]:
        row = conn.execute(
            "SELECT * FROM measurements WHERE metricId = ? "
            "ORDER BY collectedAt DESC, measurementId DESC LIMIT 1",
            (metricId,),
        ).fetchone()
        if row is None:
            return None
        return Repository._rowToMeasurement(row)

    def measurementAtOrBefore(self, metricId: str, isoTime: str) -> Optional[Measurement]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM measurements WHERE metricId = ? AND collectedAt <= ? "
                "AND state = 'Fresh' ORDER BY collectedAt DESC, measurementId DESC LIMIT 1",
                (metricId, isoTime),
            ).fetchone()
        return self._rowToMeasurement(row) if row is not None else None

    @staticmethod
    def _rowToMeasurement(row: sqlite3.Row) -> Measurement:
        return Measurement(
            measurementId=int(row["measurementId"]),
            value=float(row["value"]),
            collectedAt=row["collectedAt"],
            state=MeasurementState(row["state"]),
            metricId=row["metricId"],
        )

    # -- rules -------------------------------------------------------------
    def saveRule(self, rule: Rule) -> Rule:
        if not isinstance(rule, Rule):
            raise ValidationError("rule must be a Rule")
        rule.validate()
        if self.findMetric(rule.metricId) is None:
            raise ValidationError(f"unknown metric: {rule.metricId}")
        with self.connect() as conn:
            if rule.ruleId:
                cursor = conn.execute(
                    "UPDATE rules SET username = ?, metricId = ?, type = ?, threshold = ?, "
                    "percentChange = ?, windowMinutes = ?, state = ?, direction = ? "
                    "WHERE ruleId = ?",
                    (
                        rule.username,
                        rule.metricId,
                        rule.type.value,
                        float(rule.threshold),
                        float(rule.percentChange),
                        int(rule.windowMinutes),
                        rule.state.value,
                        rule.direction,
                        int(rule.ruleId),
                    ),
                )
                if cursor.rowcount == 0:
                    raise NotFoundError(f"rule not found: {rule.ruleId}")
            else:
                cursor = conn.execute(
                    "INSERT INTO rules(username, metricId, type, threshold, percentChange, "
                    "windowMinutes, state, direction) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        rule.username,
                        rule.metricId,
                        rule.type.value,
                        float(rule.threshold),
                        float(rule.percentChange),
                        int(rule.windowMinutes),
                        rule.state.value,
                        rule.direction,
                    ),
                )
                rule.ruleId = int(cursor.lastrowid)
        return rule

    def getRule(self, ruleId: int) -> Optional[Rule]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM rules WHERE ruleId = ?", (int(ruleId),)
            ).fetchone()
        return self._rowToRule(row) if row is not None else None

    def listRules(self, username: Optional[str] = None) -> List[Rule]:
        sql = "SELECT * FROM rules"
        params: tuple = ()
        if username:
            sql += " WHERE username = ?"
            params = (username,)
        sql += " ORDER BY ruleId"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._rowToRule(row) for row in rows]

    def listRulesForMetric(self, metricId: str) -> List[Rule]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM rules WHERE metricId = ? ORDER BY ruleId", (metricId,)
            ).fetchall()
        return [self._rowToRule(row) for row in rows]

    def updateRuleState(self, ruleId: int, state: RuleState) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE rules SET state = ? WHERE ruleId = ?",
                (state.value, int(ruleId)),
            )

    def deleteRule(self, ruleId: int) -> None:
        with self.connect() as conn:
            cursor = conn.execute("DELETE FROM rules WHERE ruleId = ?", (int(ruleId),))
            if cursor.rowcount == 0:
                raise NotFoundError(f"rule not found: {ruleId}")

    @staticmethod
    def _rowToRule(row: sqlite3.Row) -> Rule:
        return Rule(
            ruleId=int(row["ruleId"]),
            metricId=row["metricId"],
            type=RuleType(row["type"]),
            threshold=float(row["threshold"]),
            percentChange=float(row["percentChange"]),
            windowMinutes=int(row["windowMinutes"]),
            state=RuleState(row["state"]),
            username=row["username"],
            direction=row["direction"],
        )

    # -- alerts ------------------------------------------------------------
    def saveAlert(self, alert: Alert) -> Alert:
        if not isinstance(alert, Alert):
            raise ValidationError("alert must be an Alert")
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO alerts(ruleId, username, metricId, triggerValue, triggeredAt, "
                "measurementAt, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    int(alert.ruleId),
                    alert.username,
                    alert.metricId,
                    float(alert.triggerValue),
                    alert.triggeredAt,
                    alert.measurementAt,
                    alert.status.value,
                ),
            )
            alert.alertId = int(cursor.lastrowid)
        return alert

    def listAlerts(self, username: str) -> List[Alert]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM alerts WHERE username = ? ORDER BY alertId DESC",
                (username,),
            ).fetchall()
        return [self._rowToAlert(row) for row in rows]

    def markAlertDelivered(self, alertId: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE alerts SET status = 'Delivered' WHERE alertId = ?",
                (int(alertId),),
            )

    def markAlertsDelivered(self, username: str) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE alerts SET status = 'Delivered' WHERE username = ? AND status = 'Pending'",
                (username,),
            )
            return int(cursor.rowcount)

    @staticmethod
    def _rowToAlert(row: sqlite3.Row) -> Alert:
        return Alert(
            alertId=int(row["alertId"]),
            triggerValue=float(row["triggerValue"]),
            triggeredAt=row["triggeredAt"],
            status=AlertStatus(row["status"]),
            ruleId=int(row["ruleId"]),
            username=row["username"],
            metricId=row["metricId"],
            measurementAt=row["measurementAt"],
        )

    # -- retention ---------------------------------------------------------
    def purgeExpired(self) -> Dict[str, int]:
        now = datetime.now(timezone.utc)
        measurementCutoff = (now - timedelta(hours=24)).isoformat()
        alertCutoff = (now - timedelta(days=30)).isoformat()
        with self.connect() as conn:
            measurements = conn.execute(
                "DELETE FROM measurements WHERE collectedAt < ?", (measurementCutoff,)
            ).rowcount
            alerts = conn.execute(
                "DELETE FROM alerts WHERE triggeredAt < ?", (alertCutoff,)
            ).rowcount
        return {"measurements": int(measurements), "alerts": int(alerts)}


class EventQueue(_SqliteStore):
    """At-least-once event queue stored in the shared SQLite database."""

    def __init__(self, dbPath: str = "alerts.db") -> None:
        super().__init__(dbPath)
        with self.connect() as conn:
            _executescriptWithRetry(conn, _SCHEMA)

    def enqueue(self, event: Event) -> Event:
        if not isinstance(event, Event):
            raise ValidationError("event must be an Event")
        payload = json.dumps(event.payload or {})
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO events(eventType, status, processedAt, createdAt, payload) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    event.eventType,
                    event.status.value,
                    event.processedAt,
                    event.createdAt,
                    payload,
                ),
            )
            event.eventId = int(cursor.lastrowid)
        return event

    def dequeuePending(self) -> Optional[Event]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM events WHERE status = 'Pending' ORDER BY eventId LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        return Event(
            eventId=int(row["eventId"]),
            eventType=row["eventType"],
            status=EventStatus(row["status"]),
            processedAt=row["processedAt"],
            createdAt=row["createdAt"],
            payload=payload,
        )

    def markProcessed(self, eventId: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE events SET status = 'Processed', processedAt = ? WHERE eventId = ?",
                (utcnow(), int(eventId)),
            )

    def purgeOlderThan(self, hours: float) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=float(hours))).isoformat()
        with self.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM events WHERE status = 'Processed' AND createdAt < ?",
                (cutoff,),
            )
            return int(cursor.rowcount)
