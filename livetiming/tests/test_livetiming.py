"""Run with: python -m unittest livetiming.tests.test_livetiming (needs only aiohttp)."""
import asyncio, contextlib, json, tempfile, time, unittest
from datetime import datetime
from pathlib import Path
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from livetiming import feed, sources, tracks, view
from livetiming.calendar import Calendar
from livetiming.export import pictures
from livetiming.race import Race, gap_value, merge, seconds, when
from livetiming.server import Live, select
from livetiming.simulator import Simulator

RACES = Path(__file__).resolve().parents[2] / "research" / "development-race" / "sources"
SPAIN, AUSTRIA = sources.load(RACES / "10"), sources.load(RACES / "11")  # the official feed as sent in 2024


def play(events, until=float("inf"), race=None):
    race = race or Race()
    for t, topic, d in events:
        if t > until:
            break
        race.apply(topic, d, t)
    return race


def snapshot_at(events, t):
    """What a client connecting at t receives."""
    sim = Simulator(events)
    out = sim.snapshot(set(feed.TOPICS), sum(e[0] <= t for e in events))
    return {k: json.loads(json.dumps(v)) for k, v in out.items()}


def lap_starts(events):
    return {d["CurrentLap"]: t for t, topic, d in events if topic == "LapCount"}


def stops(race):
    return {c.num: [(v["lap"], race.tyres(c, v["lap"] + 1)) for v in race.stops(c)] for c in race.cars.values()}


class Feed(unittest.TestCase):
    def test_partial_updates(self):
        x = merge(None, {"a": [{"v": 1}, {"v": 2}], "b": 1})
        merge(x, {"a": {"1": {"v": 3}, "2": {"v": 4}}})
        self.assertEqual(x, {"a": [{"v": 1}, {"v": 3}, {"v": 4}], "b": 1})
        merge(x, {"_deleted": ["b"], "a": {"_deleted": [0]}})
        self.assertEqual(x, {"a": [{"v": 3}, {"v": 4}]})

    def test_values(self):
        self.assertEqual([seconds("1:21.5"), seconds("21.5"), seconds("")], [81.5, 21.5, None])
        self.assertEqual([gap_value("LAP 12"), gap_value("+3.250"), gap_value("1L"), gap_value("")], [0., 3.25, "1L", None])
        self.assertEqual(when("2026-12-06T14:59:08.8891259Z") - when("2026-12-06T14:59:08"), .8891258239746094)


