"""What we know of each circuit before the race: its outline, its timing points, and what a stop costs there.

The feed gives no GPS without a paid account. It does say when each car passes the 20 to 30 timing points of the lap,
and that is enough to place the cars on an outline drawn once from the GPS of an earlier race (OpenF1).

Usage: python -m livetiming.tracks SESSION_KEY[+KEY+KEY] [...]   draws the circuits of these sessions (needs numpy)
The keys after a + are earlier sessions on the same circuit. The clock of the GPS can be seconds off the clock of the laps
(2.3 s in Austria 2026), which moves the start line: the place where most sessions agree is kept.
A practice session is enough, so a new circuit can be drawn after its first day of use.
"""
import functools, json, math, statistics, sys
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
CIRCUITS = json.loads((HERE / "circuits.json").read_text())
FOLDER, POINTS = HERE / "web" / "circuits", 360
NEUTRAL = dict(pace=90., sectors=[.3, .67])  # a circuit never seen


def circuit(info):
    meeting = info.get("Meeting") or {}
    key = str((meeting.get("Circuit") or {}).get("Key"))
    return CIRCUITS["keys"].get(key) or CIRCUITS["names"].get(meeting.get("Name"), "unknown")


@functools.cache
def track(name):
    """The circuit's file, or None: the phone then draws a plain ring."""
    path = FOLDER / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


@functools.cache
def loss(name):
    """Seconds a stop costs: median of the earlier races on this circuit, or of all races when there is none."""
    rows = json.loads((HERE / "model" / "history.json").read_text())
    here = [r["pit_loss"] for r in rows if r["circuit"] == name and r["pit_loss"]]
    return round(statistics.median(here or [r["pit_loss"] for r in rows if r["pit_loss"]]), 1)


def points(name, counts):
    """Share of the lap time at each timing point, until the race has told better: evenly spread in each sector."""
    edges = [0., *(track(name) or NEUTRAL)["sectors"], 1.]
    return [round(a + (b - a) * (i + 1) / n, 4) for a, b, n in zip(edges, edges[1:], counts) for i in range(n)]


# ---- drawing a circuit

def draw(key, want=8):
    import numpy as np
    from .sources import fetch
    session = fetch("sessions", session_key=key)[0]
    name = circuit(dict(Meeting=dict(Circuit=dict(Key=session["circuit_key"]), Name=None)))
    laps = [x for x in fetch("laps", session_key=key) if x["date_start"] and x["lap_duration"] and not x["is_pit_out_lap"]
            and all(x[f"duration_sector_{i}"] for i in (1, 2, 3))]
    best = min(x["lap_duration"] for x in laps)
    pace = statistics.median(x["lap_duration"] for x in laps if x["lap_duration"] < best * 1.07)
    clean = sorted((x for x in laps if x["lap_number"] > 1), key=lambda x: abs(x["lap_duration"] - pace))
    shapes, used = [], set()
    for x in clean:
        if x["driver_number"] in used:
            continue
        used.add(x["driver_number"])
        begin = datetime.fromisoformat(x["date_start"])
        day = lambda s: (begin + timedelta(seconds=s)).isoformat()
        query = {"session_key": key, "driver_number": x["driver_number"], "date>": day(-2), "date<": day(x["lap_duration"] + 2)}
        gps = [(datetime.fromisoformat(p["date"]).timestamp(), p["x"] / 10, p["y"] / 10) for p in fetch("location", **query) if p["x"] or p["y"]]
        t, px, py = np.array(sorted(gps) or [(0., 0., 0.)]).T
        if len(t) < 50 or t[0] > begin.timestamp() or t[-1] < begin.timestamp() + x["lap_duration"] - .5 or np.diff(t).max() > 1.5:
            continue  # the GPS was cut during this lap
        at = begin.timestamp() + np.arange(POINTS) / POINTS * x["lap_duration"]
        shapes.append(np.c_[np.interp(at, t, px), np.interp(at, t, py)])
        if len(shapes) == want:
            break
    if len(shapes) < 4:
        raise ValueError(f"only {len(shapes)} laps with a full GPS, try another session")
    line = np.median(shapes, 0)
    spread = float(np.percentile([np.hypot(*(s - line).T) for s in shapes], 90))
    if spread > 40:
        raise ValueError(f"the laps do not agree, {spread:.0f} m apart: try another session")
    length = float(np.hypot(*(np.roll(line, -1, 0) - line).T).sum())
    share = lambda f: round(statistics.median(f(x) / x["lap_duration"] for x in clean), 4)
    counts = [statistics.mode(len(x[f"segments_sector_{i}"]) for x in clean) for i in (1, 2, 3)]
    out = dict(from_session=key, length=round(length), pace=round(pace, 1), counts=counts,
               sectors=[share(lambda x: x["duration_sector_1"]), share(lambda x: x["duration_sector_1"] + x["duration_sector_2"])],
               line=[[round(float(a), 1), round(float(b), 1)] for a, b in line])
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / f"{name}.json").write_text(json.dumps(out, separators=(",", ":")))
    print(f"{name}: {length:.0f} m, {len(shapes)} laps, 90% within {spread:.0f} m of the line, points {counts}", flush=True)
    return name


def start(key):
    """Where the cars are, by the GPS, when their laps begin: median of three cars."""
    from .sources import fetch
    spots, used = [], set()
    for x in sorted(fetch("laps", session_key=key), key=lambda x: x["lap_number"]):
        if x["lap_number"] < 6 or not x["lap_duration"] or x["is_pit_out_lap"] or x["driver_number"] in used:
            continue
        used.add(x["driver_number"])
        begin = datetime.fromisoformat(x["date_start"])
        query = {"session_key": key, "driver_number": x["driver_number"], "date>": (begin - timedelta(seconds=1)).isoformat(), "date<": (begin + timedelta(seconds=1)).isoformat()}
        gps = sorted(((datetime.fromisoformat(p["date"]) - begin).total_seconds(), p["x"] / 10, p["y"] / 10) for p in fetch("location", **query) if p["x"] or p["y"])
        a, b = next(((a, b) for a, b in zip(gps, gps[1:]) if a[0] <= 0 < b[0]), (None, None))
        if a:
            f = -a[0] / (b[0] - a[0])
            spots.append([a[i] + f * (b[i] - a[i]) for i in (1, 2)])
        if len(spots) == 3 or len(used) == 8:
            break
    return [statistics.median(x) for x in zip(*spots)] if spots else None


def align(name, keys):
    """Turn the outline so that it begins where most sessions see the line."""
    path = FOLDER / f"{name}.json"
    x = json.loads(path.read_text())
    places = [x["line"][0]] + [p for p in map(start, keys) if p]
    best = min(places, key=lambda p: statistics.median(math.dist(p, q) for q in places))
    k = min(range(POINTS), key=lambda i: math.dist(x["line"][i], best))
    x["line"] = x["line"][k:] + x["line"][:k]
    path.write_text(json.dumps(x, separators=(",", ":")))
    print(f"{name}: start moved by {k if k < POINTS / 2 else k - POINTS} points, sessions at {[round(math.dist(p, best)) for p in places]} m", flush=True)


if __name__ == "__main__":
    for k in sys.argv[1:]:
        try:
            first, *others = map(int, k.split("+"))
            name = draw(first)
            if others:
                align(name, others)
        except Exception as e:
            print(f"{k}: {type(e).__name__} {e}", flush=True)
