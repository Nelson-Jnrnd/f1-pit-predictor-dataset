"""The live server: follows the feed, records it, and serves the phone page and OpenF1-shaped tables."""
import asyncio, contextlib, json, logging, operator, re, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote_plus
from aiohttp import web
from . import feed, view
from .race import Race, when

WEB = Path(__file__).parent / "web"
log = logging.getLogger("livetiming.server")


class Live:
    def __init__(self, url, folder=None, forecaster=None, replay=False):
        self.url, self.forecaster, self.replay = url, forecaster, replay
        self.folder = Path(folder) if folder else None
        self.race, self.key, self.journal = Race(), None, None
        self.connected, self.received = False, None
        self.chances, self.version, self.done_laps = {}, 0, 0
        self.cpu, self.lapped = ThreadPoolExecutor(1), asyncio.Event()

    # ---- messages in

    def emit(self, topic, data, t, snapshot):
        if topic == "SessionInfo" and data.get("Key") not in (None, self.key):
            self.open(data["Key"], keep=self.key is None)
        self.received = time.monotonic()
        if topic != "Heartbeat" and self.journal:
            self.journal.write(json.dumps([t, topic, data, snapshot], separators=(",", ":")) + "\n")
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
        self.race, self.key, self.chances, self.done_laps = Race(), key, {}, 0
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
                        self.version += 1
            except Exception:
                log.exception("no chances for this lap")
            await asyncio.sleep(.2)

    # ---- pages out

    def view(self):
        age = None if self.received is None else round(time.monotonic() - self.received)
        return view.build(self.race, self.chances, forecast=self.forecaster is not None) | dict(connected=self.connected, silence=age, replay=self.replay)

    async def stream(self, request):
        """Server-sent events, at most one a second: the whole picture first, then only what changed.

        The browser reconnects by itself, and then gets the whole picture again.
        """
        r = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        await r.prepare(request)
        seen, sent, old = None, 0., {}
        with contextlib.suppress(ConnectionError, asyncio.CancelledError):
            while True:
                if self.version != seen or time.monotonic() - sent > 10:
                    seen, sent = self.version, time.monotonic()
                    new = json.loads(json.dumps(self.view()))
                    # `silence` always goes out: it tells the page how fresh the data is.
                    diff = view.changes(old, new) | dict(silence=new["silence"])
                    await r.write(f"event: {'changes' if old else 'picture'}\ndata: {json.dumps(diff, separators=(',', ':'))}\n\n".encode())
                    old = new
                await asyncio.sleep(1)
        return r

    async def table(self, request):
        rows = view.TABLES.get(request.match_info["name"])
        if rows is None:
            raise web.HTTPNotFound(text="tables: " + ", ".join(view.TABLES))
        return web.json_response(select(rows(self.race), request.rel_url.raw_query_string, self.key))

    def app(self):
        app = web.Application()
        app.add_routes([web.get("/live", self.stream), web.get("/v1/{name}", self.table),
                        web.get("/", lambda r: web.FileResponse(WEB / "index.html")), web.static("/", WEB)])

        async def background(app):
            tasks = [asyncio.create_task(feed.follow(self.url, self.emit, self.status))]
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
