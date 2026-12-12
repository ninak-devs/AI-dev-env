import logging, secrets, threading, time
from datetime import date as Date, datetime, time as dtime, timedelta
from .models import Staff, Room, RoomStatus, Booking, ApiError, hash_token

class TokenAuthenticator:
    def __init__(self, repo):
        self.repo = repo
    def hashToken(self, token: str) -> str:
        return hash_token(token)
    def authenticate(self, tokenHeader):
        if not tokenHeader:
            raise ApiError(401, 'UNAUTHORIZED', 'missing token')
        token = tokenHeader.strip()
        if token.lower().startswith('bearer '):
            token = token[7:].strip()
        staff = self.repo.findStaffByTokenHash(self.hashToken(token))
        if not staff:
            raise ApiError(401, 'UNAUTHORIZED', 'invalid token')
        return staff
    def requireRole(self, session, role: str) -> None:
        if session.role != role:
            raise ApiError(403, 'FORBIDDEN', 'forbidden')

class SessionStore:
    def __init__(self, repo):
        self.repo = repo
        self.sessions = {}
    def createSession(self, staffId: int) -> str:
        sid = secrets.token_urlsafe(24)
        self.sessions[sid] = staffId
        return sid
    def resolveSession(self, sessionId: str):
        if not sessionId or sessionId not in self.sessions:
            return None
        return self.repo.findStaff(self.sessions[sessionId])
    def destroySession(self, sessionId: str) -> None:
        self.sessions.pop(sessionId, None)
    def buildSetCookieHeader(self, sessionId: str) -> str:
        return f'session={sessionId}; HttpOnly; SameSite=Strict; Path=/'

class BookingService:
    def __init__(self, repo):
        self.repo = repo
    def validateRules(self, roomId, date, startHour, endHour) -> None:
        if not isinstance(date, Date):
            raise ApiError(400, 'VALIDATION_ERROR', 'invalid date')
        if not isinstance(startHour, int) or not isinstance(endHour, int):
            raise ApiError(400, 'VALIDATION_ERROR', 'hours must be integers')
        if date.weekday() >= 5:
            raise ApiError(400, 'VALIDATION_ERROR', 'booking must be on a weekday')
        if startHour < 7 or endHour > 20:
            raise ApiError(400, 'VALIDATION_ERROR', 'booking must be between 07:00 and 20:00')
        if endHour <= startHour:
            raise ApiError(400, 'VALIDATION_ERROR', 'end hour must be after start hour')
        if endHour - startHour > 4:
            raise ApiError(400, 'VALIDATION_ERROR', 'booking may last at most 4 hours')
        start_dt = datetime.combine(date, dtime(startHour))
        now = datetime.now()
        if start_dt <= now:
            raise ApiError(400, 'VALIDATION_ERROR', 'booking start must be in the future')
        if date > now.date() + timedelta(days=30):
            raise ApiError(400, 'VALIDATION_ERROR', 'booking may be at most 30 days ahead')
    def createBooking(self, staff, roomId, date, startHour, endHour, title=''):
        self.validateRules(roomId, date, startHour, endHour)
        if title is None:
            title = ''
        if not isinstance(title, str):
            raise ApiError(400, 'VALIDATION_ERROR', 'title must be text')
        if len(title) > 60:
            raise ApiError(400, 'VALIDATION_ERROR', 'title must be at most 60 characters')
        room = self.repo.findRoom(roomId)
        if not room:
            raise ApiError(404, 'ROOM_NOT_FOUND', 'room not found')
        if room.status == RoomStatus.Closed:
            raise ApiError(409, 'ROOM_CLOSED', 'room is closed')
        self.repo.beginImmediate()
        try:
            overlaps = self.repo.findOverlappingBookings(roomId, date, startHour, endHour)
            if overlaps:
                nxt = self.findNextFreeHour(roomId, date, startHour)
                self.repo.rollback()
                msg = 'room already booked' if nxt is not None else 'room already booked; no free hour remains'
                raise ApiError(409, 'ROOM_ALREADY_BOOKED', msg, nxt)
            b = Booking(bookingDate=date, startHour=startHour, endHour=endHour, roomId=roomId, staffId=staff.id, title=title)
            b.id = self.repo.insertBooking(b)
            self.repo.commit()
            return b
        except ApiError:
            raise
        except Exception:
            self.repo.rollback()
            raise
    def cancelBooking(self, staff, bookingId) -> None:
        b = self.repo.findBooking(bookingId)
        if not b:
            raise ApiError(404, 'BOOKING_NOT_FOUND', 'booking not found')
        if b.staffId != staff.id:
            raise ApiError(403, 'FORBIDDEN', 'not your booking')
        self.repo.deleteBooking(bookingId)
    def listOwnBookings(self, staff):
        return self.repo.listBookingsByStaff(staff.id)
    def findNextFreeHour(self, roomId, date, startHour):
        booked = self.repo.listBookingsForRoom(roomId, date)
        for h in range(startHour + 1, 20):
            if not any(b.startHour < h + 1 and h < b.endHour for b in booked):
                return h
        return None

