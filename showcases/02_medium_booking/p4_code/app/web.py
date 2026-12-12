import html, json
from datetime import date as Date
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from .models import ApiError

class BookingHttpHandler:
    def __init__(self, repo, auth, sessions, booking_service, room_service, staff_service):
        self.repo = repo
        self.auth = auth
        self.sessions = sessions
        self.booking_service = booking_service
        self.room_service = room_service
        self.staff_service = staff_service

    def parseJsonBody(self, request):
        try:
            return json.loads(request.get('body') or b'{}')
        except Exception:
            raise ApiError(400, 'VALIDATION_ERROR', 'invalid JSON')

    def readSessionCookie(self, request):
        cookie = request.get('headers', {}).get('cookie', '')
        for part in cookie.split(';'):
            if '=' in part:
                k, v = part.strip().split('=', 1)
                if k == 'session':
                    return v
        return None

    def setSessionCookie(self, response, sessionId):
        response[1].append(('Set-Cookie', self.sessions.buildSetCookieHeader(sessionId)))

    def healthCheck(self):
        if self.repo.healthCheck():
            return (200, [('Content-Type', 'application/json')], json.dumps({'status': 'ok'}).encode())
        return (503, [('Content-Type', 'application/json')], json.dumps({'code': 'DB_UNAVAILABLE', 'message': 'database unavailable'}).encode())

    def _json(self, status, obj):
        return (status, [('Content-Type', 'application/json')], json.dumps(obj).encode())

    def _auth(self, request):
        token = request.get('headers', {}).get('x-api-token') or request.get('headers', {}).get('authorization')
        return self.auth.authenticate(token)

    def _booking_dict(self, b):
        return {'id': b.id, 'roomId': b.roomId, 'date': b.bookingDate.isoformat(), 'startHour': b.startHour, 'endHour': b.endHour, 'title': getattr(b, 'title', '')}

    def _room_dict(self, r):
        return {'id': r.id, 'name': r.name, 'status': r.status.value}

    def handleRequest(self, request):
        method = request['method']
        path = request['path']
        try:
            if method == 'GET' and path == '/health':
                return self.healthCheck()
            if method == 'GET' and path == '/':
                return self._page(request)
            if method == 'POST' and path == '/session':
                return self._session(request)
            if method == 'POST' and path == '/bookings':
                if request.get('content_type', '').startswith('application/json'):
                    return self._create_booking_json(request)
                return self._create_booking_html(request)
            if method == 'GET' and path == '/bookings':
                staff = self._auth(request)
                return self._json(200, [self._booking_dict(b) for b in self.booking_service.listOwnBookings(staff)])
            if method == 'DELETE' and path.startswith('/bookings/'):
                staff = self._auth(request)
                bid = int(path.split('/')[-1])
                self.booking_service.cancelBooking(staff, bid)
                return (204, [], b'')
            if method == 'POST' and path.startswith('/bookings/') and path.endswith('/cancel'):
                return self._cancel_html(request)
            if method == 'POST' and path == '/rooms':
                staff = self._auth(request)
                self.auth.requireRole(staff, 'admin')
                data = self.parseJsonBody(request)
                r = self.room_service.createRoom(data.get('name', ''))
                return self._json(201, self._room_dict(r))
            if method == 'PATCH' and path.startswith('/rooms/'):
                staff = self._auth(request)
                self.auth.requireRole(staff, 'admin')
                rid = int(path.split('/')[2])
                data = self.parseJsonBody(request)
                r = self.room_service.renameRoom(rid, data.get('name', ''))
                return self._json(200, self._room_dict(r))
            if method == 'POST' and path.startswith('/rooms/') and path.endswith('/close'):
                staff = self._auth(request)
                self.auth.requireRole(staff, 'admin')
                rid = int(path.split('/')[2])
                self.room_service.closeRoom(rid)
                return (204, [], b'')
            if method == 'POST' and path == '/staff':
                staff = self._auth(request)
                self.auth.requireRole(staff, 'admin')
                data = self.parseJsonBody(request)
                s = self.staff_service.createStaff(data.get('name', ''), data.get('email', ''), data.get('role', 'staff'))
                return self._json(201, {'id': s.id, 'name': s.name, 'email': s.email, 'role': s.role, 'token': getattr(s, 'token', None)})
            if method == 'DELETE' and path.startswith('/staff/'):
                staff = self._auth(request)
                self.auth.requireRole(staff, 'admin')
                sid = int(path.split('/')[-1])
                self.staff_service.deleteStaff(sid)
                return (204, [], b'')
            raise ApiError(404, 'NOT_FOUND', 'not found')
        except ApiError as e:
            body = {'code': e.code, 'message': e.message}
            if e.code == 'ROOM_ALREADY_BOOKED':
                body['next_free_hour'] = e.next_free_hour
            return self._json(e.status, body)

    def _page(self, request):
        sid = self.readSessionCookie(request)
        staff = self.sessions.resolveSession(sid) if sid else None
        rooms = self.room_service.listOpenRooms()
        bookings = self.booking_service.listOwnBookings(staff) if staff else []
        return (200, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, rooms, bookings).encode())

    def _session(self, request):
        data = parse_qs(request.get('body', b'').decode())
        token = data.get('token', [''])[0]
        try:
            staff = self.auth.authenticate(token)
        except ApiError as e:
            return (401, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(None, self.room_service.listOpenRooms(), [], error=e.message).encode())
        sid = self.sessions.createSession(staff.id)
        resp = (303, [('Location', '/')], b'')
        self.setSessionCookie(resp, sid)
        return resp

    def _create_booking_json(self, request):
        staff = self._auth(request)
        data = self.parseJsonBody(request)
        if 'recurrence' in data or 'recurring' in data:
            raise ApiError(400, 'VALIDATION_ERROR', 'recurring bookings not supported')
        try:
            d = Date.fromisoformat(data['date'])
            roomId = int(data['roomId'])
            sh = int(data['startHour'])
            eh = int(data['endHour'])
        except Exception:
            raise ApiError(400, 'VALIDATION_ERROR', 'invalid booking fields')
        title = data.get('title', '')
        b = self.booking_service.createBooking(staff, roomId, d, sh, eh, title)
        return self._json(201, self._booking_dict(b))

    def _create_booking_html(self, request):
        sid = self.readSessionCookie(request)
        staff = self.sessions.resolveSession(sid) if sid else None
        if not staff:
            return (401, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(None, self.room_service.listOpenRooms(), [], error='sign in required').encode())
        data = parse_qs(request.get('body', b'').decode())
        if 'recurrence' in data or 'recurring' in data:
            return (400, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, self.room_service.listOpenRooms(), self.booking_service.listOwnBookings(staff), error='recurring bookings not supported').encode())
        try:
            d = Date.fromisoformat(data['date'][0])
            roomId = int(data['roomId'][0])
            sh = int(data['startHour'][0])
            eh = int(data['endHour'][0])
            title = data.get('title', [''])[0]
            b = self.booking_service.createBooking(staff, roomId, d, sh, eh, title)
            return (201, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, self.room_service.listOpenRooms(), self.booking_service.listOwnBookings(staff), message=f'Booking confirmed: {b.bookingDate} {b.startHour}:00-{b.endHour}:00').encode())
        except ApiError as e:
            return (e.status, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, self.room_service.listOpenRooms(), self.booking_service.listOwnBookings(staff), error=e.message, next_free=e.next_free_hour).encode())
        except Exception:
            return (400, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, self.room_service.listOpenRooms(), self.booking_service.listOwnBookings(staff), error='invalid booking fields').encode())

    def _cancel_html(self, request):
        sid = self.readSessionCookie(request)
        staff = self.sessions.resolveSession(sid) if sid else None
        if not staff:
            return (401, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(None, self.room_service.listOpenRooms(), [], error='sign in required').encode())
        bid = int(request['path'].split('/')[2])
        try:
            self.booking_service.cancelBooking(staff, bid)
            return (303, [('Location', '/')], b'')
        except ApiError as e:
            return (e.status, [('Content-Type', 'text/html; charset=utf-8')], self.renderHtmlPage(staff, self.room_service.listOpenRooms(), self.booking_service.listOwnBookings(staff), error=e.message).encode())

    def renderHtmlPage(self, staff, rooms, bookings, error=None, message=None, next_free=None):
        e = f'<p class=err>{html.escape(error)}</p>' if error else ''
        if next_free is not None:
            e += f'<p>Next free hour: {next_free}:00</p>'
        m = f'<p class=ok>{html.escape(message)}</p>' if message else ''
        if staff:
            head = f'<p>Signed in as {html.escape(staff.name)} ({html.escape(staff.role)})</p>'
            room_opts = ''.join(f"<option value='{r.id}'>{html.escape(r.name)}</option>" for r in rooms)
            today = Date.today()
            free = ''
            for r in rooms:
                booked = self.booking_service.repo.listBookingsForRoom(r.id, today)
                hours = [h for h in range(7, 20) if not any(b.startHour < h + 1 and h < b.endHour for b in booked)]
                free += f"<li>{html.escape(r.name)}: {', '.join(f'{h}:00' for h in hours) or 'none'}</li>"
            booking_form = f"<h2>Book</h2><form method=post action=/bookings><select name=roomId>{room_opts}</select><input type=date name=date value={today.isoformat()}><input type=number name=startHour min=7 max=19 value=7><input type=number name=endHour min=8 max=20 value=8><input name=title maxlength=60 placeholder='Title'><button>Book</button></form>"
            rows = ''
            for b in bookings:
                title_text = f' {html.escape(getattr(b, "title", "") or "")}'
                rows += f"<li>{b.bookingDate} {b.startHour}:00-{b.endHour}:00{title_text} room {b.roomId} <form method=post action=/bookings/{b.id}/cancel><button>Cancel</button></form></li>"
            body = f'{head}{booking_form}<h2>Rooms</h2><ul>{free}</ul><h2>My bookings</h2><ul>{rows}</ul>'
        else:
            room_list = ''.join(f'<li>{html.escape(r.name)}</li>' for r in rooms)
            body = f"<h2>Sign in</h2><form method=post action=/session><input name=token placeholder='API token'><button>Sign in</button></form><h2>Rooms</h2><ul>{room_list}</ul>"
        return f'<!doctype html><html><head><meta charset=utf-8><title>Booking</title></head><body><h1>Meeting rooms</h1>{e}{m}{body}</body></html>'

class Handler(BaseHTTPRequestHandler):
    app = None
    def _handle(self):
        length = int(self.headers.get('Content-Length', '0') or 0)
        body = self.rfile.read(length) if length else b''
        req = {'method': self.command, 'path': urlparse(self.path).path, 'headers': {k.lower(): v for k, v in self.headers.items()}, 'body': body, 'content_type': self.headers.get('Content-Type', '')}
        status, headers, out = self.app.handleRequest(req)
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        if out:
            self.wfile.write(out)
    do_GET = _handle
    do_POST = _handle
    do_DELETE = _handle
    do_PATCH = _handle
    def log_message(self, *args):
        pass
