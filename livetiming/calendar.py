"""The next races, from OpenF1's calendar. The copy in calendar.json is used until OpenF1 answers."""
import asyncio, json, logging, time
from datetime import datetime, timezone
from pathlib import Path
import aiohttp
from .sources import API

DAY = 24 * 3600.
log = logging.getLogger("livetiming.calendar")


async def download(year):
    async with aiohttp.ClientSession(trust_env=True, headers={"User-Agent": "livetiming"}, raise_for_status=True) as http:
        async with http.get(API + "sessions", params=dict(year=year, session_name="Race")) as r:
            sessions = await r.json()
        async with http.get(API + "meetings", params=dict(year=year)) as r:
            names = {m["meeting_key"]: m["meeting_name"] for m in await r.json()}
    return [dict(name=names.get(s["meeting_key"]) or s["location"], place=s["location"], start=s["date_start"], end=s["date_end"])
            for s in sessions if not s.get("is_cancelled")]


class Calendar:
    def __init__(self, folder=None):
        self.copy = folder and folder / "calendar.json"
        path = self.copy if self.copy and self.copy.exists() else Path(__file__).parent / "calendar.json"
        self.races = json.loads(path.read_text())

    def next(self, now=None, n=3):
        now = now or datetime.now(timezone.utc)
        return [r for r in sorted(self.races, key=lambda r: r["start"]) if datetime.fromisoformat(r["end"]) > now][:n]

    async def follow(self):
        """Ask again every day. Dates move, and the season after this one appears some day."""
        while True:
            try:
                year, races = time.gmtime().tm_year, []
                for y in (year, year + 1):
                    try:
                        races += await download(y)
                    except aiohttp.ClientResponseError as e:
                        if e.status != 404:  # OpenF1's way to say that the year is empty
                            raise
                if races:
                    self.races = races
                    if self.copy:
                        self.copy.parent.mkdir(parents=True, exist_ok=True)
                        self.copy.write_text(json.dumps(races, ensure_ascii=False))
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, KeyError) as e:
                log.warning("calendar not updated: %s", e or type(e).__name__)
            await asyncio.sleep(DAY)
