"""Command line entry point for the web, collector and evaluator processes."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from typing import List, Optional

from .models import Config
from .repository import EventQueue, Repository
from .service import CollectorWorker, EvaluatorWorker, WebServer

logger = logging.getLogger(__name__)


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="app",
        description="Weather & stock alerting system (standard library only).",
    )
    parser.add_argument(
        "command",
        choices=["web", "collector", "evaluator", "all", "init-db"],
        help="process to start",
    )
    parser.add_argument("--port", type=int, default=None, help="override the web port")
    parser.add_argument(
        "--log-level",
        default=os.environ.get("LOG_LEVEL", "INFO"),
        help="logging level (default: INFO)",
    )
    return parser


def _configureLogging(level: str) -> None:
    try:
        numeric = getattr(logging, str(level).upper())
    except AttributeError:
        numeric = logging.INFO
    if not isinstance(numeric, int):
        numeric = logging.INFO
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _runAll(config: Config) -> int:
    repository = Repository(config.dbPath)
    eventQueue = EventQueue(config.dbPath)
    collector = CollectorWorker(config, repository, eventQueue)
    evaluator = EvaluatorWorker(config, repository, eventQueue)
    web = WebServer(config, repository, eventQueue)

    stopEvent = threading.Event()

    def _shutdown(signum, frame) -> None:  # noqa: ARG001
        logger.info("received signal %s, shutting down", signum)
        collector.stop()
        evaluator.stop()
        stopEvent.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    threads: List[threading.Thread] = [
        threading.Thread(target=collector.run, name="collector", daemon=True),
        threading.Thread(target=evaluator.run, name="evaluator", daemon=True),
        threading.Thread(target=web.serve, name="web", daemon=True),
    ]
    for thread in threads:
        thread.start()

    while not stopEvent.is_set():
        stopEvent.wait(0.5)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = _buildParser().parse_args(argv)
    _configureLogging(args.log_level)

    config = Config.load()
    if args.port is not None:
        if args.port <= 0 or args.port > 65535:
            logger.error("invalid port: %s", args.port)
            return 2
        config.port = args.port

    if args.command == "init-db":
        Repository(config.dbPath)
        EventQueue(config.dbPath)
        logger.info("database initialised at %s", config.dbPath)
        return 0

    if args.command == "web":
        repository = Repository(config.dbPath)
        eventQueue = EventQueue(config.dbPath)
        WebServer(config, repository, eventQueue).serve()
        return 0

    if args.command == "collector":
        repository = Repository(config.dbPath)
        eventQueue = EventQueue(config.dbPath)
        worker = CollectorWorker(config, repository, eventQueue)
        signal.signal(signal.SIGTERM, lambda *_: worker.stop())
        signal.signal(signal.SIGINT, lambda *_: worker.stop())
        worker.run()
        return 0

    if args.command == "evaluator":
        repository = Repository(config.dbPath)
        eventQueue = EventQueue(config.dbPath)
        worker = EvaluatorWorker(config, repository, eventQueue)
        signal.signal(signal.SIGTERM, lambda *_: worker.stop())
        signal.signal(signal.SIGINT, lambda *_: worker.stop())
        worker.run()
        return 0

    return _runAll(config)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
