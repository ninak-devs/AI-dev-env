import json
import random
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import List, Optional

from .models import (
    Aggregation,
    Alert,
    Condition,
    EventType,
    Measurement,
    MeasurementStatus,
    MetricKind,
    Operator,
    ProviderError,
    QueueEvent,
    Rule,
    RuleStatus,
    StaleStatus,
    condition_to_dict,
    metric_id,
)
from .repository import (
    AlertRepository,
    EventQueue,
    MeasurementRepository,
    RuleRepository,
)


def _measurement_to_payload(m: Measurement) -> dict:
    return {
        "measurementId": m.measurementId,
        "metric": m.metric,
        "value": m.value,
        "sourceTimestamp": m.sourceTimestamp.isoformat(),
        "collectedAt": m.collectedAt.isoformat(),
        "staleFlag": m.staleFlag.value,
        "status": m.status.value,
    }


def _measurement_from_payload(d: dict) -> Measurement:
    return Measurement(
        measurementId=d["measurementId"],
        metric=d["metric"],
        value=float(d["value"]),
        sourceTimestamp=datetime.fromisoformat(d["sourceTimestamp"]),
        collectedAt=datetime.fromisoformat(d["collectedAt"]),
        staleFlag=StaleStatus(d["staleFlag"]),
        status=MeasurementStatus(d["status"]),
    )


def _rule_to_dict(rule: Rule) -> dict:
    return {
        "ruleId": rule.ruleId,
        "name": rule.name,
        "status": rule.status.value,
        "lastResult": rule.lastResult,
        "createdAt": rule.createdAt.isoformat(),
        "conditions": [condition_to_dict(c) for c in rule.conditions],
    }


