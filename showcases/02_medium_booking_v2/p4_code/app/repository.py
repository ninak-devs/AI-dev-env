import sqlite3, threading
from datetime import date, datetime, time
from .models import Staff, Room, RoomStatus, Booking

SCHEMA = '''
CREATE TABLE IF NOT EXISTS staff(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, role TEXT NOT NULL DEFAULT 'staff');
CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY AUTOINCREMENT, room_id INTEGER NOT NULL, staff_id INTEGER, booking_date TEXT NOT NULL, start_hour INTEGER NOT NULL, end_hour INTEGER NOT NULL, title TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS idx_bookings_room_date ON bookings(room_id, booking_date);
'''

class SqliteRepository:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self):
        cols = [r['name'] for r in self.conn.execute('PRAGMA table_info(bookings)').fetchall()]
        if 'title' not in cols:
            self.conn.execute("ALTER TABLE bookings ADD COLUMN title TEXT NOT NULL DEFAULT ''")

    def _staff(self, r):
        return Staff(id=r['id'], name=r['name'], email=r['email'], tokenHash=r['token_hash'], role=r['role']) if r else None
    def _room(self, r):
        return Room(id=r['id'], name=r['name'], status=RoomStatus(r['status'])) if r else None
    def _booking(self, r):
        if not r:
            return None
        title = r['title'] if 'title' in r.keys() else ''
        return Booking(id=r['id'], bookingDate=date.fromisoformat(r['booking_date']), startHour=r['start_hour'], endHour=r['end_hour'], roomId=r['room_id'], staffId=r['staff_id'], title=title)

    def findStaffByTokenHash(self, h):
        with self.lock:
            return self._staff(self.conn.execute('SELECT * FROM staff WHERE token_hash=?', (h,)).fetchone())
    def findStaff(self, staffId):
        with self.lock:
            return self._staff(self.conn.execute('SELECT * FROM staff WHERE id=?', (staffId,)).fetchone())
    def findRoom(self, roomId):
        with self.lock:
            return self._room(self.conn.execute('SELECT * FROM rooms WHERE id=?', (roomId,)).fetchone())
    def findRoomByName(self, name):
        with self.lock:
            return self._room(self.conn.execute('SELECT * FROM rooms WHERE name=?', (name,)).fetchone())
    def findBooking(self, bookingId):
        with self.lock:
            return self._booking(self.conn.execute('SELECT * FROM bookings WHERE id=?', (bookingId,)).fetchone())
    def findOverlappingBookings(self, roomId, d, startHour, endHour):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM bookings WHERE room_id=? AND booking_date=? AND start_hour < ? AND end_hour > ?', (roomId, d.isoformat(), endHour, startHour)).fetchall()
            return [self._booking(r) for r in rows]
    def listBookingsForRoom(self, roomId, d):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM bookings WHERE room_id=? AND booking_date=? ORDER BY start_hour', (roomId, d.isoformat())).fetchall()
            return [self._booking(r) for r in rows]
    def insertBooking(self, b):
        with self.lock:
            cur = self.conn.execute('INSERT INTO bookings(room_id,staff_id,booking_date,start_hour,end_hour,title) VALUES(?,?,?,?,?,?)', (b.roomId, b.staffId, b.bookingDate.isoformat(), b.startHour, b.endHour, getattr(b, 'title', '') or ''))
            return cur.lastrowid
    def deleteBooking(self, bookingId):
        with self.lock:
            self.conn.execute('DELETE FROM bookings WHERE id=?', (bookingId,))
    def listBookingsByStaff(self, staffId):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM bookings WHERE staff_id=? ORDER BY booking_date,start_hour', (staffId,)).fetchall()
            return [self._booking(r) for r in rows]
    def insertRoom(self, r):
        with self.lock:
            cur = self.conn.execute('INSERT INTO rooms(name,status) VALUES(?,?)', (r.name, r.status.value))
            return cur.lastrowid
    def updateRoom(self, r):
        with self.lock:
            self.conn.execute('UPDATE rooms SET name=?, status=? WHERE id=?', (r.name, r.status.value, r.id))
    def insertStaff(self, s):
        with self.lock:
            cur = self.conn.execute('INSERT INTO staff(name,email,token_hash,role) VALUES(?,?,?,?)', (s.name, s.email, s.tokenHash, s.role))
            return cur.lastrowid
    def deleteStaffAndFutureBookings(self, staffId):
        self.beginImmediate()
        try:
            now = datetime.now()
            today = now.date().isoformat()
            self.conn.execute('DELETE FROM bookings WHERE staff_id=? AND (booking_date > ? OR (booking_date = ? AND start_hour > ?))', (staffId, today, today, now.hour))
            self.conn.execute('UPDATE bookings SET staff_id=NULL WHERE staff_id=?', (staffId,))
            self.conn.execute('DELETE FROM staff WHERE id=?', (staffId,))
            self.commit()
        except Exception:
            self.rollback()
            raise
    def anonymizePastBookings(self, staffId):
        with self.lock:
            cur = self.conn.execute('UPDATE bookings SET staff_id=NULL WHERE staff_id=?', (staffId,))
            return cur.rowcount
    def deleteBookingsEndedBefore(self, cutoff):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM bookings').fetchall()
            ids = []
            for r in rows:
                b = self._booking(r)
                if datetime.combine(b.bookingDate, time(b.endHour)) < cutoff:
                    ids.append(b.id)
            for i in ids:
                self.conn.execute('DELETE FROM bookings WHERE id=?', (i,))
            return len(ids)
    def healthCheck(self):
        try:
            with self.lock:
                self.conn.execute('SELECT 1').fetchone()
            return True
        except Exception:
            return False
    def listOpenRooms(self):
        with self.lock:
            rows = self.conn.execute("SELECT * FROM rooms WHERE status='Open' ORDER BY name").fetchall()
            return [self._room(r) for r in rows]
    def listStaff(self):
        with self.lock:
            rows = self.conn.execute('SELECT * FROM staff ORDER BY id').fetchall()
            return [self._staff(r) for r in rows]
    def beginImmediate(self):
        self.lock.acquire()
        self.conn.execute('BEGIN IMMEDIATE')
    def commit(self):
        try:
            self.conn.execute('COMMIT')
        finally:
            self.lock.release()
    def rollback(self):
        try:
            self.conn.execute('ROLLBACK')
        finally:
            self.lock.release()
