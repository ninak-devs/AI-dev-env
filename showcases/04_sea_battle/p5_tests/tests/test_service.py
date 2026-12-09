'''Service-layer tests for the Sea Battle game rules.'''
import json
import re

import pytest

from app.models import ConflictError, NotFoundError, ValidationError
from app.repository import GameRepository
from app.service import GameService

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

B_CELLS = [
    (5, 0), (5, 1), (5, 2), (5, 3), (5, 4),
    (6, 0), (6, 1), (6, 2), (6, 3),
    (7, 0), (7, 1), (7, 2),
    (8, 0), (8, 1), (8, 2),
    (9, 0), (9, 1),
]


@pytest.fixture
def service(tmp_path):
    repo = GameRepository(str(tmp_path / 'game.db'))
    svc = GameService(repo)
    try:
        yield svc
    finally:
        repo.close()


def start_game(svc):
    created = svc.create_game()
    joined = svc.join_game(created['join_code'])
    return created, joined


def active_game(svc):
    created, joined = start_game(svc)
    svc.place_fleet(created['game_id'], created['player_token'], FLEET_A)
    svc.place_fleet(joined['game_id'], joined['player_token'], FLEET_B)
    return created, joined


def test_create_game_returns_valid_join_code_and_token(service):
    first = service.create_game()
    second = service.create_game()
    assert re.fullmatch(r'[A-Z0-9]{6}', first['join_code'])
    assert len(first['player_token']) >= 32
    assert first['player_token'] != first['join_code']
    assert first['status'] == 'waiting_for_opponent'
    assert first['join_code'] != second['join_code']
    assert first['player_token'] != second['player_token']


def test_join_game_success(service):
    created = service.create_game()
    joined = service.join_game(created['join_code'])
    assert joined['game_id'] == created['game_id']
    assert joined['player_token'] != created['player_token']
    state = service.state(created['game_id'], created['player_token'])
    assert state['status'] == 'waiting_for_fleets'
    assert state['players_joined'] == 2


def test_join_unknown_code_and_full_game_errors(service):
    with pytest.raises(NotFoundError):
        service.join_game('ZZZZZZ')
    created = service.create_game()
    service.join_game(created['join_code'])
    with pytest.raises(ConflictError):
        service.join_game(created['join_code'])
    assert service.state(created['game_id'], created['player_token'])['players_joined'] == 2


def test_valid_fleet_activates_game_with_creator_first(service):
    created, joined = start_game(service)
    first = service.place_fleet(created['game_id'], created['player_token'], FLEET_A)
    assert first['status'] == 'waiting_for_fleets'
    assert first['ships_placed'] == 5
    second = service.place_fleet(joined['game_id'], joined['player_token'], FLEET_B)
    assert second['status'] == 'active'
    assert second['current_turn'] == 1
    state = service.state(created['game_id'], created['player_token'])
    assert state['status'] == 'active'
    assert state['current_turn'] == 1
    assert len(state['your_fleet']) == 5


def test_invalid_fleets_rejected(service):
    created, _ = start_game(service)
    gid, token = created['game_id'], created['player_token']
    wrong_lengths = [dict(ship) for ship in FLEET_A]
    wrong_lengths[-1]['length'] = 3
    out_of_grid = [dict(ship) for ship in FLEET_A]
    out_of_grid[0]['start_col'] = 7
    overlap = [dict(ship) for ship in FLEET_A]
    overlap[1]['start_row'] = 0
    overlap[1]['start_col'] = 0
    for bad in (wrong_lengths, out_of_grid, overlap):
        with pytest.raises(ValidationError):
            service.place_fleet(gid, token, bad)
    assert service.state(gid, token)['your_fleet'] == []


def test_touching_ships_allowed(service):
    created, _ = start_game(service)
    touching = [
        {'length': 5, 'start_row': 0, 'start_col': 0, 'orientation': 'horizontal'},
        {'length': 4, 'start_row': 0, 'start_col': 5, 'orientation': 'horizontal'},
        {'length': 3, 'start_row': 1, 'start_col': 0, 'orientation': 'horizontal'},
        {'length': 3, 'start_row': 1, 'start_col': 3, 'orientation': 'horizontal'},
        {'length': 2, 'start_row': 2, 'start_col': 0, 'orientation': 'horizontal'},
    ]
    result = service.place_fleet(created['game_id'], created['player_token'], touching)
    assert result['ships_placed'] == 5


def test_invalid_fleet_leaves_no_partial_fleet_and_second_submission_conflicts(service):
    created, _ = start_game(service)
    gid, token = created['game_id'], created['player_token']
    bad = [dict(ship) for ship in FLEET_A]
    bad[0]['length'] = 6
    with pytest.raises(ValidationError):
        service.place_fleet(gid, token, bad)
    assert service.state(gid, token)['your_fleet'] == []
    service.place_fleet(gid, token, FLEET_A)
    with pytest.raises(ConflictError):
        service.place_fleet(gid, token, FLEET_A)
    assert len(service.state(gid, token)['your_fleet']) == 5


def test_fire_before_both_fleets_placed_conflicts(service):
    created, _ = start_game(service)
    service.place_fleet(created['game_id'], created['player_token'], FLEET_A)
    with pytest.raises(ConflictError):
        service.fire(created['game_id'], created['player_token'], 5, 0)


