import pytest

from app.repository import SqliteRepository
from app.service import (
    TokenAuthenticator, SessionStore, BookingService, RoomService, StaffService,
)
from app.web import BookingHttpHandler


@pytest.fixture
def repo(tmp_path):
    return SqliteRepository(str(tmp_path / 'test.db'))


@pytest.fixture
def services(repo):
    auth = TokenAuthenticator(repo)
    sessions = SessionStore(repo)
    bs = BookingService(repo)
    rs = RoomService(repo)
    ss = StaffService(repo)
    return auth, sessions, bs, rs, ss


@pytest.fixture
def app(repo, services):
    auth, sessions, bs, rs, ss = services
    return BookingHttpHandler(repo, auth, sessions, bs, rs, ss)
