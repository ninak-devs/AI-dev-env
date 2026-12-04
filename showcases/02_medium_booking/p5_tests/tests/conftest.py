from __future__ import annotations

import uuid

import pytest

from tests.helpers import ServerHandle, build_server


@pytest.fixture
def api(tmp_path):
    db_path = str(tmp_path / "test.db")
    server, thread = build_server(db_path)
    handle = ServerHandle(server, thread, db_path)
    try:
        yield handle
    finally:
        handle.stop()


@pytest.fixture
def make_server(tmp_path):
    handles = []

    def _make(db_path=None):
        if db_path is None:
            db_path = str(tmp_path / f"db_{uuid.uuid4().hex}.sqlite")
        server, thread = build_server(db_path)
        handle = ServerHandle(server, thread, db_path)
        handles.append(handle)
        return handle

    yield _make
    for handle in handles:
        handle.stop()
