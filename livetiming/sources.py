"""Past races as a list of feed messages: (time sent, topic, data), in order.

Three sources, from most to least faithful:
- archive:   the official feed as it was sent, in the archive's .jsonStream files
- recording: a session recorded by our own server
- openf1:    a race rebuilt from OpenF1's published tables, put back in the shape of the feed
"""
import gzip, json, math, statistics, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from . import tracks
from .race import when

API = "https://api.openf1.org/v1/"
TABLES = ("laps", "position", "intervals", "pit", "stints", "race_control", "weather", "drivers")


def read_text(path):
    path = Path(path)
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return raw.decode("utf-8-sig")


def feed_date(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def load(source, cache=None):
    """`source` is a folder of .jsonStream files, a recording, or an OpenF1 session key."""
    path = Path(str(source))
    if path.is_dir():
        return archive(path)
    if path.is_file():
        return recording(path)
    if str(source).isdigit():
        return openf1(int(source), cache or Path.home() / ".cache" / "livetiming")
    raise SystemExit(f"unknown race: {source}")


def recording(path):
    out = []
    for line in read_text(path).splitlines():
        try:
            t, topic, data, *_ = json.loads(line)
        except ValueError:  # the last line can be cut if the server was killed while writing
            continue
        out.append((t, topic, data))
    return out


def archive(folder):
    files = {p.name.split(".jsonStream")[0]: p for p in Path(folder).glob("*.jsonStream*")}
    out = []
    for topic, path in files.items():
        if topic.endswith(".z"):
            continue
        for line in read_text(path).splitlines():
            if len(line) > 12 and line[2] == ":":
                h, m, s = line[:12].split(":")
                out.append((int(h) * 3600 + int(m) * 60 + float(s), topic, json.loads(line[12:])))
    # The files count from the start of the recording. Race control messages also carry the date.
    shift = [when(m["Utc"]) - t for t, topic, d in out if topic == "RaceControlMessages"
             for m in (d["Messages"] if isinstance(d["Messages"], list) else d["Messages"].values()) if "Utc" in m]
    base = statistics.median(shift)
    out = sorted(((base + t, topic, d) for t, topic, d in out), key=lambda x: x[0])
    if "SessionInfo" not in files:
        manifest = json.loads((Path(folder) / "manifest.json").read_text())
        name = next(iter(manifest["files"].values()))["url"].split("/")[-3]
        out.insert(0, (out[0][0], "SessionInfo", dict(
            Meeting=dict(Name=name.split("_", 1)[1].replace("_", " "), Number=manifest["round"]), Type="Race", Name="Race",
            Key=int(manifest["date"].replace("-", "")), StartDate=manifest["date"] + "T00:00:00")))
    if "SessionData" not in files:
        out = with_session_data(out)
    return out


def with_session_data(events):
    """Add the topic that keeps the leader's laps and the start time. The feed sends it, some archives lack it."""
    out, i, j = [], 0, 0
    for t, topic, d in events:
        out.append((t, topic, d))
        if topic == "LapCount" and d.get("CurrentLap"):
            out.append((t, "SessionData", dict(Series={str(i): dict(Utc=feed_date(t), Lap=d["CurrentLap"])}))); i += 1
        if topic == "SessionStatus" and d.get("Status"):
            out.append((t, "SessionData", dict(StatusSeries={str(j): dict(Utc=feed_date(t), SessionStatus=d["Status"])}))); j += 1
    return out


def fetch(endpoint, **params):
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                time.sleep(2.1)  # the free tier allows 30 requests a minute
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            time.sleep(5 * 2 ** attempt)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"giving up on {url}")


def download(key, cache):
    path = Path(cache) / f"openf1-{key}.json.gz"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        session = fetch("sessions", session_key=key)
        if not session:
            raise SystemExit(f"OpenF1 has no session {key}")
        d = dict(session=session[0], meeting=(fetch("meetings", meeting_key=session[0]["meeting_key"]) or [{}])[0],
                 **{n: fetch(n, session_key=key) for n in TABLES})
        path.write_bytes(gzip.compress(json.dumps(d).encode()))
    return json.loads(gzip.decompress(path.read_bytes()))


