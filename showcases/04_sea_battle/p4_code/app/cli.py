"""Standard-library HTTP entry point for the Sea Battle server."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional, Tuple
from urllib.parse import urlsplit

from .models import GameError, ValidationError
from .repository import GameRepository
from .service import GameService
from .static_page import INDEX_HTML

MAX_BODY_BYTES = 1_000_000

ROUTES: Tuple[Tuple[str, "re.Pattern[str]", str], ...] = (
    ("POST", re.compile(r"^/api/games$"), "handle_create"),
    ("POST", re.compile(r"^/api/games/([A-Za-z0-9]+)/join$"), "handle_join"),
    ("POST", re.compile(r"^/api/games/([^/]+)/fleet$"), "handle_fleet"),
    ("POST", re.compile(r"^/api/games/([^/]+)/fire$"), "handle_fire"),
    ("GET", re.compile(r"^/api/games/([^/]+)/state$"), "handle_state"),
    ("POST", re.compile(r"^/api/games/([^/]+)/resign$"), "handle_resign"),
)


class ApiHandler(BaseHTTPRequestHandler):
    """Serves the single HTML page and the JSON HTTP API."""

    server_version = "SeaBattle/1.0"
    protocol_version = "HTTP/1.1"

    # -- logging (never leaks tokens) -------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:
        message = fmt % args
        message = re.sub(r"token=[^&\s]+", "token=REDACTED", message)
        sys.stderr.write("%s - %s\n" % (self.address_string(), message))

    # -- HTTP verbs --------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    # -- dispatch ----------------------------------------------------------
    def _dispatch(self, method: str) -> None:
        path = urlsplit(self.path).path
        if method == "GET" and path in ("/", "/index.html"):
            self._serve_index()
            return

        for route_method, pattern, handler_name in ROUTES:
            if route_method != method:
                continue
            match = pattern.match(path)
            if match is None:
                continue
            try:
                getattr(self, handler_name)(*match.groups())
            except GameError as exc:
                self._send_json(exc.http_status, {"error": exc.code, "message": exc.message})
            except Exception:  # pragma: no cover - defensive
                traceback.print_exc()
                self._send_json(500, {"error": "internal_error", "message": "internal server error"})
            return

        self._send_json(404, {"error": "not_found", "message": "no such endpoint"})

    # -- handlers ----------------------------------------------------------
    def handle_create(self) -> None:
        self._read_json()
        self._send_json(200, self.server.service.create_game())

    def handle_join(self, join_code: str) -> None:
        self._read_json()
        self._send_json(200, self.server.service.join_game(join_code))

    def handle_fleet(self, game_id: str) -> None:
        body = self._read_json()
        if isinstance(body, dict):
            ships = body.get("ships")
        else:
            ships = body
        self._send_json(200, self.server.service.place_fleet(game_id, self._token(), ships))

    def handle_fire(self, game_id: str) -> None:
        body = self._read_json()
        if not isinstance(body, dict):
            raise ValidationError("request body must be a JSON object")
        self._send_json(
            200,
            self.server.service.fire(game_id, self._token(), body.get("row"), body.get("col")),
        )

    def handle_state(self, game_id: str) -> None:
        self._send_json(200, self.server.service.state(game_id, self._token()))

    def handle_resign(self, game_id: str) -> None:
        self._read_json()
        self._send_json(200, self.server.service.resign(game_id, self._token()))

    # -- helpers ------------------------------------------------------------
    def _token(self) -> Optional[str]:
        return self.headers.get("X-Player-Token")

    def _read_json(self) -> Any:
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length else 0
        except ValueError:
            raise ValidationError("invalid Content-Length header")
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValidationError("request body too large")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError("request body must be valid JSON")

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _serve_index(self) -> None:
        body = INDEX_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class SeaBattleServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying the game service."""

    daemon_threads = True

    def __init__(self, address: Tuple[str, int], service: GameService) -> None:
        super().__init__(address, ApiHandler)
        self.service = service


def build_server(host: str, port: int, db_path: str) -> SeaBattleServer:
    repository = GameRepository(db_path)
    service = GameService(repository)
    return SeaBattleServer((host, port), service)


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Sea Battle server (stdlib only)")
    parser.add_argument(
        "--host", default=os.environ.get("SEA_BATTLE_HOST", "127.0.0.1"),
        help="bind address (default 127.0.0.1)",
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("SEA_BATTLE_PORT", "8000")),
        help="bind port (default 8000)",
    )
    parser.add_argument(
        "--db", default=os.environ.get("SEA_BATTLE_DB", "game.db"),
        help="path to the SQLite database file (default game.db)",
    )
    args = parser.parse_args(argv)

    server = build_server(args.host, args.port, args.db)
    sys.stderr.write(
        "Sea Battle listening on http://%s:%d (database: %s)\n"
        % (args.host, args.port, args.db)
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("Shutting down.\n")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
