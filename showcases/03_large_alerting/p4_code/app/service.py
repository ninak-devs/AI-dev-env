"""Business logic: collector worker, evaluator worker and web server."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .models import (
    Alert,
    AlertStatus,
    Config,
    Event,
    Measurement,
    MeasurementState,
    NotFoundError,
    ProviderError,
    ProviderAdapter,
    Rule,
    RuleEngine,
    RuleState,
    RuleType,
    SimulatedStockProvider,
    SimulatedWeatherProvider,
    ValidationError,
    utcnow,
)
from .repository import EventQueue, Repository

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# small conversion helpers used by the HTTP layer
# ---------------------------------------------------------------------------
def _to_float(value: Any, name: str) -> float:
    if value is None or isinstance(value, bool):
        raise ValidationError(f"{name} must be numeric")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be numeric") from None
    if result != result or result in (float("inf"), float("-inf")):
        raise ValidationError(f"{name} must be a finite number")
    return result


def _to_int(value: Any, name: str) -> int:
    if value is None or isinstance(value, bool):
        raise ValidationError(f"{name} must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be an integer") from None


# ---------------------------------------------------------------------------
# collector
# ---------------------------------------------------------------------------
class CollectorWorker:
    """Polls the providers, persists measurements and enqueues events."""

    def __init__(
        self,
        config: Config,
        repository: Repository,
        eventQueue: EventQueue,
        providers: Optional[List[ProviderAdapter]] = None,
    ) -> None:
        self.config = config
        self.collectionInterval = float(config.collectionInterval)
        self.retryBackoff = list(config.retryBackoff)
        self.repository = repository
        self.eventQueue = eventQueue
        self.providers: List[ProviderAdapter] = (
            list(providers)
            if providers is not None
            else [
                SimulatedWeatherProvider(config.failureRate),
                SimulatedStockProvider(config.failureRate),
            ]
        )
        self._providersByMetric: Dict[str, ProviderAdapter] = {}
        for provider in self.providers:
            for metricId in provider.metricIds():
                self._providersByMetric[metricId] = provider
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        logger.info(
            "collector started (interval=%ss, backoff=%s)",
            self.collectionInterval,
            self.retryBackoff,
        )
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.collectOnce()
            except Exception:  # pragma: no cover - defensive
                logger.exception("collector cycle failed")
            elapsed = time.monotonic() - started
            self._stop.wait(max(0.0, self.collectionInterval - elapsed))

    def collectOnce(self) -> None:
        for metricId in list(self._providersByMetric):
            measurement = self.retryFetch(metricId)
            if measurement is None:
                self.markStale(metricId)
                continue
            measurement.metricId = metricId
            measurement.state = MeasurementState.Fresh
            self.repository.saveMeasurement(measurement)
            self.eventQueue.enqueue(
                Event(
                    eventType="measurement",
                    payload={
                        "metricId": metricId,
                        "measurementId": measurement.measurementId,
                        "value": measurement.value,
                        "collectedAt": measurement.collectedAt,
                        "state": measurement.state.value,
                    },
                )
            )

    def retryFetch(self, metricId: str) -> Optional[Measurement]:
        provider = self._providersByMetric.get(metricId)
        if provider is None:
            raise ValidationError(f"unknown metric: {metricId}")
        attempts = 1 + len(self.retryBackoff)
        lastError: Optional[Exception] = None
        for attempt in range(attempts):
            try:
                return provider.fetch(metricId)
            except ProviderError as exc:
                lastError = exc
                logger.warning(
                    "fetch failed for %s (attempt %s/%s): %s",
                    metricId,
                    attempt + 1,
                    attempts,
                    exc,
                )
                if attempt < len(self.retryBackoff):
                    delay = float(self.retryBackoff[attempt])
                    if delay > 0:
                        time.sleep(delay)
        logger.error("giving up on %s after %s attempts: %s", metricId, attempts, lastError)
        return None

    def markStale(self, metricId: str) -> None:
        previous = self.repository.latestMeasurement(metricId)
        value = float(previous.value) if previous is not None else 0.0
        measurement = Measurement(
            value=value,
            collectedAt=utcnow(),
            state=MeasurementState.Stale,
            metricId=metricId,
        )
        self.repository.saveMeasurement(measurement)
        self.eventQueue.enqueue(
            Event(
                eventType="measurement",
                payload={
                    "metricId": metricId,
                    "measurementId": measurement.measurementId,
                    "value": measurement.value,
                    "collectedAt": measurement.collectedAt,
                    "state": measurement.state.value,
                },
            )
        )


# ---------------------------------------------------------------------------
# evaluator
# ---------------------------------------------------------------------------
class EvaluatorWorker:
    """Consumes measurement events, evaluates rules and writes alerts."""

    def __init__(
        self,
        config: Config,
        repository: Repository,
        eventQueue: EventQueue,
        ruleEngine: Optional[RuleEngine] = None,
    ) -> None:
        self.config = config
        self.repository = repository
        self.eventQueue = eventQueue
        self.ruleEngine = ruleEngine if ruleEngine is not None else RuleEngine()
        self.pollInterval = max(0.1, min(1.0, float(config.collectionInterval)))
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        logger.info("evaluator started (poll=%ss)", self.pollInterval)
        while not self._stop.is_set():
            try:
                self._drain()
                self.repository.purgeExpired()
                self.eventQueue.purgeOlderThan(24)
            except Exception:  # pragma: no cover - defensive
                logger.exception("evaluator cycle failed")
            self._stop.wait(self.pollInterval)

    def _drain(self) -> None:
        for _ in range(500):
            event = self.eventQueue.dequeuePending()
            if event is None:
                return
            try:
                self.consumeEvent(event)
            except Exception:
                logger.exception("failed to consume event %s", event.eventId)
                return

    def consumeEvent(self, event: Event) -> None:
        payload = event.payload or {}
        measurement: Optional[Measurement] = None
        measurementId = payload.get("measurementId")
        if measurementId is not None:
            try:
                measurement = self.repository.getMeasurement(int(measurementId))
            except (TypeError, ValueError):
                measurement = None
        if measurement is None:
            metricId = payload.get("metricId")
            if isinstance(metricId, str) and metricId:
                measurement = self.repository.latestMeasurement(metricId)
        if measurement is not None:
            if measurement.state is MeasurementState.Stale:
                logger.info("skipping evaluation for stale metric %s", measurement.metricId)
            else:
                self.evaluateRules(measurement)
                self.rearmRules(measurement)
        self.eventQueue.markProcessed(event.eventId)
        event.markProcessed()

    def evaluateRules(self, measurement: Measurement) -> None:
        if measurement.state is MeasurementState.Stale:
            return
        for rule in self.repository.listRulesForMetric(measurement.metricId):
            if rule.state is not RuleState.Armed:
                continue
            self._attachBaseline(rule, measurement)
            if not self.ruleEngine.evaluate(rule, measurement):
                continue
            alert = Alert(
                ruleId=rule.ruleId,
                username=rule.username,
                metricId=rule.metricId,
                triggerValue=float(measurement.value),
                triggeredAt=utcnow(),
                measurementAt=measurement.collectedAt,
                status=AlertStatus.Pending,
            )
            self.repository.saveAlert(alert)
            rule.state = RuleState.Triggered
            self.repository.updateRuleState(rule.ruleId, rule.state)
            logger.info(
                "alert %s created for rule %s (metric=%s value=%s)",
                alert.alertId,
                rule.ruleId,
                rule.metricId,
                measurement.value,
            )

    def rearmRules(self, measurement: Measurement) -> None:
        if measurement.state is MeasurementState.Stale:
            return
        for rule in self.repository.listRulesForMetric(measurement.metricId):
            if rule.state is not RuleState.Triggered:
                continue
            self._attachBaseline(rule, measurement)
            if not self.ruleEngine.evaluate(rule, measurement):
                self.ruleEngine.rearm(rule)
                self.repository.updateRuleState(rule.ruleId, rule.state)

    def _attachBaseline(self, rule: Rule, measurement: Measurement) -> None:
        if rule.type is not RuleType.PercentChange:
            rule.baselineValue = None
            return
        try:
            collected = datetime.fromisoformat(measurement.collectedAt)
        except ValueError:
            rule.baselineValue = None
            return
        cutoff = (collected - timedelta(minutes=int(rule.windowMinutes))).isoformat()
        baseline = self.repository.measurementAtOrBefore(rule.metricId, cutoff)
        rule.baselineValue = float(baseline.value) if baseline is not None else None


# ---------------------------------------------------------------------------
# web server
# ---------------------------------------------------------------------------
_FRONTEND_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Weather &amp; Stock Alerts</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; margin: 0; padding: 1rem 2rem; }
  h1 { font-size: 1.4rem; }
  h2 { font-size: 1.1rem; margin-top: 1.5rem; }
  table { border-collapse: collapse; width: 100%; margin-bottom: 1rem; }
  th, td { text-align: left; padding: 0.3rem 0.6rem; border-bottom: 1px solid #8884; }
  .stale { color: #c00; font-weight: 700; }
  .fresh { color: #080; }
  .pending { color: #b60; font-weight: 600; }
  .delivered { color: #080; }
  form { display: flex; flex-wrap: wrap; gap: 0.6rem; align-items: end; margin-bottom: 1rem; }
  label { display: flex; flex-direction: column; font-size: 0.8rem; }
  input, select, button { font: inherit; padding: 0.25rem 0.4rem; }
  #error { color: #c00; min-height: 1.2rem; }
  .muted { color: #888; font-size: 0.85rem; }
</style>
</head>
<body>
<h1>Weather &amp; Stock Alerts</h1>
<div id="error"></div>

<section>
  <h2>User</h2>
  <form id="user-form">
    <label>Username <input id="username" autocomplete="off" /></label>
    <button type="submit">Use user</button>
    <button type="button" id="delete-user">Delete user</button>
  </form>
  <p class="muted">Current user: <strong id="current-user">(none)</strong></p>
</section>

<section>
  <h2>Metrics</h2>
  <table>
    <thead><tr><th>Metric</th><th>Location</th><th>Value</th><th>Unit</th><th>Collected</th><th>Status</th></tr></thead>
    <tbody id="metrics"></tbody>
  </table>
</section>

<section>
  <h2>Rules</h2>
  <form id="rule-form">
    <label>Metric <select id="rule-metric"></select></label>
    <label>Type
      <select id="rule-type">
        <option value="Threshold">Threshold</option>
        <option value="PercentChange">Percent change</option>
      </select>
    </label>
    <label>Direction
      <select id="rule-direction"><option value="above">above</option><option value="below">below</option></select>
    </label>
    <label>Threshold <input id="rule-threshold" type="number" step="any" value="0" /></label>
    <label>Percent <input id="rule-percent" type="number" step="any" value="5" /></label>
    <label>Window (min) <input id="rule-window" type="number" step="1" value="30" /></label>
    <button type="submit">Create rule</button>
  </form>
  <table>
    <thead><tr><th>ID</th><th>Metric</th><th>Type</th><th>Condition</th><th>State</th><th></th></tr></thead>
    <tbody id="rules"></tbody>
  </table>
</section>

<section>
  <h2>Alerts</h2>
  <table>
    <thead><tr><th>ID</th><th>Rule</th><th>Metric</th><th>Value</th><th>Triggered</th><th>Status</th></tr></thead>
    <tbody id="alerts"></tbody>
  </table>
</section>

<script>
const REFRESH_SECONDS = __REFRESH_SECONDS__;
const REFRESH_MS = Math.max(0.2, REFRESH_SECONDS) * 1000;
let currentUser = localStorage.getItem("alertUsername") || "";

function setError(message) {
  document.getElementById("error").textContent = message || "";
}

async function api(path, options) {
  const response = await fetch(path, options || {});
  if (response.status === 204) { return null; }
  const text = await response.text();
  let data = null;
  if (text) { try { data = JSON.parse(text); } catch (err) { data = null; } }
  if (!response.ok) {
    throw new Error((data && data.error) || response.statusText);
  }
  return data;
}

function fmtTime(value) {
  if (!value) { return "-"; }
  const date = new Date(value);
  return isNaN(date.getTime()) ? value : date.toLocaleTimeString();
}

async function loadMetrics() {
  const data = await api("/api/metrics");
  const metrics = data.metrics || [];
  const tbody = document.getElementById("metrics");
  tbody.innerHTML = "";
  const select = document.getElementById("rule-metric");
  const previous = select.value;
  select.innerHTML = "";
  for (const metric of metrics) {
    const row = document.createElement("tr");
    const status = metric.stale ? "STALE" : "fresh";
    const cls = metric.stale ? "stale" : "fresh";
    row.innerHTML = "<td>" + metric.metricId + "</td><td>" + metric.location +
      "</td><td>" + (metric.value === null ? "-" : metric.value) +
      "</td><td>" + metric.unit + "</td><td>" + fmtTime(metric.collectedAt) +
      "</td><td class=\"" + cls + "\">" + status + "</td>";
    tbody.appendChild(row);
    const option = document.createElement("option");
    option.value = metric.metricId;
    option.textContent = metric.metricId;
    select.appendChild(option);
  }
  if (previous) { select.value = previous; }
}

async function loadRules() {
  const tbody = document.getElementById("rules");
  tbody.innerHTML = "";
  if (!currentUser) { return; }
  const data = await api("/api/rules?username=" + encodeURIComponent(currentUser));
  for (const rule of data.rules || []) {
    const condition = rule.type === "Threshold"
      ? rule.direction + " " + rule.threshold
      : rule.percentChange + "% / " + rule.windowMinutes + " min";
    const row = document.createElement("tr");
    row.innerHTML = "<td>" + rule.ruleId + "</td><td>" + rule.metricId +
      "</td><td>" + rule.type + "</td><td>" + condition +
      "</td><td>" + rule.state + "</td><td><button>Delete</button></td>";
    row.querySelector("button").addEventListener("click", () => deleteRule(rule.ruleId));
    tbody.appendChild(row);
  }
}

async function loadAlerts() {
  const tbody = document.getElementById("alerts");
  tbody.innerHTML = "";
  if (!currentUser) { return; }
  const data = await api("/api/alerts?username=" + encodeURIComponent(currentUser));
  for (const alert of data.alerts || []) {
    const cls = alert.status === "Delivered" ? "delivered" : "pending";
    const row = document.createElement("tr");
    row.innerHTML = "<td>" + alert.alertId + "</td><td>" + alert.ruleId +
      "</td><td>" + alert.metricId + "</td><td>" + alert.triggerValue +
      "</td><td>" + fmtTime(alert.triggeredAt) +
      "</td><td class=\"" + cls + "\">" + alert.status + "</td>";
    tbody.appendChild(row);
  }
}

async function deleteRule(ruleId) {
  try {
    await api("/api/rules/" + ruleId, { method: "DELETE" });
    await refreshAll();
  } catch (err) { setError(err.message); }
}

async function refreshAll() {
  try {
    setError("");
    await loadMetrics();
    await loadRules();
    await loadAlerts();
  } catch (err) {
    setError(err.message);
  }
}

document.getElementById("username").value = currentUser;
document.getElementById("current-user").textContent = currentUser || "(none)";

document.getElementById("user-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = document.getElementById("username").value.trim();
  if (!name) { return; }
  try {
    await api("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: name })
    });
    currentUser = name;
    localStorage.setItem("alertUsername", name);
    document.getElementById("current-user").textContent = name;
    await refreshAll();
  } catch (err) { setError(err.message); }
});

document.getElementById("delete-user").addEventListener("click", async () => {
  if (!currentUser) { return; }
  try {
    await api("/api/users/" + encodeURIComponent(currentUser), { method: "DELETE" });
    currentUser = "";
    localStorage.removeItem("alertUsername");
    document.getElementById("current-user").textContent = "(none)";
    await refreshAll();
  } catch (err) { setError(err.message); }
});

document.getElementById("rule-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!currentUser) { setError("choose a username first"); return; }
  const body = {
    username: currentUser,
    metricId: document.getElementById("rule-metric").value,
    type: document.getElementById("rule-type").value,
    direction: document.getElementById("rule-direction").value,
    threshold: document.getElementById("rule-threshold").value,
    percentChange: document.getElementById("rule-percent").value,
    windowMinutes: document.getElementById("rule-window").value
  };
  try {
    await api("/api/rules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    await refreshAll();
  } catch (err) { setError(err.message); }
});

refreshAll();
setInterval(refreshAll, REFRESH_MS);
</script>
</body>
</html>
"""


