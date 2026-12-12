import json

from app.repository import SqliteRepository
from tests.helpers import make_staff, make_room, req, valid_weekday, login


def _book_with_title(app, token, room_id, d, sh, eh, title):
    return app.handleRequest(req('POST', '/bookings', token=token, body={
        'roomId': room_id, 'date': d.isoformat(), 'startHour': sh, 'endHour': eh, 'title': title,
    }))


def test_booking_title_returned_in_api(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    title = 'Team meeting'
    status, _, out = _book_with_title(app, token, room.id, d, 7, 8, title)
    assert status == 201
    data = json.loads(out)
    assert data.get('title') == title

    status2, _, out2 = app.handleRequest(req('GET', '/bookings', token=token))
    assert status2 == 200
    bookings = json.loads(out2)
    assert len(bookings) == 1
    assert bookings[0].get('title') == title


def test_booking_title_too_long_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    title = 'x' * 61
    status, _, out = _book_with_title(app, token, room.id, d, 7, 8, title)
    assert status == 400
    data = json.loads(out)
    assert data['code'] == 'VALIDATION_ERROR'

    status2, _, out2 = app.handleRequest(req('GET', '/bookings', token=token))
    assert status2 == 200
    assert json.loads(out2) == []


def test_booking_title_exactly_60_accepted(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    title = 'a' * 60
    status, _, out = _book_with_title(app, token, room.id, d, 7, 8, title)
    assert status == 201
    data = json.loads(out)
    assert data.get('title') == title


def test_html_page_shows_booking_title(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    title = 'Team meeting'
    _book_with_title(app, token, room.id, d, 7, 8, title)
    cookie = login(app, token)
    status, _, out = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status == 200
    text = out.decode()
    assert title in text
    idx = text.find('7:00')
    assert idx != -1
    window = text[max(0, idx - 500):idx + 500]
    assert title in window


def test_html_form_accepts_title(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = valid_weekday()
    title = 'Team meeting'
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=8&title={title}'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, _, out = app.handleRequest(r)
    assert status == 201
    assert b'Booking confirmed' in out

    status2, _, out2 = app.handleRequest(req('GET', '/bookings', token=token))
    assert status2 == 200
    bookings = json.loads(out2)
    assert len(bookings) == 1
    assert bookings[0].get('title') == title

    status3, _, out3 = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status3 == 200
    assert title.encode() in out3


def test_html_form_has_title_input(app, repo):
    staff, token = make_staff(repo)
    cookie = login(app, token)
    status, _, out = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status == 200
    assert b'name=title' in out or b'name="title"' in out or b"name='title'" in out


def test_booking_title_persisted(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    title = 'Team meeting'
    status, _, out = _book_with_title(app, token, room.id, d, 7, 8, title)
    assert status == 201
    bid = json.loads(out)['id']

    path = repo.path
    repo.conn.close()
    repo2 = SqliteRepository(path)
    b = repo2.findBooking(bid)
    assert b is not None
    assert getattr(b, 'title', None) == title
