import json

from tests.helpers import make_staff, make_room, req, valid_weekday


def test_missing_token_401(app):
    r = req('GET', '/bookings')
    status, _, out = app.handleRequest(r)
    assert status == 401
    data = json.loads(out)
    assert data['code'] == 'UNAUTHORIZED'
    assert 'message' in data


def test_invalid_token_401(app):
    r = req('GET', '/bookings', token='bad-token')
    status, _, out = app.handleRequest(r)
    assert status == 401
    assert json.loads(out)['code'] == 'UNAUTHORIZED'


def test_valid_staff_token_can_book(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    r = req('POST', '/bookings', token=token, body={'roomId': room.id, 'date': d.isoformat(), 'startHour': 7, 'endHour': 8})
    status, _, out = app.handleRequest(r)
    assert status == 201
    assert 'id' in json.loads(out)


def test_admin_token_can_call_admin(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    r = req('POST', '/rooms', token=admin_token, body={'name': 'R1'})
    status, _, out = app.handleRequest(r)
    assert status == 201


def test_deleted_staff_token_401(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    victim, victim_token = make_staff(repo, name='Victim', email='v@x.com', token='victim-tok')
    r = req('DELETE', f'/staff/{victim.id}', token=admin_token)
    status, _, _ = app.handleRequest(r)
    assert status == 204
    r2 = req('GET', '/bookings', token=victim_token)
    status2, _, _ = app.handleRequest(r2)
    assert status2 == 401
