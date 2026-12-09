'''Tests for CR-1 state additions: sunk enemy ship cells and incoming ship length.'''
import pytest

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

KNOWN_STATE_KEYS = {
    'game_id', 'join_code', 'status', 'current_turn', 'winner',
    'your_player_number', 'your_turn', 'players_joined', 'opponent_has_fleet',
    'your_fleet', 'your_shots', 'opponent_shots',
}
KNOWN_SHIP_KEYS = {
    'ship_id', 'length', 'start_row', 'start_col', 'orientation', 'status', 'cells',
}
KNOWN_SHOT_KEYS = {
    'shot_id', 'row', 'col', 'result', 'ship_length', 'fired_at',
}
KNOWN_OPPONENT_SHOT_KEYS = {'row', 'col', 'result'}


@pytest.fixture
def service(tmp_path):
    repo = GameRepository(str(tmp_path / 'cr1.db'))
    svc = GameService(repo)
    try:
        yield svc
    finally:
        repo.close()


def active_game(svc):
    created = svc.create_game()
    joined = svc.join_game(created['join_code'])
    svc.place_fleet(created['game_id'], created['player_token'], FLEET_A)
    svc.place_fleet(joined['game_id'], joined['player_token'], FLEET_B)
    return created, joined


def _fleet_cells(fleet):
    cells = set()
    for ship in fleet:
        for offset in range(ship['length']):
            if ship['orientation'] == 'horizontal':
                cells.add((ship['start_row'], ship['start_col'] + offset))
            else:
                cells.add((ship['start_row'] + offset, ship['start_col']))
    return cells


def _sink_length_three_ship(svc, gid, player_one_token, player_two_token):
    assert svc.fire(gid, player_one_token, 7, 0)['result'] == 'hit'
    svc.fire(gid, player_two_token, 0, 9)
    assert svc.fire(gid, player_one_token, 7, 1)['result'] == 'hit'
    svc.fire(gid, player_two_token, 0, 8)
    result = svc.fire(gid, player_one_token, 7, 2)
    assert result['result'] == 'sunk'
    assert result['ship_length'] == 3
    return result


def _unknown_key_values(value):
    found = []
    if isinstance(value, dict):
        keys = set(value)
        if 'ship_id' in keys:
            allowed = KNOWN_SHIP_KEYS
        elif 'shot_id' in keys:
            allowed = KNOWN_SHOT_KEYS
        elif {'row', 'col', 'result'} <= keys:
            allowed = KNOWN_OPPONENT_SHOT_KEYS
        elif 'game_id' in keys:
            allowed = KNOWN_STATE_KEYS
        else:
            allowed = set()
        for key, sub in value.items():
            if key not in allowed:
                found.append((key, sub))
            found.extend(_unknown_key_values(sub))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(_unknown_key_values(item))
    return found


def _coords(value):
    coords = set()
    if isinstance(value, dict):
        if isinstance(value.get('row'), int) and isinstance(value.get('col'), int):
            coords.add((value['row'], value['col']))
        for sub in value.values():
            coords |= _coords(sub)
    elif isinstance(value, (list, tuple)):
        if (len(value) == 2
                and all(isinstance(item, int) and not isinstance(item, bool) for item in value)):
            coords.add((value[0], value[1]))
        for sub in value:
            coords |= _coords(sub)
    return coords


def test_state_does_not_expose_afloat_enemy_ships_before_any_sink(service):
    created, joined = active_game(service)
    gid, player_one_token = created['game_id'], created['player_token']
    state = service.state(gid, player_one_token)
    enemy_afloat_cells = _fleet_cells(FLEET_B)
    for key, value in _unknown_key_values(state):
        assert not (_coords(value) & enemy_afloat_cells), (
            'new state field %r exposes cells of enemy ships that are still afloat' % key
        )


def test_state_exposes_all_cells_of_a_sunk_enemy_ship_and_never_afloat_ones(service):
    created, joined = active_game(service)
    gid = created['game_id']
    player_one_token = created['player_token']
    player_two_token = joined['player_token']

    _sink_length_three_ship(service, gid, player_one_token, player_two_token)

    state = service.state(gid, player_one_token)
    sunk_cells = {(7, 0), (7, 1), (7, 2)}
    afloat_enemy_cells = _fleet_cells(FLEET_B) - sunk_cells

    entries = _unknown_key_values(state)
    matching = [(key, _coords(value)) for key, value in entries]
    matching = [(key, coords) for key, coords in matching if sunk_cells <= coords]
    assert matching, (
        'state must add a field listing the cells of fully sunk enemy ships'
    )
    for key, coords in matching:
        assert not (coords & afloat_enemy_cells), (
            'new state field %r lists cells of enemy ships that are still afloat' % key
        )


def test_incoming_shots_include_ship_length_of_sunk_ship(service):
    created, joined = active_game(service)
    gid = created['game_id']
    player_one_token = created['player_token']
    player_two_token = joined['player_token']

    _sink_length_three_ship(service, gid, player_one_token, player_two_token)

    state = service.state(gid, player_two_token)
    sunk_shots = [shot for shot in state['opponent_shots'] if shot['result'] == 'sunk']
    assert sunk_shots, 'opponent must see the incoming sunk shot'
    for shot in sunk_shots:
        assert shot.get('ship_length') == 3, (
            'incoming sunk shot must expose ship_length so the opponent can show '
            "a message such as 'Your ship of length 3 was sunk.'"
        )