class RealRaces(unittest.TestCase):
    def test_official_stops(self):
        """Stops of the first two cars in Spain, and of the winner in Austria."""
        race = play(SPAIN)
        self.assertEqual(stops(race)[1], [(17, ("MEDIUM", 1)), (44, ("SOFT", 1))])
        self.assertEqual(stops(race)[4], [(23, ("MEDIUM", 1)), (47, ("SOFT", 4))])
        self.assertEqual(stops(play(AUSTRIA))[63], [(22, ("MEDIUM", 1)), (46, ("HARD", 1))])
        self.assertTrue(race.finished)
        self.assertEqual({c.done for c in race.cars.values() if race.line(c.num)["Position"] in ("1", "2")}, {66})

    def test_tyres_corrected_late_by_the_feed(self):
        """Austria: car 2 stops on lap 1. The feed first says 'unknown, not changed', then hard, then medium."""
        start = lap_starts(AUSTRIA)
        self.assertEqual(stops(play(AUSTRIA, start[4]))[2], [(1, (None, 1))])
        self.assertEqual(stops(play(AUSTRIA, start[10]))[2], [(1, ("HARD", 1))])
        self.assertEqual(stops(play(AUSTRIA))[2][0], (1, ("MEDIUM", 7)))

    def test_new_set_without_a_pit_visit_is_a_correction(self):
        """The feed sometimes replaces the starting set after the start. The car has not stopped."""
        race, line = Race(), lambda t, x, topic="TimingData": race.apply(topic, {"Lines": {"14": x}}, t)
        line(0, {"Stints": [{"Compound": "SOFT", "StartLaps": 0, "TotalLaps": 0}]}, "TimingAppData")
        race.apply("SessionStatus", {"Status": "Started"}, 10)
        line(100, {"NumberOfLaps": 1})
        line(125, {"Stints": {"1": {"Compound": "MEDIUM", "StartLaps": 0, "TotalLaps": 0}}}, "TimingAppData")
        self.assertEqual((race.stops(race.cars[14]), race.tyres(race.cars[14], 2)), ([], ("MEDIUM", 2)))
        # A real stop that we missed is still counted: the feed's own number of stops says so.
        line(200, {"NumberOfLaps": 2, "NumberOfPitStops": 1})
        line(225, {"Stints": {"2": {"Compound": "HARD", "StartLaps": 0, "TotalLaps": 0}}}, "TimingAppData")
        self.assertEqual([v["lap"] for v in race.stops(race.cars[14])], [2])

    def test_new_tyres_are_unknown_in_the_pits(self):
        inside = next(t for t, topic, d in SPAIN if topic == "TimingData" and d["Lines"].get("63", {}).get("NumberOfPitStops") == 1)
        race = play(SPAIN, inside + 1)
        c = race.cars[63]
        self.assertTrue(c.in_pit)
        self.assertEqual(race.tyres(c, c.done + 2), (None, None))

    def test_late_connection(self):
        """Connecting at mid-race gives the same stops and tyres. Lap dates are estimates, marked as such."""
        t = lap_starts(SPAIN)[40]
        full, late = play(SPAIN, t), Race()
        for topic in feed.TOPICS:
            snap = snapshot_at(SPAIN, t)
            if topic in snap:
                late.apply(topic, snap[topic], t, snapshot=True)
        self.assertEqual({c.num: c.done for c in full.cars.values()}, {c.num: c.done for c in late.cars.values()})
        a, b = stops(full), stops(late)
        # Up to one lap of difference: the feed counts tyre laps a little after the line.
        for car in a:
            self.assertEqual(len(a[car]), len(b[car]), car)
            for (x, tx), (y, ty) in zip(a[car], b[car]):
                self.assertLessEqual(abs(x - y), 1)
                self.assertEqual(tx, ty)
        self.assertTrue(all(x["estimated"] for c in late.cars.values() for x in c.laps.values()))
        off = [abs(late.cars[n].laps[k]["t1"] - x["t1"]) for n, c in full.cars.items() for k, x in c.laps.items()]
        self.assertLess(sorted(off)[len(off) // 2], 8.)

    def test_qualifying_goes_on_after_its_first_part(self):
        for name, after_q1 in (("Qualifying", False), ("Race", True)):
            race = Race()
            race.apply("SessionInfo", dict(Name=name), 0)
            for t, (status, over) in enumerate((("Started", False), ("Finished", after_q1), ("Started", False), ("Finalised", True))):
                race.apply("SessionStatus", dict(Status=status), t)
                self.assertEqual(race.finished, over, (name, status))

    def test_nothing_changes_the_past(self):
        """A picture depends only on messages already received: the same messages give the same picture."""
        t = lap_starts(AUSTRIA)[30]
        cut = [e for e in AUSTRIA if e[0] <= t]
        self.assertEqual(view.build(play(AUSTRIA, t), {}), view.build(play(cut), {}))

    def test_track_status_in_old_and_new_words(self):
        """Until 2025 race control wrote 'VIRTUAL SAFETY CAR DEPLOYED' and set the red flag field. Not in 2026."""
        for kind, message in (("vsc", dict(Message="VIRTUAL SAFETY CAR DEPLOYED")), ("vsc", dict(Message="VSC DEPLOYED")),
                              ("red", dict(Message="RED FLAG", Flag="RED")), ("red", dict(Message="RED FLAG - RACE SUSPENDED")),
                              ("green", dict(Message="INCIDENT INVOLVING CAR 6 (HAD) NOTED - RED FLAG INFRINGEMENT"))):
            race = Race()
            race.apply("RaceControlMessages", {"Messages": [{"Utc": "2026-12-06T13:05:28"} | message]}, 0)
            self.assertEqual(race.track(), kind, message)
            race.apply("RaceControlMessages", {"Messages": {"1": {"Utc": "2026-12-06T13:06:20", "Flag": "CLEAR", "Scope": "Track", "Message": "TRACK CLEAR"}}}, 0)
            self.assertEqual(race.track(), "green")

    def test_track_status_without_words(self):
        race = Race()
        race.apply("SessionData", {"StatusSeries": [{"Utc": "2026-12-06T13:05:28.322Z", "TrackStatus": "VSCDeployed"}]}, 0)
        self.assertEqual(race.track(), "vsc")
        race.apply("SessionData", {"StatusSeries": {"1": {"Utc": "2026-12-06T13:06:20.457Z", "TrackStatus": "AllClear"}}}, 0)
        self.assertEqual(race.track(), "green")

    def test_replay_file_rebuilds_every_picture(self):
        shown, old, n = {}, {}, 0
        for _, new in pictures(AUSTRIA[:40000], None):
            diff = view.changes(old, new)
            cars = shown.get("cars", {})
            for k, v in diff.pop("cars", {}).items():
                cars[k] = {**cars.get(k, {}), **v}
            shown = {**shown, **diff, "cars": cars}
            self.assertEqual({c["num"]: c for c in new["cars"]}, cars)
            old, n = new, n + 1
        self.assertGreater(n, 100)


class Places(unittest.TestCase):
    def test_timing_points_are_learned_from_the_race(self):
        race = play(SPAIN, lap_starts(SPAIN)[12])
        picture = view.build(race, {})
        # Measured against the real lap times of OpenF1, for the sectors of that race.
        self.assertEqual(21, len(picture["points"]))
        self.assertAlmostEqual(.291, picture["points"][6], delta=.01)
        self.assertAlmostEqual(.694, picture["points"][14], delta=.01)
        self.assertEqual("catalunya", picture["circuit"])
        moving = [c for c in picture["cars"] if not c["out"]]
        self.assertTrue(all(0 <= race.now - race.started - c["at"][0] < 30 for c in moving))

    def test_another_colour_for_an_earlier_point_does_not_move_the_car(self):
        race = play(SPAIN, lap_starts(SPAIN)[12])
        num, (t, i, j) = next((n, x) for n, x in race.passes.last.items() if x[1] == 1 and x[2] > 1)
        race.apply("TimingData", dict(Lines={str(num): dict(Sectors={"1": dict(Segments={str(j - 1): dict(Status=2051)})})}), t + 1)
        self.assertEqual((t, i, j), race.passes.last[num])

    def test_every_race_of_the_calendar_has_its_track_or_says_so(self):
        names = {x["name"] for x in json.loads((Path(tracks.__file__).parent / "calendar.json").read_text())}
        missing = {n for n in names if not tracks.track(tracks.circuit(dict(Meeting=dict(Name=n, Circuit=dict(Key=153 if n == "Spanish Grand Prix" else None)))))}
        self.assertEqual({"Portuguese Grand Prix", "Turkish Grand Prix"}, missing)  # no GPS before 2027
        for path in tracks.FOLDER.glob("*.json"):
            x = tracks.track(path.stem)
            self.assertTrue(len(x["line"]) == tracks.POINTS and 3000 < x["length"] < 7200 and 0 < x["sectors"][0] < x["sectors"][1] < 1, path.stem)


class Chain(unittest.IsolatedAsyncioTestCase):
    """The real reader against the simulator, over a real connection."""

    async def follow(self, events, seconds_of_race, speed, folder, cut_every=None, lap=None):
        sim = Simulator(events, speed, lap, cut_every)
        runner = web.AppRunner(sim.app(), shutdown_timeout=.1)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/signalrcore"
        live = Live(url, folder)
        task = asyncio.create_task(feed.follow(url, live.emit, live.status))
        cuts, was = 0, False
        for _ in range(int(seconds_of_race / speed / .05)):
            await asyncio.sleep(.05)
            cuts += was and not live.connected
            was = live.connected
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await runner.cleanup()
        if live.journal:
            live.journal.close()
        return live, sim, cuts

    async def test_live_equals_direct_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            live, _, _ = await self.follow(AUSTRIA, 1500, 300, folder)
            race = live.race
            direct = play(AUSTRIA, race.now)
            self.assertGreater(race.lap, 10)
            self.assertEqual(stops(race), stops(direct))
            a, b = ({(c.num, n): x["t1"] for c in r.cars.values() for n, x in c.laps.items()} for r in (race, direct))
            self.assertEqual(a.keys(), b.keys())
            self.assertLess(max(abs(a[k] - b[k]) for k in a), .002)  # the feed's dates have milliseconds

            # A restarted server finds the race again in its recording.
            again = Live("", folder)
            again.open(live.key, keep=True)
            again.journal.close()
            self.assertEqual(view.build(again.race, {}), view.build(race, {}))

    async def test_cuts(self):
        """The line is cut every 2 seconds, which is 10 minutes of race. No stop may be lost or doubled."""
        with tempfile.TemporaryDirectory() as folder:
            live, _, cuts = await self.follow(SPAIN, 3600, 300, folder, cut_every=2, lap=8)
            self.assertGreaterEqual(cuts, 2)
            direct, race = play(SPAIN, live.race.now), live.race
            for c in direct.cars.values():
                a, b = [v["lap"] for v in direct.stops(c)], [v["lap"] for v in race.stops(race.cars[c.num])]
                self.assertEqual(len(a), len(b), (c.num, a, b))
                self.assertTrue(all(abs(x - y) <= 1 for x, y in zip(a, b)), (c.num, a, b))


class Tables(unittest.TestCase):
    def test_filters(self):
        race = play(SPAIN)
        rows = view.laps(race)
        self.assertEqual(len(select(rows, "session_key=latest&driver_number=4&lap_number>=60", None)), 7)
        self.assertEqual(len(select(rows, "driver_number=4&lap_number%3E64", None)), 2)
        self.assertEqual(len(view.pit(race)), 42)
        self.assertEqual(select(view.stints(race), "driver_number=1&stint_number=3", None)[0]["compound"], "SOFT")


class Phone(unittest.IsolatedAsyncioTestCase):
    """What the phone page asks the server."""

    async def client(self, live):
        client = TestClient(TestServer(live.app()))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client

    async def test_password(self):
        client = await self.client(Live("http://127.0.0.1:9", password="monza"))
        for path in ("/home", "/live", "/sync", "/replays/x", "/v1/laps"):
            self.assertEqual((await client.get(path)).status, 401, path)
        self.assertEqual((await client.get("/")).status, 200)  # the page asks for the password itself
        self.assertEqual((await client.post("/login", json=dict(password="spa"))).status, 401)
        self.assertEqual((await client.get("/home")).status, 401)
        self.assertEqual((await client.post("/login", json=dict(password="monza"))).status, 200)
        self.assertEqual((await client.get("/home")).status, 200)

    async def picture(self, client, delay):
        async with client.get("/live", params=dict(delay=delay)) as r:
            event = (await r.content.readline()).decode().split()[1]
            return event, json.loads((await r.content.readline())[6:])

    async def test_a_late_tv_is_never_spoiled(self):
        live = Live("")
        client = await self.client(live)
        now = time.monotonic()
        live.pictures.clear()
        live.pictures.extend((now - ago, dict(lap=lap, silence=0, cars=[])) for ago, lap in ((90, 10), (50, 11), (5, 12)))
        self.assertEqual([(await self.picture(client, d))[1]["lap"] for d in (0, 30, 60)], [12, 11, 10])
        event, left = await self.picture(client, 120)  # nothing is that old yet
        self.assertEqual(event, "soon")
        self.assertAlmostEqual(left, 30, delta=2)
        self.assertEqual((await client.get("/live?delay=x")).status, 400)

    async def test_measure_the_delay_of_the_tv(self):
        """Also right after a late connection, when no line crossing was seen."""
        start = lap_starts(SPAIN)[40]
        live = Live("")
        client = await self.client(live)
        self.assertIsNone((await (await client.get("/sync")).json())["ago"])
        snap = snapshot_at(SPAIN, start + 25)
        for topic in feed.TOPICS:
            if topic in snap:
                live.emit(topic, snap[topic], start + 25, True)
        self.assertAlmostEqual((await (await client.get("/sync")).json())["ago"], 25, delta=1.5)

    async def test_a_tv_that_is_not_late(self):
        """The crossing is seen on TV just before its message arrives: this is no delay of a whole lap."""
        start = lap_starts(SPAIN)
        live = Live("")
        client = await self.client(live)
        live.race, live.received = play(SPAIN, start[41] - 2), time.monotonic()
        self.assertEqual((await (await client.get("/sync")).json())["ago"], 0)

    async def test_the_reader_survives_any_answer(self):
        calls = []

        async def odd(request):
            calls.append(1)
            return web.json_response(dict(error="try later"))
        app = web.Application()
        app.add_routes([web.post("/negotiate", odd)])
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        live = Live(str(server.make_url("")).rstrip("/"))
        client = await self.client(live)
        await asyncio.sleep(2.5)
        self.assertGreaterEqual(len(calls), 2)
        self.assertEqual((await client.get("/health")).status, 200)
        live.tasks[0].cancel()
        await asyncio.sleep(.1)
        self.assertEqual((await client.get("/health")).status, 500)

    async def test_another_session_starts_from_nothing(self):
        live = Live("")
        client = await self.client(live)
        live.pictures.clear()
        put = lambda key, *cars: live.pictures.append((time.monotonic(), dict(key=key, silence=0, cars=[dict(num=n) for n in cars])))
        put(1, 4, 81)
        async with client.get("/live") as r:
            events = []
            for key, cars in ((2, [4]), (None, [])):
                event = (await r.content.readline()).decode().split()[1]
                events.append((event, sorted(json.loads((await r.content.readline())[6:])["cars"])))
                await r.content.readline()
                if key:
                    put(key, *cars)
        self.assertEqual(events, [("picture", ["4", "81"]), ("picture", ["4"])])

    async def test_a_race_can_be_replayed_afterwards(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Live("", folder)
            live.race, live.key = Race(), 11
            last = None
            for t, topic, d in AUSTRIA:
                live.race.apply(topic, d, t)
                if last is None or t - last > 30:
                    last = t
                    live.save(json.loads(json.dumps(live.view())))
            client = await self.client(live)
            home = await (await client.get("/home")).json()
            mine = next(r for r in home["replays"] if r["id"] == "11")
            self.assertEqual(mine["date"], "2024-06-30")
            shown = {}
            for _, change in await (await client.get("/replays/11")).json():
                cars = shown.get("cars", {})
                for k, v in change.pop("cars", {}).items():
                    cars[k] = cars.get(k, {}) | v
                shown |= change | dict(cars=cars)
            self.assertTrue(shown["finished"])
            # The order of the whole field, not the one when the winner crossed the line.
            final = {str(c["num"]): (c["pos"], c["lap"]) for c in live.view()["cars"]}
            self.assertEqual({n: (c["pos"], c["lap"]) for n, c in shown["cars"].items()}, final)
            self.assertEqual(shown["cars"]["63"]["pos"], 1)
            self.assertEqual([s[:2] for s in shown["cars"]["63"]["sets"]], [["MEDIUM", 1], ["MEDIUM", 23], ["HARD", 47]])
            for other in home["replays"]:
                self.assertEqual((await client.get("/replays/" + other["id"])).status, 200)

    def test_next_race(self):
        at = lambda s: Calendar().next(datetime.fromisoformat(s))[0]["place"]
        self.assertEqual(at("2027-01-01T00:00:00+00:00"), "Bahrain")
        self.assertEqual(at("2027-03-14T16:00:00+00:00"), "Bahrain")  # still running
        self.assertEqual(at("2027-03-15T00:00:00+00:00"), "Jeddah")

    def test_neutral_periods(self):
        race = play(AUSTRIA)
        kinds = view.neutral(race)
        self.assertTrue(all(a <= (b or a) and s <= (e or s) for _, a, b, s, e in kinds))
        self.assertEqual(sum(k == "vsc" for k, *_ in kinds), len(race.periods()["vsc"]))


if __name__ == "__main__":
    unittest.main()
