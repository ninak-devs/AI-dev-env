import json

from tests.helpers import make_staff, make_room, req, valid_weekday, login


def test_get_root_html(app):
    status, headers, out = app.handleRequest(req('GET', '/'))
    assert status == 200
    ct = dict(headers).get('Content-Type', '')
    assert 'text/html' in ct


def test_page_lists_open_rooms(app, repo):
    make_room(repo, name='Alpha')
    status, _, out = app.handleRequest(req('GET', '/'))
    assert status == 200
    assert b'Alpha' in out


def test_page_does_not_list_closed_rooms(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    room = make_room(repo, name='ClosedRoom')
    app.handleRequest(req('POST', f'/rooms/{room.id}/close', token=admin_token))
    status, _, out = app.handleRequest(req('GET', '/'))
    assert status == 200
    assert b'ClosedRoom' not in out


def test_session_flow(app, repo):
    staff, token = make_staff(repo)
    cookie = login(app, token)
    assert cookie is not None
    assert cookie.startswith('session=')
    status, _, out = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status == 200
    assert b'Signed in as' in out


def test_session_invalid_token(app):
    body = b'token=bad-token'
    r = {'method': 'POST', 'path': '/session', 'headers': {}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, _, out = app.handleRequest(r)
    assert status == 401
    assert b'Sign in' in out


def test_token_not_in_html(app, repo):
    staff, token = make_staff(repo)
    cookie = login(app, token)
    status, _, out = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status == 200
    assert token.encode() not in out


def test_no_external_assets(app):
    status, _, out = app.handleRequest(req('GET', '/'))
    text = out.decode().lower()
    assert 'http://' not in text
    assert 'https://' not in text
    assert 'cdn' not in text
    assert '<script' not in text
    assert 'src=' not in text


def test_booking_form_creates(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = valid_weekday()
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=8'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, _, out = app.handleRequest(r)
    assert status == 201
    assert b'Booking confirmed' in out
    assert len(repo.listBookingsForRoom(room.id, d)) == 1


def test_booking_form_conflict_shows_message(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = valid_weekday()
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=8'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    app.handleRequest(r)
    status, _, out = app.handleRequest(r)
    assert status == 409
    assert b'room already booked' in out
    assert b'Next free hour: 8:00' in out


def test_booking_form_invalid_shows_error(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = valid_weekday()
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=12'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, _, out = app.handleRequest(r)
    assert status == 400
    assert len(repo.listBookingsForRoom(room.id, d)) == 0


def test_booking_form_weekend_rejected(app, repo):
    from tests.helpers import next_saturday
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = next_saturday()
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=8'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, _, out = app.handleRequest(r)
    assert status == 400
    assert len(repo.listBookingsForRoom(room.id, d)) == 0


def test_page_lists_own_bookings(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    app.handleRequest(req('POST', '/bookings', token=token, body={
        'roomId': room.id, 'date': d.isoformat(), 'startHour': 7, 'endHour': 8,
    }))
    cookie = login(app, token)
    status, _, out = app.handleRequest(req('GET', '/', cookie=cookie))
    assert status == 200
    assert b'My bookings' in out
    assert b'Cancel' in out


def test_cancel_from_page(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    cookie = login(app, token)
    d = valid_weekday()
    body = f'roomId={room.id}&date={d.isoformat()}&startHour=7&endHour=8'.encode()
    r = {'method': 'POST', 'path': '/bookings', 'headers': {'cookie': cookie}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    app.handleRequest(r)
    bookings = repo.listBookingsForRoom(room.id, d)
    assert len(bookings) == 1
    bid = bookings[0].id
    r2 = {'method': 'POST', 'path': f'/bookings/{bid}/cancel', 'headers': {'cookie': cookie}, 'body': b'', 'content_type': 'application/x-www-form-urlencoded'}
    status, _, _ = app.handleRequest(r2)
    assert status == 303
    assert repo.findBooking(bid) is None


def test_health_ok(app):
    status, _, out = app.handleRequest(req('GET', '/health'))
    assert status == 200
    assert json.loads(out)['status'] == 'ok'


def test_health_db_unavailable(app, repo):
    repo.conn.close()
    status, _, out = app.handleRequest(req('GET', '/health'))
    assert status == 503
    data = json.loads(out)
    assert data['code'] == 'DB_UNAVAILABLE'
    assert 'message' in data
