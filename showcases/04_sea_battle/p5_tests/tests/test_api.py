'''HTTP API tests for the Sea Battle server.'''
import json
import re
import threading
import urllib.error
import urllib.request

import pytest

from app.cli import build_server

FLEET_A = [
    {'length': 5, 'start_row': 0, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 4, 'start_row': 1, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 3, 'start_row': 2, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 3, 'start_row': 3, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 2, 'start_row': 4, 'start_col': 0, 'orientation': 'horizontal'},
]

FLEET_B = [
    {'length': 5, 'start_row': 5, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 4, 'start_row': 6, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 3, 'start_row': 7, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 3, 'start_row': 8, 'start_col': 0, 'orientation': 'horizontal'},
    {'length': 2, 'start_row': 9, 'start_col': 0, 'orientation': 'horizontal'},
]


@pytest.fixture
def server(tmp_path):
    srv = build_server('127.0.0.1', 0, str(tmp_path / 'api.db'))
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        srv.service.repository.close()
        thread.join(timeout=5)


def call(server, method, path, body=None, token=None):
    port = server.server_address[1]
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    if token is not None:
        headers['X-Player-Token'] = token
    request = urllib.request.Request(
        'http://127.0.0.1:%d%s' % (port, path), data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return (
                response.status,
                response.headers.get('Content-Type', ''),
                response.read().decode('utf-8'),
            )
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get('Content-Type', ''), exc.read().decode('utf-8')


def call_json(server, method, path, body=None, token=None):
    status, content_type, raw = call(server, method, path, body, token)
    return status, content_type, json.loads(raw)


def create_and_join(server):
    _, _, created = call_json(server, 'POST', '/api/games', {})
    _, _, joined = call_json(
        server, 'POST', '/api/games/%s/join' % created['join_code'], {}
    )
    return created, joined


def active_game(server):
    created, joined = create_and_join(server)
    gid = created['game_id']
    call_json(
        server, 'POST', '/api/games/%s/fleet' % gid,
        {'ships': FLEET_A}, token=created['player_token'],
    )
    call_json(
        server, 'POST', '/api/games/%s/fleet' % gid,
        {'ships': FLEET_B}, token=joined['player_token'],
    )
    return created, joined


def test_index_page_served_with_random_fleet_and_polling(server):
    status, content_type, raw = call(server, 'GET', '/')
    assert status == 200
    assert 'text/html' in content_type
    assert 'Random fleet' in raw
    assert 'setInterval(refresh, 2000)' in raw
    assert 'orientation' in raw


def test_create_and_join_over_http(server):
    status, content_type, created = call_json(server, 'POST', '/api/games', {})
    assert status == 200
    assert 'application/json' in content_type
    assert re.fullmatch(r'[A-Z0-9]{6}', created['join_code'])
    assert len(created['player_token']) >= 32
    status, _, joined = call_json(
        server, 'POST', '/api/games/%s/join' % created['join_code'], {}
    )
    assert status == 200
    assert joined['game_id'] == created['game_id']
    assert joined['player_token'] != created['player_token']
    status, _, state = call_json(
        server, 'GET', '/api/games/%s/state' % created['game_id'],
        token=created['player_token'],
    )
    assert status == 200
    assert state['status'] == 'waiting_for_fleets'


def test_missing_or_bad_token_returns_401_json(server):
    _, _, created = call_json(server, 'POST', '/api/games', {})
    gid = created['game_id']
    status, content_type, body = call_json(server, 'GET', '/api/games/%s/state' % gid)
    assert status == 401
    assert 'application/json' in content_type
    assert 'error' in body and 'message' in body
    status, _, body = call_json(
        server, 'GET', '/api/games/%s/state' % gid, token='not-a-token'
    )
    assert status == 401
    assert 'error' in body


def test_fleet_and_fire_flow_over_http(server):
    created, joined = create_and_join(server)
    gid = created['game_id']
    status, _, placed = call_json(
        server, 'POST', '/api/games/%s/fleet' % gid,
        {'ships': FLEET_A}, token=created['player_token'],
    )
    assert status == 200
    assert placed['status'] == 'waiting_for_fleets'
    status, _, placed = call_json(
        server, 'POST', '/api/games/%s/fleet' % gid,
        {'ships': FLEET_B}, token=joined['player_token'],
    )
    assert status == 200
    assert placed['status'] == 'active'
    status, _, shot = call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 0, 'col': 9}, token=created['player_token'],
    )
    assert status == 200
    assert shot['result'] == 'miss'
    status, _, shot = call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 9, 'col': 9}, token=joined['player_token'],
    )
    assert status == 200
    assert shot['result'] == 'miss'
    status, _, shot = call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 5, 'col': 0}, token=created['player_token'],
    )
    assert status == 200
    assert shot['result'] == 'hit'


def test_out_of_turn_returns_409(server):
    created, joined = active_game(server)
    status, _, body = call_json(
        server, 'POST', '/api/games/%s/fire' % created['game_id'],
        {'row': 0, 'col': 0}, token=joined['player_token'],
    )
    assert status == 409
    assert 'error' in body


def test_duplicate_shot_returns_409(server):
    created, joined = active_game(server)
    gid = created['game_id']
    call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 5, 'col': 0}, token=created['player_token'],
    )
    call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 9, 'col': 9}, token=joined['player_token'],
    )
    status, _, body = call_json(
        server, 'POST', '/api/games/%s/fire' % gid,
        {'row': 5, 'col': 0}, token=created['player_token'],
    )
    assert status == 409
    assert 'error' in body


def test_unknown_game_returns_404(server):
    status, content_type, body = call_json(
        server, 'GET', '/api/games/doesnotexist/state', token='whatever'
    )
    assert status == 404
    assert 'application/json' in content_type
    assert 'error' in body


def test_concurrent_fire_only_one_accepted(server):
    created, _ = active_game(server)
    gid = created['game_id']
    token = created['player_token']
    results = []
    barrier = threading.Barrier(2)

    def shoot(row, col):
        barrier.wait()
        status, _, _ = call_json(
            server, 'POST', '/api/games/%s/fire' % gid,
            {'row': row, 'col': col}, token=token,
        )
        results.append(status)

    threads = [
        threading.Thread(target=shoot, args=(5, 0)),
        threading.Thread(target=shoot, args=(5, 1)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(results) == [200, 409]
    _, _, state = call_json(
        server, 'GET', '/api/games/%s/state' % gid, token=token
    )
    assert len(state['your_shots']) == 1
    assert state['current_turn'] == 2