class RoomService:
    def __init__(self, repo):
        self.repo = repo
    def createRoom(self, name: str):
        if not name or not name.strip():
            raise ApiError(400, 'VALIDATION_ERROR', 'room name required')
        name = name.strip()
        if self.repo.findRoomByName(name):
            raise ApiError(409, 'DUPLICATE_NAME', 'room name already exists')
        r = Room(name=name)
        r.id = self.repo.insertRoom(r)
        return r
    def renameRoom(self, roomId, newName: str):
        r = self.repo.findRoom(roomId)
        if not r:
            raise ApiError(404, 'ROOM_NOT_FOUND', 'room not found')
        if not newName or not newName.strip():
            raise ApiError(400, 'VALIDATION_ERROR', 'room name required')
        newName = newName.strip()
        other = self.repo.findRoomByName(newName)
        if other and other.id != roomId:
            raise ApiError(409, 'DUPLICATE_NAME', 'room name already exists')
        r.rename(newName)
        self.repo.updateRoom(r)
        return r
    def closeRoom(self, roomId) -> None:
        r = self.repo.findRoom(roomId)
        if not r:
            raise ApiError(404, 'ROOM_NOT_FOUND', 'room not found')
        r.close()
        self.repo.updateRoom(r)
    def listOpenRooms(self):
        return self.repo.listOpenRooms()

class StaffService:
    def __init__(self, repo):
        self.repo = repo
    def createStaff(self, name: str, email: str, role: str):
        if not name or not email:
            raise ApiError(400, 'VALIDATION_ERROR', 'name and email required')
        if role not in ('staff', 'admin'):
            raise ApiError(400, 'VALIDATION_ERROR', 'invalid role')
        s = Staff(name=name, email=email, role=role)
        token = s.issueToken()
        s.id = self.repo.insertStaff(s)
        s.token = token
        return s
    def deleteStaff(self, staffId) -> None:
        s = self.repo.findStaff(staffId)
        if not s:
            raise ApiError(404, 'STAFF_NOT_FOUND', 'staff not found')
        self.repo.deleteStaffAndFutureBookings(staffId)

class RetentionJob:
    def __init__(self, repo):
        self.repo = repo
    def runOnce(self) -> int:
        cutoff = datetime.now() - timedelta(days=365)
        n = self.repo.deleteBookingsEndedBefore(cutoff)
        logging.getLogger('retention').info('deleted %s bookings', n)
        return n
    def startScheduler(self) -> None:
        def loop():
            while True:
                try:
                    self.runOnce()
                except Exception:
                    logging.exception('retention failed')
                time.sleep(86400)
        threading.Thread(target=loop, daemon=True).start()
