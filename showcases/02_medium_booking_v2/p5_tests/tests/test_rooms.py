import json

from tests.helpers import make_staff, make_room, req, valid_weekday


def test_create_room(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    status, _, out = app.handleRequest(req('POST', '/rooms', token=admin_token, body={'name': 'NewRoom'}))
    assert status == 201
    data = json.loads(out)
    assert data['name'] == 'NewRoom'
    assert data['status'] == 'Open'


def test_created_room_appears_in_page(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    app.handleRequest(req('POST', '/rooms', token=admin_token, body={'name': 'NewRoom'}))
    status, _, out = app.handleRequest(req('GET', '/'))
    assert status == 200
    assert b'NewRoom' in out


def test_create_duplicate_409(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    make_room(repo, name='A')
    status, _, out = app.handleRequest(req('POST', '/rooms', token=admin_token, body={'name': 'A'}))
    assert status == 409
    assert json.loads(out)['code'] == 'DUPLICATE_NAME'


def test_admin_rename_room(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    room = make_room(repo, name='Old')
    status, _, out = app.handleRequest(req('PATCH', f'/rooms/{room.id}', token=admin_token, body={'name': 'New'}))
    assert status == 200
    assert json.loads(out)['name'] == 'New'


def test_rename_duplicate_409(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    make_room(repo, name='A')
    r2 = make_room(repo, name='B')
    status, _, out = app.handleRequest(req('PATCH', f'/rooms/{r2.id}', token=admin_token, body={'name': 'A'}))
    assert status == 409
    assert json.loads(out)['code'] == 'DUPLICATE_NAME'


def test_closed_room_booking_rejected(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    staff, staff_token = make_staff(repo, name='S', email='s@x.com', token='s-tok')
    room = make_room(repo)
    status, _, _ = app.handleRequest(req('POST', f'/rooms/{room.id}/close', token=admin_token))
    assert status == 204
    d = valid_weekday()
    status2, _, out2 = app.handleRequest(req('POST', '/bookings', token=staff_token, body={
        'roomId': room.id, 'date': d.isoformat(), 'startHour': 7, 'endHour': 8,
    }))
    assert status2 == 409
    assert json.loads(out2)['code'] == 'ROOM_CLOSED'


def test_existing_bookings_retrievable_after_close(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    staff, staff_token = make_staff(repo, name='S', email='s@x.com', token='s-tok')
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = app.handleRequest(req('POST', '/bookings', token=staff_token, body={
        'roomId': room.id, 'date': d.isoformat(), 'startHour': 7, 'endHour': 8,
    }))
    assert status == 201
    bid = json.loads(out)['id']
    app.handleRequest(req('POST', f'/rooms/{room.id}/close', token=admin_token))
    status2, _, out2 = app.handleRequest(req('GET', '/bookings', token=staff_token))
    assert status2 == 200
    assert any(b['id'] == bid for b in json.loads(out2))


def test_normal_staff_cannot_create_room(app, repo):
    staff, token = make_staff(repo)
    status, _, out = app.handleRequest(req('POST', '/rooms', token=token, body={'name': 'R1'}))
    assert status == 403
    assert json.loads(out)['code'] == 'FORBIDDEN'
