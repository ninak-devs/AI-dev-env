'''Tests for CR-1 HTML client text and controls.'''
import re

from app.static_page import INDEX_HTML


def test_page_shows_player_number_and_outcome_text():
    assert 'You are player ' in INDEX_HTML
    assert 'You won!' in INDEX_HTML
    assert 'You lost.' in INDEX_HTML


def test_page_contains_textual_shot_result_messages():
    assert 'Hit!' in INDEX_HTML
    assert 'Miss.' in INDEX_HTML
    assert 'You sank a ship of length ' in INDEX_HTML
    assert 'Your ship of length ' in INDEX_HTML
    assert ' was sunk.' in INDEX_HTML


def test_fire_response_is_consumed_by_the_client():
    match = re.search(
        r'"/fire"[\s\S]{0,1200}?\.then\s*\(\s*function\s*\(\s*([A-Za-z_$][\w$]*)\s*\)',
        INDEX_HTML,
    )
    assert match, 'the POST /fire response body must be passed to a callback'


def test_page_hides_resign_button_once_game_is_finished():
    occurrences = [match.start() for match in re.finditer('resignBtn', INDEX_HTML)]
    assert occurrences, 'the page must contain the Resign button'
    for start in occurrences:
        fragment = INDEX_HTML[start:start + 1500]
        if ('finished' in fragment
                and ('hidden' in fragment or 'display' in fragment or 'remove' in fragment)):
            return
    raise AssertionError('the Resign button must be hidden once the game is finished')
