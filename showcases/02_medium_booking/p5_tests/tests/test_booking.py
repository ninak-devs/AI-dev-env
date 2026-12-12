import json
import threading

from app.models import Booking
from tests.helpers import (
    make_staff, make_room, req, valid_weekday, past_weekday, far_future_weekday, next_saturday,
)


def _book(app, token, room_id, d, sh, eh):
    return app.handleRequest(req('POST', '/bookings', token=token, body={
        'roomId': room_id, 'date': d.isoformat(), 'startHour': sh, 'endHour': eh,
    }))


def test_start_hour_06_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, room.id, d, 6, 7)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_end_hour_21_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, room.id, d, 17, 21)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_5_hour_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, room.id, d, 7, 12)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_weekend_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = next_saturday()
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_past_start_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = past_weekday()
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_more_than_30_days_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = far_future_weekday()
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_valid_1_hour_accepted(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 201
    data = json.loads(out)
    assert data['startHour'] == 7
    assert data['endHour'] == 8


def test_valid_4_hour_accepted(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, room.id, d, 7, 11)
    assert status == 201


def test_recurring_rejected(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    r = req('POST', '/bookings', token=token, body={
        'roomId': room.id, 'date': d.isoformat(), 'startHour': 7, 'endHour': 8, 'recurrence': 'weekly',
    })
    status, _, out = app.handleRequest(r)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_missing_fields_400(app, repo):
    staff, token = make_staff(repo)
    r = req('POST', '/bookings', token=token, body={'roomId': 1})
    status, _, out = app.handleRequest(r)
    assert status == 400
    assert json.loads(out)['code'] == 'VALIDATION_ERROR'


def test_room_not_found(app, repo):
    staff, token = make_staff(repo)
    d = valid_weekday()
    status, _, out = _book(app, token, 9999, d, 7, 8)
    assert status == 404
    assert json.loads(out)['code'] == 'ROOM_NOT_FOUND'


def test_conflict_409(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    s1, _, _ = _book(app, token, room.id, d, 7, 8)
    s2, _, out2 = _book(app, token, room.id, d, 7, 8)
    assert s1 == 201
    assert s2 == 409
    data = json.loads(out2)
    assert data['code'] == 'ROOM_ALREADY_BOOKED'
    assert 'room already booked' in data['message']


def test_conflict_next_free_hour_is_free(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    _book(app, token, room.id, d, 7, 8)
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 409
    data = json.loads(out)
    nxt = data['next_free_hour']
    assert nxt == 8
    status2, _, _ = _book(app, token, room.id, d, nxt, nxt + 1)
    assert status2 == 201


def test_conflict_no_free_hour(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    for sh, eh in [(7, 11), (11, 15), (15, 19), (19, 20)]:
        s, _, _ = _book(app, token, room.id, d, sh, eh)
        assert s == 201
    status, _, out = _book(app, token, room.id, d, 7, 8)
    assert status == 409
    data = json.loads(out)
    assert data['code'] == 'ROOM_ALREADY_BOOKED'
    assert data['next_free_hour'] is None
    assert 'no free hour' in data['message'].lower()


def test_no_overlapping_bookings_in_db(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    _book(app, token, room.id, d, 7, 8)
    _book(app, token, room.id, d, 7, 8)
    bookings = repo.listBookingsForRoom(room.id, d)
    assert len(bookings) == 1


def test_concurrent_booking(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    results = []

    def book():
        s, _, _ = _book(app, token, room.id, d, 7, 8)
        results.append(s)

    threads = [threading.Thread(target=book) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [201, 409]
    assert len(repo.listBookingsForRoom(room.id, d)) == 1


def test_cancel_own_204(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    _, _, out = _book(app, token, room.id, d, 7, 8)
    bid = json.loads(out)['id']
    r = req('DELETE', f'/bookings/{bid}', token=token)
    status, _, _ = app.handleRequest(r)
    assert status == 204
    assert repo.findBooking(bid) is None


def test_cancel_frees_slot(app, repo):
    staff, token = make_staff(repo)
    room = make_room(repo)
    d = valid_weekday()
    _, _, out = _book(app, token, room.id, d, 7, 8)
    bid = json.loads(out)['id']
    app.handleRequest(req('DELETE', f'/bookings/{bid}', token=token))
    status, _, _ = _book(app, token, room.id, d, 7, 8)
    assert status == 201


def test_cancel_other_403(app, repo):
    s1, t1 = make_staff(repo, name='S1', email='s1@x.com', token='t1')
    s2, t2 = make_staff(repo, name='S2', email='s2@x.com', token='t2')
    room = make_room(repo)
    d = valid_weekday()
    _, _, out = _book(app, t1, room.id, d, 7, 8)
    bid = json.loads(out)['id']
    status, _, out2 = app.handleRequest(req('DELETE', f'/bookings/{bid}', token=t2))
    assert status == 403
    assert json.loads(out2)['code'] == 'FORBIDDEN'


def test_cancel_nonexistent_404(app, repo):
    staff, token = make_staff(repo)
    status, _, out = app.handleRequest(req('DELETE', '/bookings/9999', token=token))
    assert status == 404
    assert json.loads(out)['code'] == 'BOOKING_NOT_FOUND'


def test_list_own_bookings(app, repo):
    s1, t1 = make_staff(repo, name='S1', email='s1@x.com', token='t1')
    s2, t2 = make_staff(repo, name='S2', email='s2@x.com', token='t2')
    room = make_room(repo)
    d = valid_weekday()
    _book(app, t1, room.id, d, 7, 8)
    _book(app, t2, room.id, d, 8, 9)
    status, _, out = app.handleRequest(req('GET', '/bookings', token=t1))
    assert status == 200
    bookings = json.loads(out)
    assert len(bookings) == 1
    assert bookings[0]['startHour'] == 7
