"""Reads the official F1 feed (SignalR Core over a WebSocket), or our simulator, which speaks the same way.

On 2026-12-29 the official server answered without an account for every topic in TOPICS. It refused
car telemetry and GPS positions, which we do not use. We ask for nothing that needs an account.
"""
import asyncio, json, logging, time
import aiohttp
from .race import when

OFFICIAL = "https://livetiming.formula1.com/signalrcore"
TOPICS = ["Heartbeat", "SessionInfo", "SessionStatus", "SessionData", "TrackStatus", "RaceControlMessages", "LapCount",
          "DriverList", "WeatherData", "TimingData", "TimingAppData"]  # order used when a snapshot is applied
END = "\x1e"  # every SignalR message ends with this character
SILENCE = 40.  # the server pings every 15 seconds; past this the line is dead
log = logging.getLogger("livetiming.feed")


async def connect_once(url, http, emit):
    """One connection. Calls emit(topic, data, t, snapshot) until the line breaks."""
    async with http.post(url + "/negotiate?negotiateVersion=1") as r:
        r.raise_for_status()
        token = (await r.json())["connectionToken"]
    async with http.ws_connect(url, params={"id": token}, max_msg_size=0) as ws:
        await ws.send_str(json.dumps(dict(protocol="json", version=1)) + END)
        await ws.send_str(json.dumps(dict(type=1, invocationId="1", target="Subscribe", arguments=[TOPICS])) + END)
        while True:
            m = await ws.receive(timeout=SILENCE)
            if m.type != aiohttp.WSMsgType.TEXT:
                raise ConnectionError(f"feed closed ({m.type.name})")
            for part in filter(None, m.data.split(END)):
                d = json.loads(part)
                kind = d.get("type")
                if kind == 3:
                    if d.get("error"):
                        raise ConnectionError(d["error"])
                    result = d.get("result") or {}
                    t = when((result.get("Heartbeat") or {}).get("Utc")) or time.time()
                    for topic in TOPICS:
                        if topic in result:
                            emit(topic, result[topic], t, True)
                elif kind == 1 and d.get("target") == "feed":
                    topic, data, sent = d["arguments"][:3]
                    emit(topic, data, when(sent) or time.time(), False)
                elif kind == 6:
                    await ws.send_str(json.dumps(dict(type=6)) + END)
                elif kind == 7:
                    raise ConnectionError(d.get("error") or "the server closed the connection")


async def follow(url, emit, status=lambda connected: None):
    """Stay connected for ever. After a cut, wait 1, 2, 4... up to 30 seconds."""
    wait = 1.
    async with aiohttp.ClientSession(trust_env=True, headers={"User-Agent": "livetiming"}) as http:
        while True:
            began = time.monotonic()

            def got(*message):
                status(True)
                emit(*message)
            try:
                await connect_once(url, http, got)
            except (aiohttp.ClientError, ConnectionError, asyncio.TimeoutError, OSError, json.JSONDecodeError) as e:
                log.warning("feed lost: %s", e or type(e).__name__)
            status(False)
            if time.monotonic() - began > 60:
                wait = 1.
            await asyncio.sleep(wait)
            wait = min(wait * 2, 30.)
