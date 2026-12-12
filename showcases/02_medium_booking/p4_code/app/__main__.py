import logging, os, sys
from http.server import ThreadingHTTPServer
from .models import Staff, hash_token
from .repository import SqliteRepository
from .service import TokenAuthenticator, SessionStore, BookingService, RoomService, StaffService, RetentionJob
from .web import BookingHttpHandler, Handler

def main():
    logging.basicConfig(level=logging.INFO)
    db_path = os.environ.get('DB_PATH', 'bookings.sqlite3')
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    repo = SqliteRepository(db_path)
    auth = TokenAuthenticator(repo)
    sessions = SessionStore(repo)
    bs = BookingService(repo)
    rs = RoomService(repo)
    ss = StaffService(repo)
    if not repo.listStaff():
        token = os.environ.get('ADMIN_TOKEN')
        s = Staff(name=os.environ.get('ADMIN_NAME', 'Admin'), email=os.environ.get('ADMIN_EMAIL', 'admin@example.com'), role='admin')
        if token:
            s.tokenHash = hash_token(token)
        else:
            token = s.issueToken()
        s.id = repo.insertStaff(s)
        print(f'admin token: {token}', file=sys.stderr)
    app = BookingHttpHandler(repo, auth, sessions, bs, rs, ss)
    Handler.app = app
    RetentionJob(repo).startScheduler()
    port = int(os.environ.get('PORT', '8000'))
    server = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print(f'listening on {port}', file=sys.stderr)
    server.serve_forever()

if __name__ == '__main__':
    main()