class _ThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, app: "WebServer") -> None:
        super().__init__(address, handler)
        self.app = app


class _RequestHandler(BaseHTTPRequestHandler):
    server_version = "AlertWeb/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        logger.debug("%s - %s", self.address_string(), fmt % args)

    def _readBody(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            raise ValidationError("invalid Content-Length header") from None
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise ValidationError("request body too large")
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError(f"invalid JSON body: {exc}") from None
        if not isinstance(parsed, dict):
            raise ValidationError("request body must be a JSON object")
        return parsed

    def _send(self, status: int, payload: Any, contentType: str) -> None:
        if payload is None:
            body = b""
        elif isinstance(payload, (dict, list)):
            body = json.dumps(payload).encode("utf-8")
            contentType = "application/json"
        else:
            body = str(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", contentType)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _handle(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        try:
            body = self._readBody() if method in ("POST", "PUT", "PATCH") else {}
        except ValidationError as exc:
            self._send(400, {"error": str(exc)}, "application/json")
            return
        status, payload, contentType = self.server.app.handleRequest(
            method, path, query, body
        )
        self._send(status, payload, contentType)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")


class WebServer:
    """Standard-library HTTP server exposing the JSON API and the frontend."""

    def __init__(
        self,
        config: Config,
        repository: Repository,
        eventQueue: Optional[EventQueue] = None,
    ) -> None:
        self.config = config
        self.port = int(config.port)
        self.repository = repository
        self.eventQueue = eventQueue
        self._httpd: Optional[_ThreadingHTTPServer] = None

    # -- lifecycle ---------------------------------------------------------
    def serve(self) -> None:
        httpd = _ThreadingHTTPServer(("0.0.0.0", self.port), _RequestHandler, self)
        self._httpd = httpd
        logger.info("web server listening on port %s", self.port)
        try:
            httpd.serve_forever()
        finally:
            httpd.server_close()

    def shutdown(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()

    # -- request handling --------------------------------------------------
    def health(self) -> Dict[str, Any]:
        database = "ok"
        try:
            with self.repository.connect() as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception:  # pragma: no cover - defensive
            logger.exception("health check database probe failed")
            database = "error"
        return {
            "status": "healthy",
            "service": "web",
            "database": database,
            "time": utcnow(),
        }

    def handleRequest(
        self,
        method: str,
        path: str,
        query: Dict[str, List[str]],
        body: Dict[str, Any],
    ) -> Tuple[int, Any, str]:
        try:
            return self._route(method, path, query, body)
        except ValidationError as exc:
            return 400, {"error": str(exc)}, "application/json"
        except NotFoundError as exc:
            return 404, {"error": str(exc)}, "application/json"
        except Exception:  # pragma: no cover - defensive
            logger.exception("unhandled error for %s %s", method, path)
            return 500, {"error": "internal server error"}, "application/json"

    def _route(
        self,
        method: str,
        path: str,
        query: Dict[str, List[str]],
        body: Dict[str, Any],
    ) -> Tuple[int, Any, str]:
        if path == "/health":
            if method != "GET":
                return 405, {"error": "method not allowed"}, "application/json"
            return 200, self.health(), "application/json"

        if path in ("/", "/index.html"):
            if method != "GET":
                return 405, {"error": "method not allowed"}, "application/json"
            return 200, self.renderFrontend(), "text/html; charset=utf-8"

        if path == "/api/config":
            if method != "GET":
                return 405, {"error": "method not allowed"}, "application/json"
            return 200, {
                "frontendRefresh": self.config.frontendRefresh,
                "collectionInterval": self.config.collectionInterval,
            }, "application/json"

        if path == "/api/metrics":
            if method != "GET":
                return 405, {"error": "method not allowed"}, "application/json"
            return 200, {"metrics": self._metricsPayload()}, "application/json"

        if path == "/api/users":
            if method == "GET":
                return 200, {
                    "users": [
                        {"username": u.username, "createdAt": u.createdAt}
                        for u in self.repository.listUsers()
                    ]
                }, "application/json"
            if method == "POST":
                username = body.get("username")
                user = self.repository.createUser(username)
                return 201, {"username": user.username, "createdAt": user.createdAt}, "application/json"
            return 405, {"error": "method not allowed"}, "application/json"

        if path.startswith("/api/users/"):
            username = unquote(path[len("/api/users/"):])
            if method == "DELETE":
                self.repository.deleteUser(username)
                return 204, None, "application/json"
            return 405, {"error": "method not allowed"}, "application/json"

        if path == "/api/rules":
            if method == "GET":
                username = (query.get("username") or [None])[0]
                rules = self.repository.listRules(username)
                return 200, {"rules": [self._rulePayload(r) for r in rules]}, "application/json"
            if method == "POST":
                rule = self._ruleFromBody(body)
                saved = self.repository.saveRule(rule)
                return 201, self._rulePayload(saved), "application/json"
            return 405, {"error": "method not allowed"}, "application/json"

        if path.startswith("/api/rules/"):
            rawId = path[len("/api/rules/"):]
            try:
                ruleId = int(rawId)
            except (TypeError, ValueError):
                raise ValidationError(f"invalid rule id: {rawId}") from None
            if method == "PUT":
                existing = self.repository.getRule(ruleId)
                if existing is None:
                    raise NotFoundError(f"rule not found: {ruleId}")
                rule = self._ruleFromBody(body, base=existing)
                rule.ruleId = ruleId
                saved = self.repository.saveRule(rule)
                return 200, self._rulePayload(saved), "application/json"
            if method == "DELETE":
                self.repository.deleteRule(ruleId)
                return 204, None, "application/json"
            return 405, {"error": "method not allowed"}, "application/json"

        if path == "/api/alerts":
            if method != "GET":
                return 405, {"error": "method not allowed"}, "application/json"
            username = (query.get("username") or [None])[0]
            if not username:
                raise ValidationError("username query parameter is required")
            alerts = self.repository.listAlerts(username)
            payload = [self._alertPayload(a) for a in alerts]
            self.repository.markAlertsDelivered(username)
            return 200, {"alerts": payload}, "application/json"

        return 404, {"error": f"not found: {path}"}, "application/json"

    # -- payload builders --------------------------------------------------
    def _metricsPayload(self) -> List[Dict[str, Any]]:
        payload: List[Dict[str, Any]] = []
        for metric in self.repository.listMetrics():
            latest = metric.latestMeasurement()
            payload.append(
                {
                    "metricId": metric.metricId,
                    "kind": metric.kind,
                    "location": metric.location,
                    "unit": metric.unit,
                    "value": float(latest.value) if latest is not None else None,
                    "collectedAt": latest.collectedAt if latest is not None else None,
                    "stale": bool(latest.isStale()) if latest is not None else False,
                }
            )
        return payload

    @staticmethod
    def _rulePayload(rule: Rule) -> Dict[str, Any]:
        return {
            "ruleId": rule.ruleId,
            "username": rule.username,
            "metricId": rule.metricId,
            "type": rule.type.value,
            "threshold": rule.threshold,
            "percentChange": rule.percentChange,
            "windowMinutes": rule.windowMinutes,
            "state": rule.state.value,
            "direction": rule.direction,
        }

    @staticmethod
    def _alertPayload(alert: Alert) -> Dict[str, Any]:
        return {
            "alertId": alert.alertId,
            "ruleId": alert.ruleId,
            "username": alert.username,
            "metricId": alert.metricId,
            "triggerValue": alert.triggerValue,
            "triggeredAt": alert.triggeredAt,
            "measurementAt": alert.measurementAt,
            "status": alert.status.value,
        }

    def _ruleFromBody(self, body: Dict[str, Any], base: Optional[Rule] = None) -> Rule:
        if not isinstance(body, dict):
            raise ValidationError("request body must be a JSON object")

        metricIds = body.get("metricIds")
        if isinstance(metricIds, (list, tuple)) and len(metricIds) > 1:
            raise ValidationError(
                "a rule must reference exactly one metric; combined weather and "
                "stock conditions are not supported"
            )

        username = body.get("username", base.username if base is not None else None)
        if not isinstance(username, str) or not username.strip():
            raise ValidationError("username is required")
        username = username.strip()

        metricId = body.get("metricId", base.metricId if base is not None else None)
        if not isinstance(metricId, str) or not metricId.strip():
            raise ValidationError("metricId is required")
        metricId = metricId.strip()
        if self.repository.findMetric(metricId) is None:
            raise ValidationError(f"unknown metric: {metricId}")

        rawType = body.get("type", base.type.value if base is not None else RuleType.Threshold.value)
        try:
            ruleType = RuleType(rawType)
        except ValueError:
            raise ValidationError(f"unknown rule type: {rawType}") from None

        direction = body.get("direction", base.direction if base is not None else "above")
        if not isinstance(direction, str) or direction not in ("above", "below"):
            raise ValidationError("direction must be 'above' or 'below'")

        threshold = _to_float(
            body.get("threshold", base.threshold if base is not None else 0.0), "threshold"
        )
        percentChange = _to_float(
            body.get("percentChange", base.percentChange if base is not None else 0.0),
            "percentChange",
        )
        windowMinutes = _to_int(
            body.get("windowMinutes", base.windowMinutes if base is not None else 0),
            "windowMinutes",
        )

        rule = Rule(
            ruleId=base.ruleId if base is not None else 0,
            metricId=metricId,
            type=ruleType,
            threshold=threshold,
            percentChange=percentChange,
            windowMinutes=windowMinutes,
            state=RuleState.Armed,
            username=username,
            direction=direction,
        )
        rule.validate()
        self.repository.createUser(username)
        return rule

    def renderFrontend(self) -> str:
        return _FRONTEND_TEMPLATE.replace(
            "__REFRESH_SECONDS__", repr(float(self.config.frontendRefresh))
        )
