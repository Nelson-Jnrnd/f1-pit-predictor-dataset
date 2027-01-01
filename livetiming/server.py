"""The live server: follows the feed, records it, and serves the phone page and OpenF1-shaped tables."""
import asyncio, contextlib, gzip, json, logging, operator, re, time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote_plus
from aiohttp import web
from . import door, feed, view
from .calendar import Calendar
from .race import Race, when

WEB, DEMO = Path(__file__).parent / "web", Path(__file__).parent / "demo"
KEEP = 150  # seconds of pictures kept, for phones that wait for a late TV
log = logging.getLogger("livetiming.server")


class Live:
    def __init__(self, url, folder=None, forecaster=None, replay=False, password=None):
        self.url, self.forecaster, self.replay, self.password = url, forecaster, replay, password
        self.folder = Path(folder) if folder else None
        self.race, self.key, self.journal = Race(), None, None
        self.connected, self.received = False, None
        self.chances, self.past, self.version, self.done_laps = {}, {}, 0, 0
        self.pictures = deque()  # (monotonic time, picture), oldest first
        self.saved, self.saved_at, self.save_until = {}, None, None  # last picture written to the replay of this race
        self.tasks = []
        self.calendar = Calendar(self.folder)
        self.cpu, self.lapped = ThreadPoolExecutor(1), asyncio.Event()

    # ---- messages in

    def emit(self, topic, data, t, snapshot):
        if topic == "SessionInfo" and data.get("Key") not in (None, self.key):
            self.open(data["Key"], keep=self.key is None)
        self.received = time.monotonic()
        if topic != "Heartbeat" and self.journal:
            try:
                self.journal.write(json.dumps([t, topic, data, snapshot], separators=(",", ":")) + "\n")
            except OSError as e:  # a full disk must not stop the race
                log.error("recording stopped: %s", e)
                self.journal = None
        self.take(topic, data, t, snapshot)

    def take(self, topic, data, t, snapshot):
        try:
            self.race.apply(topic, data, t, snapshot)
        except Exception:  # one odd message must not stop a race
            log.exception("message ignored: %s %.200s", topic, data)
        self.version += 1
        laps = sum(c.done for c in self.race.cars.values())
        if laps != self.done_laps:
            self.done_laps = laps
            self.lapped.set()

    def open(self, key, keep):
        """A new session starts from nothing. After a restart, the recording of the same session is read back."""
        if self.journal:
            self.journal.close()
        self.race, self.key, self.chances, self.past, self.done_laps = Race(), key, {}, {}, 0
        self.saved, self.saved_at, self.save_until = {}, None, None
        if not self.folder:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{int(key)}.jsonl"
        if path.exists() and keep:
            for line in path.read_text().splitlines():
                with contextlib.suppress(ValueError):
                    t, topic, data, snapshot = json.loads(line)
                    self.take(topic, data, t, snapshot)
            log.info("recording read back: %s", path)
        self.journal = open(path, "a", buffering=1)

    def status(self, connected):
        if connected != self.connected:
            self.connected = connected
            self.version += 1
            log.info("feed %s", "connected" if connected else "lost")

    async def forecast(self):
        """After each lap end, compute the chances. Laps that end meanwhile share the next run."""
        while True:
            await self.lapped.wait()
            self.lapped.clear()
            race = self.race
            try:
                # The table is built here, in the same thread as the messages, so it cannot change under us.
                table = self.forecaster.table(race)
                if table is not None:
                    chances = await asyncio.get_running_loop().run_in_executor(self.cpu, self.forecaster.from_table, table)
                    if race is self.race:
                        self.chances = chances
                        view.remember(self.past, chances)
                        self.version += 1
            except Exception:
                log.exception("no chances for this lap")
            await asyncio.sleep(.2)

    # ---- pages out

    def view(self):
        age = None if self.received is None else round(time.monotonic() - self.received)
        return view.build(self.race, self.chances, self.forecaster is not None, self.past) | dict(connected=self.connected, silence=age, replay=self.replay)

    async def draw(self):
        """Take at most one picture a second. Every phone is served from these pictures."""
        seen, drawn = None, 0.
        while True:
            clock = time.monotonic()
            if self.version != seen or clock - drawn > 10:
                seen, drawn = self.version, clock
                try:
                    picture = json.loads(json.dumps(self.view()))
                    self.pictures.append((clock, picture))
                    while len(self.pictures) > 1 and self.pictures[1][0] < clock - KEEP:
                        self.pictures.popleft()
                    self.save(picture)
                except Exception:
                    log.exception("no picture this second")
            await asyncio.sleep(1)

    def save(self, picture):
        """Keep the pictures of a race as it runs, so it can be replayed on the phone afterwards."""
        now = self.race.now
        if not self.folder or picture["session"] != "Race" or not picture["started"]:
            return
        if picture["finished"] and not self.saved:
            return  # started after the end: nothing was seen of this race
        # Behind the winner, places still change until everyone is home.
        self.save_until = (self.save_until or now + 600) if picture["finished"] else None
        last = self.race.closed or self.save_until and now > self.save_until
        if self.saved.get("last") or self.saved_at and now - self.saved_at < 4 and not last:
            return
        keep = {k: v for k, v in picture.items() if k not in ("silence", "connected", "replay")}
        folder = self.folder / "replays"
        folder.mkdir(parents=True, exist_ok=True)
        # The first picture after a restart is marked, since it says nothing of what has disappeared.
        change = view.changes(self.saved, keep) if self.saved else keep | dict(full=True, cars={c["num"]: c for c in keep["cars"]})
        with open(folder / f"{int(self.key)}.jsonl", "a") as f:
            f.write(json.dumps([round(now), change], separators=(",", ":"), ensure_ascii=False) + "\n")
        self.saved, self.saved_at = keep | dict(last=bool(last)), now

    async def stream(self, request):
        """Server-sent events, at most one a second: the whole picture first, then only what changed.

        `?delay=30` sends the race as it was 30 seconds ago, for a TV that runs late: nothing newer
        reaches the phone. The browser reconnects by itself, and then gets the whole picture again.
        A server younger than the delay says how many seconds are left (`soon`).
        """
        try:
            delay = min(max(float(request.query.get("delay", 0)), 0.), 120.)
        except ValueError:
            raise web.HTTPBadRequest(text="delay is a number of seconds")
        r = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        await r.prepare(request)
        sent, old, told = None, {}, None
        with contextlib.suppress(ConnectionError, asyncio.CancelledError):
            while True:
                at = time.monotonic() - delay
                last = next((p for p in reversed(self.pictures) if p[0] <= at), None)
                if last is None and self.pictures and (left := round(self.pictures[0][0] - at)) != told:
                    told = left
                    await r.write(f"event: soon\ndata: {left}\n\n".encode())
                if last and last is not sent:
                    sent, new = last, last[1]
                    if old and old.get("key") != new.get("key"):
                        old = {}  # another session: other cars
                    # `silence` always goes out: it tells the page how fresh the data is.
                    diff = view.changes(old, new) | dict(silence=new["silence"])
                    await r.write(f"event: {'changes' if old else 'picture'}\ndata: {json.dumps(diff, separators=(',', ':'))}\n\n".encode())
                    old = new
                await asyncio.sleep(.5)
        return r

    async def sync(self, request):
        """Seconds since the leader last crossed the line. Asked when it happens on TV, this is the TV's delay.

        Almost a whole lap means that the TV shows a crossing we have not received yet: it is not late.
        """
        line, before = (None, None) if self.race.finished else (self.race.lap_start(), self.race.lap_start(1))
        if line is None:
            return web.json_response(dict(ago=None))
        ago = max(self.race.now - line + time.monotonic() - self.received, 0.)
        if before and ago > line - before - 8:
            ago = 0.
        return web.json_response(dict(ago=round(ago, 1)))

    async def health(self, request):
        """The host starts the server again when this fails."""
        if any(t.done() for t in self.tasks):
            raise web.HTTPInternalServerError(text="a task has stopped")
        return web.Response(text="ok")

    def replays(self):
        """{id: (file, name, date)}: the races we recorded, then the one that comes with the tool."""
        out = {}
        for path in sorted((self.folder / "replays").glob("*.jsonl"), reverse=True) if self.folder else []:
            with contextlib.suppress(ValueError, KeyError), open(path) as f:
                first = json.loads(f.readline())[1]
                out[path.stem] = path, first["name"], first["date"]
        for path in sorted(DEMO.glob("*.json.gz")):
            date, name = path.name.removesuffix(".json.gz").split("_", 1)
            if any(d == date for *_, d in out.values()):
                continue  # our own recording of that race is there already
            out[path.name.removesuffix(".json.gz")] = path, name.replace("-", " "), date
        return out

    async def home(self, request):
        """What the page shows between races."""
        running = self.key if self.race.started and not self.race.finished else None
        return web.json_response(dict(next=self.calendar.next(), replays=[
            dict(id=k, name=name, date=date) for k, (path, name, date) in self.replays().items() if path.stem != str(running)]))

    async def one_replay(self, request):
        path = self.replays().get(request.match_info["id"], [None])[0]
        if path is None:
            raise web.HTTPNotFound()
        if path.suffix == ".gz":
            text = gzip.decompress(path.read_bytes()).decode()
        else:
            lines = []
            for line in path.read_text().splitlines():
                with contextlib.suppress(ValueError):  # a line cut by a crash
                    json.loads(line)
                    lines.append(line)
            text = "[" + ",".join(lines) + "]"
        r = web.Response(text=text, content_type="application/json")
        r.enable_compression()
        return r

    async def table(self, request):
        rows = view.TABLES.get(request.match_info["name"])
        if rows is None:
            raise web.HTTPNotFound(text="tables: " + ", ".join(view.TABLES))
        return web.json_response(select(rows(self.race), request.rel_url.raw_query_string, self.key))

    def app(self):
        async def fresh(request, response):
            response.headers.setdefault("Cache-Control", "no-cache")  # a new version of the page shows at once

        app = web.Application(middlewares=[door.guard(self.password)])
        app.on_response_prepare.append(fresh)
        app.add_routes([web.get("/live", self.stream), web.get("/v1/{name}", self.table), web.get("/sync", self.sync),
                        web.get("/home", self.home), web.get("/replays/{id}", self.one_replay), web.post("/login", door.login(self.password)),
                        web.get("/health", self.health), web.get("/", lambda r: web.FileResponse(WEB / "index.html")), web.static("/", WEB)])

        async def background(app):
            tasks = self.tasks = [asyncio.create_task(x) for x in (feed.follow(self.url, self.emit, self.status), self.draw(), self.calendar.follow())]
            if self.forecaster:
                tasks.append(asyncio.create_task(self.forecast()))
            yield
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.journal:
                self.journal.close()
        app.cleanup_ctx.append(background)
        return app


OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "=": operator.eq}


def select(rows, query, key):
    """OpenF1's filters: driver_number=4&lap_number>=10&date>2026-03-08T04:10:00"""
    for part in filter(None, unquote_plus(query).split("&")):
        m = re.match(r"(\w+)(>=|<=|>|<|=)(.*)", part)
        if not m:
            raise web.HTTPBadRequest(text=f"cannot read the filter {part!r}")
        name, op, want = m.groups()
        if name in ("session_key", "meeting_key") and want == "latest":
            continue

        def keep(row):
            have = row.get(name)
            if have is None:
                return False
            if isinstance(have, bool):
                return have == (want.lower() == "true")
            if isinstance(have, (int, float)):
                try:
                    return OPS[op](have, float(want))
                except ValueError:
                    return False
            if name.startswith("date") and when(want):
                return OPS[op](when(have), when(want))
            return OPS[op](str(have), want)
        rows = [r for r in rows if keep(r)]
    return rows