def test_out_of_turn_fire_conflicts(service):
    created, joined = active_game(service)
    with pytest.raises(ConflictError):
        service.fire(created['game_id'], joined['player_token'], 0, 0)
    state = service.state(created['game_id'], created['player_token'])
    assert state['current_turn'] == 1
    assert state['your_shots'] == []


def test_fire_out_of_bounds_rejected(service):
    created, _ = active_game(service)
    gid, token = created['game_id'], created['player_token']
    for row, col in ((10, 0), (0, 10), (-1, 0)):
        with pytest.raises(ValidationError):
            service.fire(gid, token, row, col)
    assert service.state(gid, token)['your_shots'] == []


def test_miss_hit_and_sunk_results(service):
    created, joined = active_game(service)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']

    miss = service.fire(gid, a, 0, 9)
    assert miss['result'] == 'miss'
    assert miss['ship_length'] is None
    service.fire(gid, b, 9, 9)

    hit = service.fire(gid, a, 5, 0)
    assert hit['result'] == 'hit'
    assert hit['ship_length'] is None
    service.fire(gid, b, 9, 8)

    for col in (1, 2, 3):
        service.fire(gid, a, 5, col)
        service.fire(gid, b, 9, 7 - col)

    sunk = service.fire(gid, a, 5, 4)
    assert sunk['result'] == 'sunk'
    assert sunk['ship_length'] == 5


def test_duplicate_shot_rejected_and_turn_unchanged(service):
    created, joined = active_game(service)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']
    service.fire(gid, a, 5, 0)
    service.fire(gid, b, 9, 9)
    with pytest.raises(ConflictError):
        service.fire(gid, a, 5, 0)
    state = service.state(gid, a)
    assert len(state['your_shots']) == 1
    assert state['current_turn'] == 1
    accepted = service.fire(gid, a, 5, 1)
    assert accepted['result'] == 'hit'


def test_turn_passes_after_every_shot(service):
    created, joined = active_game(service)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']
    service.fire(gid, a, 0, 9)
    assert service.state(gid, a)['current_turn'] == 2
    service.fire(gid, b, 9, 9)
    assert service.state(gid, a)['current_turn'] == 1


def test_win_when_entire_fleet_sunk(service):
    created, joined = active_game(service)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']
    p2_shots = [(row, 9) for row in range(10)] + [(row, 8) for row in range(6)]
    last = None
    for index, (row, col) in enumerate(B_CELLS):
        last = service.fire(gid, a, row, col)
        if index < len(B_CELLS) - 1:
            service.fire(gid, b, *p2_shots[index])
    assert last['result'] == 'sunk'
    assert last['ship_length'] == 2
    assert last['game_over'] is True
    assert last['winner'] == 1
    state = service.state(gid, a)
    assert state['status'] == 'finished'
    assert state['winner'] == 1
    with pytest.raises(ConflictError):
        service.fire(gid, a, 0, 0)
    with pytest.raises(ConflictError):
        service.resign(gid, b)


def test_resign_makes_opponent_winner_and_finished_game_conflicts(service):
    created, joined = active_game(service)
    result = service.resign(created['game_id'], created['player_token'])
    assert result['status'] == 'finished'
    assert result['winner'] == 2
    with pytest.raises(ConflictError):
        service.resign(created['game_id'], joined['player_token'])
    assert service.state(created['game_id'], joined['player_token'])['winner'] == 2

    waiting_created, waiting_joined = start_game(service)
    result = service.resign(waiting_joined['game_id'], waiting_joined['player_token'])
    assert result['winner'] == 1

    lonely = service.create_game()
    with pytest.raises(ConflictError):
        service.resign(lonely['game_id'], lonely['player_token'])


def test_state_hides_opponent_ships_and_token(service):
    created, joined = active_game(service)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']
    service.fire(gid, a, 5, 0)
    service.fire(gid, b, 9, 9)
    state = service.state(gid, a)
    blob = json.dumps(state)
    assert b not in blob
    assert a not in blob
    own_cells = {tuple(cell) for ship in state['your_fleet'] for cell in ship['cells']}
    expected = set()
    for ship in FLEET_A:
        for offset in range(ship['length']):
            expected.add((ship['start_row'], ship['start_col'] + offset))
    assert own_cells == expected
    assert all(ship['start_row'] < 5 for ship in state['your_fleet'])
    assert len(state['your_shots']) == 1
    assert state['your_shots'][0]['row'] == 5
    assert len(state['opponent_shots']) == 1


def test_restart_preserves_game(tmp_path):
    db = str(tmp_path / 'restart.db')
    repo = GameRepository(db)
    svc = GameService(repo)
    created, joined = active_game(svc)
    gid, a, b = created['game_id'], created['player_token'], joined['player_token']
    svc.fire(gid, a, 5, 0)
    svc.fire(gid, b, 9, 9)
    before = svc.state(gid, a)
    repo.close()

    repo2 = GameRepository(db)
    svc2 = GameService(repo2)
    try:
        after = svc2.state(gid, a)
        assert after['status'] == 'active'
        assert after['current_turn'] == 1
        assert after['your_fleet'] == before['your_fleet']
        assert after['your_shots'] == before['your_shots']
        assert after['opponent_shots'] == before['opponent_shots']
    finally:
        repo2.close()
