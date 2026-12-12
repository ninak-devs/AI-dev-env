import json
from datetime import date, timedelta

from app.models import Staff, Room, hash_token


def make_staff(repo, name='Alice', email='alice@example.com', role='staff', token='tok-alice'):
    s = Staff(name=name, email=email, role=role, tokenHash=hash_token(token))
    s.id = repo.insertStaff(s)
    return s, token


def make_room(repo, name='Room1'):
    r = Room(name=name)
    r.id = repo.insertRoom(r)
    return r


def req(method, path, token=None, body=None, content_type='application/json', cookie=None):
    headers = {}
    if token:
        headers['x-api-token'] = token
    if cookie:
        headers['cookie'] = cookie
    if body is None:
        body_bytes = b''
    elif isinstance(body, bytes):
        body_bytes = body
    elif isinstance(body, str):
        body_bytes = body.encode()
    else:
        body_bytes = json.dumps(body).encode()
    return {'method': method, 'path': path, 'headers': headers, 'body': body_bytes, 'content_type': content_type}


def valid_weekday():
    d = date.today() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def past_weekday():
    d = date.today() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def far_future_weekday():
    d = date.today() + timedelta(days=35)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def next_saturday():
    d = date.today() + timedelta(days=1)
    while d.weekday() != 5:
        d += timedelta(days=1)
    return d


def login(app, token):
    body = f'token={token}'.encode()
    r = {'method': 'POST', 'path': '/session', 'headers': {}, 'body': body, 'content_type': 'application/x-www-form-urlencoded'}
    status, headers, out = app.handleRequest(r)
    assert status == 303
    cookie = None
    for k, v in headers:
        if k == 'Set-Cookie':
            cookie = v.split(';')[0]
    return cookie
