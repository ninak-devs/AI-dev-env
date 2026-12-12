import json

from app.models import Booking
from tests.helpers import make_staff, make_room, req, valid_weekday, past_weekday


def test_admin_deletes_staff(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    victim, victim_token = make_staff(repo, name='Victim', email='v@x.com', token='victim-tok')
    status, _, _ = app.handleRequest(req('DELETE', f'/staff/{victim.id}', token=admin_token))
    assert status == 204
    status2, _, _ = app.handleRequest(req('GET', '/bookings', token=victim_token))
    assert status2 == 401


def test_future_bookings_removed(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    victim, _ = make_staff(repo, name='Victim', email='v@x.com', token='victim-tok')
    room = make_room(repo)
    d = valid_weekday()
    b = Booking(bookingDate=d, startHour=7, endHour=8, roomId=room.id, staffId=victim.id)
    b.id = repo.insertBooking(b)
    app.handleRequest(req('DELETE', f'/staff/{victim.id}', token=admin_token))
    assert repo.findBooking(b.id) is None


def test_past_bookings_anonymized(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    victim, _ = make_staff(repo, name='Victim', email='v@x.com', token='victim-tok')
    room = make_room(repo)
    past = past_weekday()
    b = Booking(bookingDate=past, startHour=7, endHour=8, roomId=room.id, staffId=victim.id)
    b.id = repo.insertBooking(b)
    app.handleRequest(req('DELETE', f'/staff/{victim.id}', token=admin_token))
    b2 = repo.findBooking(b.id)
    assert b2 is not None
    assert b2.staffId is None


def test_normal_staff_cannot_delete(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    normal, normal_token = make_staff(repo, name='Normal', email='n@x.com', token='normal-tok')
    victim, _ = make_staff(repo, name='Victim', email='v@x.com', token='victim-tok')
    status, _, out = app.handleRequest(req('DELETE', f'/staff/{victim.id}', token=normal_token))
    assert status == 403
    assert json.loads(out)['code'] == 'FORBIDDEN'


def test_delete_nonexistent_staff_404(app, repo):
    admin, admin_token = make_staff(repo, name='Admin', email='admin@x.com', role='admin', token='admin-tok')
    status, _, out = app.handleRequest(req('DELETE', '/staff/9999', token=admin_token))
    assert status == 404
    assert json.loads(out)['code'] == 'STAFF_NOT_FOUND'