def validate_rule_payload(payload) -> List[Condition]:
    if not isinstance(payload, dict):
        raise ValueError("rule payload must be a JSON object")
    if str(payload.get("logic", "AND")).upper() != "AND":
        raise ValueError("only AND combination is supported")
    raw = payload.get("conditions")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2:
        raise ValueError("a rule must have one or two conditions")
    conditions = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each condition must be a JSON object")
        metric = str(item.get("metric") or "").strip()
        if not metric:
            raise ValueError("condition metric is required")
        op = str(item.get("operator") or "").lower()
        if op not in ("above", "below"):
            raise ValueError("operator must be above or below")
        agg = str(item.get("aggregation") or "latest").lower()
        if agg not in ("latest", "average"):
            raise ValueError("aggregation must be latest or average")
        try:
            window = int(item.get("windowMinutes", 5))
        except (TypeError, ValueError):
            raise ValueError("windowMinutes must be an integer")
        if agg == "average" and not 5 <= window <= 60:
            raise ValueError("average window must be between 5 and 60 minutes")
        try:
            threshold = float(item["threshold"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("condition threshold must be a number")
        conditions.append(
            Condition(
                metric=metric,
                operator=Operator.Above if op == "above" else Operator.Below,
                threshold=threshold,
                aggregation=Aggregation.Latest if agg == "latest" else Aggregation.Average,
                windowMinutes=window,
            )
        )
    return conditions


class ProviderAdapter:
    metricIds: List[str] = []

    def fetchMeasurements(self) -> List[Measurement]:
        raise NotImplementedError


class SimulatedWeatherProvider(ProviderAdapter):
    LOCATIONS = ("Zurich", "Berlin", "London")
    METRICS = ("temperature", "wind")

    def __init__(self, locations=None, fail: bool = False):
        self.locations = list(locations or self.LOCATIONS)
        self.fail = fail
        self.metricIds = [
            metric_id(MetricKind.Weather, loc, name)
            for loc in self.locations
            for name in self.METRICS
        ]

    def fetchMeasurements(self) -> List[Measurement]:
        if self.fail:
            raise ProviderError("weather provider unavailable")
        now = datetime.utcnow()
        out = []
        for loc in self.locations:
            for name in self.METRICS:
                base = 20.0 if name == "temperature" else 10.0
                out.append(
                    Measurement(
                        metric=metric_id(MetricKind.Weather, loc, name),
                        value=round(base + random.uniform(-5.0, 5.0), 2),
                        sourceTimestamp=now,
                        collectedAt=now,
                    )
                )
        return out


class SimulatedMarketProvider(ProviderAdapter):
    SYMBOLS = ("AAPL", "MSFT", "GOOG", "AMZN", "TSLA")

    def __init__(self, symbols=None, fail: bool = False):
        self.symbols = list(symbols or self.SYMBOLS)
        self.fail = fail
        self.metricIds = [metric_id(MetricKind.Market, s, "price") for s in self.symbols]

    def fetchMeasurements(self) -> List[Measurement]:
        if self.fail:
            raise ProviderError("market provider unavailable")
        now = datetime.utcnow()
        return [
            Measurement(
                metric=metric_id(MetricKind.Market, s, "price"),
                value=round(100.0 + random.uniform(-20.0, 20.0), 2),
                sourceTimestamp=now,
                collectedAt=now,
            )
            for s in self.symbols
        ]


class CollectorWorker:
    def __init__(
        self,
        providers,
        measurementRepo: MeasurementRepository,
        eventQueue: EventQueue,
        collectionInterval: float = 5.0,
        retryBackoff: float = 0.5,
        retries: int = 3,
    ):
        self.providers = list(providers)
        self.measurementRepo = measurementRepo
        self.eventQueue = eventQueue
        self.collectionInterval = collectionInterval
        self.retryBackoff = retryBackoff
        self.retries = retries

    def run(self) -> None:
        while True:
            try:
                self.collectCycle()
            except Exception:
                pass
            time.sleep(self.collectionInterval)

    def collectCycle(self) -> None:
        for provider in self.providers:
            self._collectProvider(provider)

    def _collectProvider(self, provider: ProviderAdapter) -> None:
        measurements = None
        for attempt in range(self.retries):
            try:
                measurements = provider.fetchMeasurements()
                break
            except Exception:
                if attempt < self.retries - 1:
                    time.sleep(self.retryBackoff)
        if measurements is None:
            for mid in provider.metricIds:
                self.measurementRepo.markMetricStale(mid)
            return
        for measurement in measurements:
            self.measurementRepo.markMetricFresh(measurement.metric)
            measurement.staleFlag = StaleStatus.Fresh
            self.measurementRepo.save(measurement)
            self.publishMeasurement(measurement)

    def publishMeasurement(self, measurement: Measurement) -> None:
        self.eventQueue.enqueue(
            QueueEvent(
                eventType=EventType.Measurement,
                payload=json.dumps(_measurement_to_payload(measurement)),
            )
        )


class EvaluatorWorker:
    def __init__(
        self,
        eventQueue: EventQueue,
        ruleRepo: RuleRepository,
        measurementRepo: MeasurementRepository,
        alertRepo: AlertRepository,
        pollInterval: float = 1.0,
        scheduler: Optional["Scheduler"] = None,
    ):
        self.eventQueue = eventQueue
        self.ruleRepo = ruleRepo
        self.measurementRepo = measurementRepo
        self.alertRepo = alertRepo
        self.pollInterval = pollInterval
        self.scheduler = scheduler

    def run(self) -> None:
        last_purge = time.monotonic()
        while True:
            try:
                self.consumeEvents()
                if self.scheduler is not None:
                    if time.monotonic() - last_purge >= self.scheduler.purgeInterval:
                        self.scheduler.purgeCycle()
                        last_purge = time.monotonic()
            except Exception:
                pass
            time.sleep(self.pollInterval)

    def consumeEvents(self) -> None:
        while True:
            event = self.eventQueue.dequeue(EventType.Measurement)
            if event is None:
                return
            try:
                self._process(event)
            finally:
                self.eventQueue.markConsumed(event)

    def _process(self, event: QueueEvent) -> None:
        measurement = _measurement_from_payload(json.loads(event.payload))
        if measurement.staleFlag is StaleStatus.Stale:
            return
        for rule in self.ruleRepo.findActive(measurement.metric):
            result = self.evaluateRule(rule, measurement)
            if result and not rule.lastResult:
                alert = Alert(
                    ruleId=rule.ruleId,
                    metric=measurement.metric,
                    observedValue=measurement.value,
                    threshold=rule.conditions[0].threshold,
                    triggeredAt=measurement.collectedAt,
                )
                self.alertRepo.save(alert)
                self.eventQueue.enqueue(
                    QueueEvent(
                        eventType=EventType.Alert,
                        payload=json.dumps({"alertId": alert.alertId}),
                    )
                )
            self.ruleRepo.updateLastResult(rule.ruleId, result)
            rule.recordEvaluation(result)

    def evaluateRule(self, rule: Rule, measurement: Measurement) -> bool:
        series: List[Measurement] = []
        for condition in rule.conditions:
            if condition.aggregation is Aggregation.Average:
                series.extend(
                    self.measurementRepo.findWindow(condition.metric, condition.windowMinutes)
                )
            else:
                latest = self.measurementRepo.findWindow(condition.metric, 48 * 60)
                if latest:
                    series.append(latest[-1])
        return rule.isSatisfied(series)


class Scheduler:
    def __init__(
        self,
        collectionInterval: float = 5.0,
        pollInterval: float = 1.0,
        retryBackoff: float = 0.5,
        purgeInterval: float = 60.0,
        webAlertPollInterval: float = 1.0,
        collector: Optional[CollectorWorker] = None,
        evaluator: Optional[EvaluatorWorker] = None,
        measurementRepo: Optional[MeasurementRepository] = None,
        alertRepo: Optional[AlertRepository] = None,
    ):
        self.collectionInterval = collectionInterval
        self.pollInterval = pollInterval
        self.retryBackoff = retryBackoff
        self.purgeInterval = purgeInterval
        self.webAlertPollInterval = webAlertPollInterval
        self.collector = collector
        self.evaluator = evaluator
        self.measurementRepo = measurementRepo
        self.alertRepo = alertRepo

    def tick(self) -> None:
        if self.collector is not None:
            self.collector.collectCycle()
        if self.evaluator is not None:
            self.evaluator.consumeEvents()

    def purgeCycle(self) -> None:
        if self.measurementRepo is not None:
            self.measurementRepo.purgeOlderThan(48)
        if self.alertRepo is not None:
            self.alertRepo.purgeOlderThan(30)


class AlertWebServer:
    def __init__(
        self,
        ruleRepo: RuleRepository,
        measurementRepo: MeasurementRepository,
        alertRepo: AlertRepository,
        eventQueue: EventQueue,
        host: str = "0.0.0.0",
        port: int = 8000,
        alertPollInterval: float = 1.0,
    ):
        self.ruleRepo = ruleRepo
        self.measurementRepo = measurementRepo
        self.alertRepo = alertRepo
        self.eventQueue = eventQueue
        self.host = host
        self.port = port
        self.alertPollInterval = alertPollInterval

    def serve(self) -> None:
        threading.Thread(target=self._deliverLoop, daemon=True).start()
        httpd = ThreadingHTTPServer((self.host, self.port), _make_handler(self))
        httpd.serve_forever()

    def _deliverLoop(self) -> None:
        while True:
            try:
                self.deliverPendingAlerts()
            except Exception:
                pass
            time.sleep(self.alertPollInterval)

    def deliverPendingAlerts(self) -> None:
        while True:
            event = self.eventQueue.dequeue(EventType.Alert)
            if event is None:
                return
            try:
                alert = Alert(alertId=json.loads(event.payload)["alertId"])
                self.alertRepo.markDelivered(alert)
            finally:
                self.eventQueue.markConsumed(event)

    def handleRuleRequest(self, method: str = "GET", path: str = "/rules", body=None):
        if method == "GET":
            return 200, {"rules": [_rule_to_dict(r) for r in self.ruleRepo.findVisible(None)]}
        if method == "POST":
            parts = [part for part in path.split("/") if part]
            if len(parts) == 3 and parts[0] == "rules" and parts[2] in ("pause", "resume"):
                rule_id = parts[1]
                status = RuleStatus.Paused if parts[2] == "pause" else RuleStatus.Active
                self.ruleRepo.updateStatus(rule_id, status)
                rule = self.ruleRepo.findById(rule_id)
                return (200, _rule_to_dict(rule)) if rule is not None else (404, {"error": "rule not found"})
            conditions = validate_rule_payload(body)
            rule = Rule(name=str((body or {}).get("name") or "rule"), conditions=conditions)
            self.ruleRepo.save(rule)
            return 201, _rule_to_dict(rule)
        if method == "PUT":
            rule_id = path.rstrip("/").split("/")[-1]
            conditions = validate_rule_payload(body)
            existing = self.ruleRepo.findById(rule_id)
            status = existing.status if existing is not None else RuleStatus.Active
            raw_status = str((body or {}).get("status") or "").lower()
            if raw_status in ("paused", "pause"):
                status = RuleStatus.Paused
            elif raw_status in ("active", "resume"):
                status = RuleStatus.Active
            rule = Rule(
                ruleId=rule_id,
                name=str((body or {}).get("name") or "rule"),
                status=status,
                lastResult=existing.lastResult if existing is not None else False,
                createdAt=existing.createdAt if existing is not None else datetime.utcnow(),
                conditions=conditions,
            )
            self.ruleRepo.save(rule)
            return 200, _rule_to_dict(rule)
        if method == "DELETE":
            rule_id = path.rstrip("/").split("/")[-1]
            self.ruleRepo.delete(rule_id)
            return 204, {}
        return 405, {"error": "method not allowed"}

    def handleMetricsRequest(self):
        metrics = []
        for metric in self.measurementRepo.findCurrentMetrics():
            window = self.measurementRepo.findWindow(metric.metricId, 60)
            metrics.append(
                {
                    "metricId": metric.metricId,
                    "name": metric.name,
                    "kind": metric.kind.value,
                    "locationOrSymbol": metric.locationOrSymbol,
                    "value": window[-1].value if window else None,
                    "stale": metric.staleStatus is StaleStatus.Stale,
                }
            )
        return 200, {"metrics": metrics}

    def handleAlertsRequest(self):
        return 200, {
            "alerts": [
                {
                    "alertId": a.alertId,
                    "ruleId": a.ruleId,
                    "metric": a.metric,
                    "observedValue": a.observedValue,
                    "threshold": a.threshold,
                    "triggeredAt": a.triggeredAt.isoformat(),
                    "status": a.status.value,
                }
                for a in self.alertRepo.findRecent(30)
            ]
        }


def _page(app: AlertWebServer) -> str:
    _, metrics = app.handleMetricsRequest()
    _, alerts = app.handleAlertsRequest()
    _, rules = app.handleRuleRequest("GET", "/rules", None)
    metric_rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            m["metricId"],
            "-" if m["value"] is None else m["value"],
            "data delayed" if m["stale"] else "",
        )
        for m in metrics["metrics"]
    )
    alert_rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            a["ruleId"], a["metric"], a["observedValue"], a["threshold"], a["triggeredAt"]
        )
        for a in alerts["alerts"]
    )
    rule_rows = "".join(
        "<li>{} - {}</li>".format(r["ruleId"], r["name"]) for r in rules["rules"]
    )
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Alerts</title></head><body>"
        "<h1>Metrics</h1><table border='1'><tr><th>Metric</th><th>Value</th>"
        "<th>Status</th></tr>" + metric_rows + "</table>"
        "<h1>Rules</h1><ul>" + rule_rows + "</ul>"
        "<h1>Alert history</h1><table border='1'><tr><th>Rule</th><th>Metric</th>"
        "<th>Value</th><th>Threshold</th><th>Time</th></tr>" + alert_rows + "</table>"
        "</body></html>"
    )


def _make_handler(app: AlertWebServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def _write(self, status, payload, ctype="application/json"):
            if status == 204:
                body = b""
            elif ctype.startswith("application/json"):
                body = json.dumps(payload).encode()
            else:
                body = payload.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError("invalid JSON body") from exc

        def _dispatch(self, method):
            path = self.path.split("?", 1)[0]
            try:
                if method == "GET" and path in ("/", "/index.html"):
                    self._write(200, _page(app), "text/html; charset=utf-8")
                elif method == "GET" and path == "/metrics":
                    self._write(*app.handleMetricsRequest())
                elif method == "GET" and path == "/alerts":
                    self._write(*app.handleAlertsRequest())
                elif path == "/rules" or path.startswith("/rules/"):
                    body = self._body() if method in ("POST", "PUT") else None
                    self._write(*app.handleRuleRequest(method, path, body))
                else:
                    self._write(404, {"error": "not found"})
            except ValueError as exc:
                self._write(400, {"error": str(exc)})
            except Exception as exc:
                self._write(500, {"error": str(exc)})

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler
