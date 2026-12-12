import os

from app.models import Booking, Staff, Room, hash_token
from app.repository import SqliteRepository
from tests.helpers import valid_weekday


def test_db_file_exists(tmp_path):
    path = str(tmp_path / 'test.db')
    SqliteRepository(path)
    assert os.path.exists(path)


def test_booking_survives_reopen(tmp_path):
    path = str(tmp_path / 'test.db')
    repo1 = SqliteRepository(path)
    staff = Staff(name='A', email='a@x.com', tokenHash=hash_token('tok'))
    staff.id = repo1.insertStaff(staff)
    room = Room(name='R1')
    room.id = repo1.insertRoom(room)
    d = valid_weekday()
    b = Booking(bookingDate=d, startHour=7, endHour=8, roomId=room.id, staffId=staff.id)
    b.id = repo1.insertBooking(b)
    repo1.conn.close()

    repo2 = SqliteRepository(path)
    b2 = repo2.findBooking(b.id)
    assert b2 is not None
    assert b2.roomId == room.id
    assert b2.staffId == staff.id
    assert b2.bookingDate == d
    assert b2.startHour == 7
    assert b2.endHour == 8


def test_room_and_staff_survive_reopen(tmp_path):
    path = str(tmp_path / 'test.db')
    repo1 = SqliteRepository(path)
    staff = Staff(name='A', email='a@x.com', tokenHash=hash_token('tok'))
    staff.id = repo1.insertStaff(staff)
    room = Room(name='R1')
    room.id = repo1.insertRoom(room)
    repo1.conn.close()

    repo2 = SqliteRepository(path)
    assert repo2.findStaff(staff.id) is not None
    assert repo2.findRoom(room.id) is not None
