"""One password for the page. It is asked once on each phone, then a cookie remembers it.

The page itself is public and holds nothing: only the race data is behind the door.
Changing the password shuts every phone out.
"""
import asyncio, hashlib, hmac, time
from collections import deque
from aiohttp import web

PRIVATE = ("/live", "/v1/", "/sync", "/home", "/replays/")
COOKIE, YEAR = "livetiming", 365 * 24 * 3600
TRIES = 20  # wrong passwords a minute, for everyone together: behind a host's proxy all phones look alike


def key(password):
    return hashlib.scrypt(password.encode(), salt=b"livetiming", n=2 ** 14, r=8, p=1).hex()


def guard(password):
    want = key(password) if password else None

    @web.middleware
    async def middleware(request, handler):
        if want and request.path.startswith(PRIVATE) and not hmac.compare_digest(request.cookies.get(COOKIE, "").encode(), want.encode()):
            return web.json_response(dict(error="password"), status=401)
        return await handler(request)
    return middleware


def login(password):
    wrong = deque()

    async def handler(request):
        try:
            given = str((await request.json())["password"])
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest()
        while wrong and wrong[0] < time.monotonic() - 60:
            wrong.popleft()
        if len(wrong) >= TRIES:
            raise web.HTTPTooManyRequests()
        r = web.json_response(dict(ok=True))
        if password:
            if not hmac.compare_digest(given.encode(), password.encode()):
                wrong.append(time.monotonic())
                await asyncio.sleep(1)
                return web.json_response(dict(error="password"), status=401)
            safe = request.secure or request.headers.get("X-Forwarded-Proto") == "https"
            r.set_cookie(COOKIE, key(password), max_age=YEAR, httponly=True, samesite="Lax", secure=safe)
        return r
    return handler