def passes(lap, t0, t1, circuit):
    """(time, sector, place, colour) for each timing point of a lap. Without sector times, the usual shares of the lap are used."""
    colours = [lap.get(f"segments_sector_{i}") or [] for i in (1, 2, 3)]
    times, edges = [lap.get(f"duration_sector_{i}") for i in (1, 2, 3)], [0., *(tracks.track(circuit) or tracks.NEUTRAL)["sectors"], 1.]
    marks = [t0 + e * (t1 - t0) for e in edges]
    if times[2] and t1 - times[2] > t0:
        marks[2] = t1 - times[2]
        marks[1] = marks[2] - times[1] if times[1] and marks[2] - times[1] > t0 else t0 + (marks[2] - t0) * edges[1] / edges[2]
    return [(a + (b - a) * (j + 1) / len(c), i, j, s) for i, (a, b, c) in enumerate(zip(marks, marks[1:], colours)) for j, s in enumerate(c) if s]


def clock(x):
    return f"{int(x // 60)}:{x % 60:06.3f}"


def openf1(key, cache):
    """Rebuild the messages of a race from OpenF1.

    What is real: the time each lap ended, gaps, positions, race control, weather, pit exits.
    What is assumed: new tyres are announced 3.3 s after the pit exit, the usual delay in the
    official recordings. Tyre changes that OpenF1 dates one or two laps off are moved to the pit visit.
    Cars pass the timing points at their real sector times, and evenly in between.
    Not reproduced: missing or late messages, and mistakes the feed corrected before OpenF1 published.
    """
    d, ts = download(key, cache), lambda s: datetime.fromisoformat(s).timestamp()
    ses, meet, out = d["session"], d["meeting"], []
    add = lambda t, topic, data: out.append((t, topic, data))
    line = lambda t, car, x: add(t, "TimingData", dict(Lines={str(car): x}))
    begin = min(ts(x["date"]) for x in d["position"] + d["race_control"])
    add(begin, "SessionInfo", dict(Meeting=dict(Key=ses["meeting_key"], Name=meet.get("meeting_name") or ses["location"], Location=ses["location"],
        Circuit=dict(Key=ses["circuit_key"], ShortName=ses["circuit_short_name"])), Key=key, Type=ses["session_type"], Name=ses["session_name"],
        StartDate=ses["date_start"][:19], GmtOffset=ses["gmt_offset"]))
    add(begin, "DriverList", {str(x["driver_number"]): dict(RacingNumber=str(x["driver_number"]), Tla=x["name_acronym"], FullName=x["full_name"],
        BroadcastName=x["broadcast_name"], TeamName=x["team_name"], TeamColour=x["team_colour"]) for x in d["drivers"]})
    add(begin, "SessionStatus", dict(Status="Inactive"))

    laps = {}
    for x in d["laps"]:
        laps.setdefault(x["driver_number"], {})[x["lap_number"]] = x
    first = [ts(v[1]["date_start"]) for v in laps.values() if 1 in v and v[1]["date_start"]]
    second = [ts(v[2]["date_start"]) for v in laps.values() if 2 in v and v[2]["date_start"]]
    green = [ts(m["date"]) for m in d["race_control"] if m["message"].upper() == "GREEN LIGHT - PIT EXIT OPEN" and ts(m["date"]) < min(second)]
    start = statistics.median(first) if first else max(green)
    total = max(max(v) for v in laps.values())
    add(begin, "LapCount", dict(CurrentLap=1, TotalLaps=total))
    add(start, "SessionStatus", dict(Status="Started"))

    circuit = tracks.circuit(dict(Meeting=dict(Name=meet.get("meeting_name"), Circuit=dict(Key=ses["circuit_key"]))))
    ends, leader = {}, {}
    for car, v in laps.items():
        t = start
        for n in sorted(v):
            x, nxt = v[n], v.get(n + 1)
            t0 = ts(x["date_start"]) if x["date_start"] and n > 1 else t
            t1 = ts(nxt["date_start"]) if nxt and nxt["date_start"] else t0 + x["lap_duration"] if x["lap_duration"] else None
            if t1 is None:  # no end time: the car stopped on track, or the row is empty
                if not nxt:
                    break
                t1 = t0 + 90.
            ends[car, n] = t = t1
            line(t1, car, dict(NumberOfLaps=n) | (dict(LastLapTime=dict(Value=clock(x["lap_duration"]))) if x["lap_duration"] and n > 1 else {}))
            leader[n] = min(leader.get(n, math.inf), t1)
            for at, i, j, colour in passes(x, t0, t1, circuit):
                line(at, car, dict(Sectors={str(i): dict(Segments={str(j): dict(Status=colour)})}))
    for n, t in leader.items():
        if n < total:
            add(t, "LapCount", dict(CurrentLap=n + 1))

    visits = {}
    for x in d["pit"]:
        # OpenF1 dates a visit by its exit. The lap that ends in the pits starts it.
        out_t, stay = ts(x["date"]), x.get("lane_duration") or x.get("pit_duration") or 25.
        if out_t > start:
            in_t = out_t - stay
            visits.setdefault(x["driver_number"], []).append((x["lap_number"], in_t, out_t))
    # Some visits are missing from that table, but the next lap is marked as a pit exit.
    for car, v in laps.items():
        for n in v:
            if v[n]["is_pit_out_lap"] and n > 1 and (car, n - 1) in ends and all(abs(n - 1 - w[0]) > 1 for w in visits.get(car, [])):
                visits.setdefault(car, []).append((n - 1, ends[car, n - 1] - 2., ends[car, n - 1] + 20.))
    for car, v in visits.items():
        for i, (_, in_t, out_t) in enumerate(sorted(v, key=lambda w: w[1])):
            line(in_t, car, dict(InPit=True, PitOut=False, NumberOfPitStops=i + 1))
            line(out_t, car, dict(InPit=False, PitOut=True))
    sets = {}
    for x in sorted(d["stints"], key=lambda x: x["stint_number"]):
        if x["lap_end"] is None or x["lap_start"] is None or x["lap_end"] >= x["lap_start"]:
            sets.setdefault(x["driver_number"], []).append(x)
    for car, rows in sets.items():
        tyre = lambda i, x: dict(Lines={str(car): dict(Stints={str(i): x})})
        fresh = lambda x: dict(Compound=x["compound"] or "UNKNOWN", New=str(x["tyre_age_at_start"] == 0).lower(), TyresNotChanged="0",
                               StartLaps=x["tyre_age_at_start"] or 0, TotalLaps=x["tyre_age_at_start"] or 0)
        add(start - 300, "TimingAppData", tyre(0, fresh(rows[0])))
        free, changes = list(visits.get(car, [])), [(start, 0)]
        for i, x in enumerate(rows[1:], 1):
            near = min(free, key=lambda v: abs(v[0] + 1 - x["lap_start"]), default=None)
            if near and abs(near[0] + 1 - x["lap_start"]) <= 2:
                free.remove(near); t = near[2] + 3.3
            elif (car, x["lap_start"] - 1) in ends:
                t = ends[car, x["lap_start"] - 1] + 25.
            else:
                continue
            add(t, "TimingAppData", tyre(i, fresh(x))); changes.append((t, i))
        for n in laps.get(car, {}):
            if (car, n) in ends:
                i = max(c for c in changes if c[0] <= ends[car, n])[1]
                since = max(c[0] for c in changes if c[0] <= ends[car, n])
                done = sum(1 for m in laps[car] if (car, m) in ends and since < ends[car, m] <= ends[car, n])
                add(ends[car, n] + .3, "TimingAppData", tyre(i, dict(TotalLaps=(rows[i]["tyre_age_at_start"] or 0) + done)))

    for x in d["position"]:
        line(ts(x["date"]), x["driver_number"], dict(Position=str(x["position"]), Line=x["position"]))
    text = lambda v: "" if v is None else v if isinstance(v, str) else f"+{v:.3f}"
    for x in d["intervals"]:
        gap = "LAP" if x["gap_to_leader"] == 0 else text(x["gap_to_leader"])
        line(ts(x["date"]), x["driver_number"], dict(GapToLeader=gap, IntervalToPositionAhead=dict(Value=gap if gap == "LAP" else text(x["interval"]))))
    for i, x in enumerate(sorted(d["race_control"], key=lambda x: x["date"])):
        m = dict(Utc=x["date"][:19], Lap=x["lap_number"], Category=x["category"], Message=x["message"])
        m |= {k: v for k, v in dict(Flag=x["flag"], Scope=x["scope"], Sector=x["sector"], RacingNumber=x["driver_number"] and str(x["driver_number"])).items() if v}
        add(ts(x["date"]), "RaceControlMessages", dict(Messages={str(i): m}))
    for x in d["weather"]:
        add(ts(x["date"]), "WeatherData", {k: str(v) for k, v in dict(AirTemp=x["air_temperature"], Humidity=x["humidity"], Pressure=x["pressure"],
            Rainfall=x["rainfall"], TrackTemp=x["track_temperature"], WindDirection=x["wind_direction"], WindSpeed=x["wind_speed"]).items()})
    add(max(ends.values()) + 5, "SessionStatus", dict(Status="Finished"))
    # A car that does no more laps is out. The feed says so about a minute after it stops.
    last = {car: max((n for c, n in ends if c == car), default=0) for car in laps}
    for car, n in last.items():
        if ends.get((car, n), start) < max(ends.values()) - 300:
            line(ends.get((car, n), start) + 150, car, dict(Retired=True))
    return with_session_data(sorted(out, key=lambda x: x[0]))
