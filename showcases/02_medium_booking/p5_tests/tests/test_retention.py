import logging
from datetime import date, timedelta

from app.models import Booking
from app.service import RetentionJob
from tests.helpers import make_staff, make_room


def _insert_booking(repo, staff, room, d, sh, eh):
    b = Booking(bookingDate=d, startHour=sh, endHour=eh, roomId=room.id, staffId=staff.id)
    b.id = repo.insertBooking(b)
    return b


def test_366_days_deleted(repo):
    staff, _ = make_staff(repo)
    room = make_room(repo)
    old = date.today() - timedelta(days=366)
    b = _insert_booking(repo, staff, room, old, 10, 23)
    n = RetentionJob(repo).runOnce()
    assert n == 1
    assert repo.findBooking(b.id) is None


def test_364_days_retained(repo):
    staff, _ = make_staff(repo)
    room = make_room(repo)
    recent = date.today() - timedelta(days=364)
    b = _insert_booking(repo, staff, room, recent, 0, 1)
    n = RetentionJob(repo).runOnce()
    assert n == 0
    assert repo.findBooking(b.id) is not None


def test_future_never_deleted(repo):
    staff, _ = make_staff(repo)
    room = make_room(repo)
    future = date.today() + timedelta(days=10)
    b = _insert_booking(repo, staff, room, future, 10, 11)
    n = RetentionJob(repo).runOnce()
    assert n == 0
    assert repo.findBooking(b.id) is not None


def test_idempotent(repo):
    staff, _ = make_staff(repo)
    room = make_room(repo)
    old = date.today() - timedelta(days=366)
    _insert_booking(repo, staff, room, old, 10, 23)
    job = RetentionJob(repo)
    n1 = job.runOnce()
    n2 = job.runOnce()
    assert n1 == 1
    assert n2 == 0


def test_logs_count(repo, caplog):
    staff, _ = make_staff(repo)
    room = make_room(repo)
    old = date.today() - timedelta(days=366)
    _insert_booking(repo, staff, room, old, 10, 23)
    job = RetentionJob(repo)
    with caplog.at_level(logging.INFO, logger='retention'):
        job.runOnce()
    assert 'deleted 1 bookings' in caplog.text
