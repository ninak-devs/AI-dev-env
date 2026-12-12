'''Performance tests for NFR-1: search over 10,000 tasks within 1 second.'''
from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone

from app.models import SearchQuery, StatusFilter


def _bulk_insert(db_path, count=10000):
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        (f'Task number {i}', f'description for item {i}', 'Open', now, now)
        for i in range(count)
    ]
    conn = sqlite3.connect(db_path)
    try:
        conn.executemany(
            'INSERT INTO tasks (title, description, status, created_at, updated_at) '
            'VALUES (?, ?, ?, ?, ?)',
            rows,
        )
        conn.commit()
    finally:
        conn.close()


def test_search_over_10000_tasks_is_fast(repo, db_path):
    _bulk_insert(db_path)
    assert len(repo.findAll()) == 10000

    start = time.perf_counter()
    results = repo.search(SearchQuery(text='number 9999'))
    elapsed = time.perf_counter() - start

    assert len(results) == 1
    assert elapsed < 1.0


def test_blank_filtered_search_over_10000_tasks_is_fast(repo, db_path):
    _bulk_insert(db_path)

    start = time.perf_counter()
    results = repo.search(SearchQuery(text='', filter=StatusFilter.OpenOnly))
    elapsed = time.perf_counter() - start

    assert len(results) == 10000
    assert elapsed < 1.0
