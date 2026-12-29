"""A stand-in for the F1 server. It speaks the same protocol and sends a past race at its real rhythm.

The reader in feed.py cannot tell the difference, so a replay tests the whole chain:
connection, snapshot, partial updates, cuts and reconnections.
"""
import asyncio, bisect, copy, json, secrets, time
from aiohttp import web
from .feed import END
from .race import merge
from .sources import feed_date


class Simulator:
    def __init__(self, events, speed=1., start_lap=None, cut_every=None):
        self.events, self.speed, self.cut_every = events, speed, cut_every
        self.times = [e[0] for e in events]
        self.t0, self.origin = self._begin(start_lap), None
        self.state, self.applied = {}, 0

    def _begin(self, lap):
        """One minute before the start, or the moment the leader starts the lap asked for."""
        for t, topic, d in self.events:
            if lap and lap > 1 and topic == "LapCount" and d.get("CurrentLap") == lap:
                return t
            if (not lap or lap == 1) and topic == "SessionStatus" and d.get("Status") == "Started":
                return t - 60
        if lap and lap > 1:
            raise SystemExit(f"this race has no lap {lap}")
        return self.times[0]  # a recording begun after the start

    def now(self):
        if self.origin is None:  # the clock starts with the first client
            self.origin = time.monotonic()
        return self.t0 + (time.monotonic() - self.origin) * self.speed

    def snapshot(self, topics, i):
        """The merged state after the first i messages, as the F1 server sends it on connection."""
        for t, topic, d in self.events[self.applied:i]:
            self.state[topic] = merge(self.state.get(topic), copy.deepcopy(d))
        self.applied = max(i, self.applied)
        out = {k: v for k, v in self.state.items() if k in topics}
        return out | dict(Heartbeat=dict(Utc=feed_date(self.now())))

    async def negotiate(self, request):
        return web.json_response(dict(negotiateVersion=1, connectionId=secrets.token_hex(8), connectionToken=secrets.token_hex(8),
                                      availableTransports=[dict(transport="WebSockets", transferFormats=["Text"])]))

    async def hub(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        sender = None
        try:
            async for m in ws:
                for part in filter(None, m.data.split(END)):
                    d = json.loads(part)
                    if "protocol" in d:
                        await ws.send_str("{}" + END)
                    elif d.get("type") == 1 and d.get("target") == "Subscribe":
                        topics = set(d["arguments"][0])
                        i = bisect.bisect_right(self.times, self.now())
                        await ws.send_str(json.dumps(dict(type=3, invocationId=d["invocationId"], result=self.snapshot(topics, i))) + END)
                        sender = asyncio.create_task(self.play(ws, topics, i))
        finally:
            if sender:
                sender.cancel()
        return ws

    async def play(self, ws, topics, i):
        opened = pinged = time.monotonic()
        while not ws.closed:
            j, clock = bisect.bisect_right(self.times, self.now()), time.monotonic()
            batch = [json.dumps(dict(type=1, target="feed", arguments=[topic, d, feed_date(t)])) + END
                     for t, topic, d in self.events[i:j] if topic in topics]
            if batch:
                await ws.send_str("".join(batch))
            i = j
            if clock - pinged > 15:
                await ws.send_str(json.dumps(dict(type=6)) + END); pinged = clock
            if self.cut_every and clock - opened > self.cut_every:
                await ws.close()
                return
            await asyncio.sleep(.05)

    async def status(self, request):
        return web.json_response(dict(now=feed_date(self.now()), speed=self.speed, sent=bisect.bisect_right(self.times, self.now()), total=len(self.times)))

    def app(self):
        app = web.Application()
        app.add_routes([web.post("/signalrcore/negotiate", self.negotiate), web.get("/signalrcore", self.hub), web.get("/", self.status)])
        return app
