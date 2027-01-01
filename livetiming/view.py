"""What leaves the server: the picture for the phone, and tables with OpenF1's names."""
from . import tracks
from .race import OPEN, iso, number, seconds


def remember(past, chances):
    """Keep the 8-lap chance (in %) each car had after each lap, for the race map."""
    for num, p in chances.items():
        row = past.setdefault(num, [])
        row.extend([None] * (p["lap"] - len(row)))
        row[p["lap"] - 1] = round(p["p8"] * 100)


def leader_lap(race, t):
    """The lap the leader was running at that time."""
    lap = 1 + max((sum(x["t1"] <= t for x in c.laps.values()) for c in race.cars.values()), default=0)
    return min(lap, race.total_laps or lap)


def tyre_set(race, c, v):
    """[compound, first lap, lap of the leader at the stop, second of race]. A stop we did not see has its own lap, and no time."""
    lap = v["lap"] + 1
    return [race.tyres(c, lap)[0], lap] + ([leader_lap(race, v["t_in"]), round(v["t_in"] - race.started)] if v["t_in"] else [v["lap"], None])


def neutral(race):
    """Safety cars, virtual ones and red flags: [kind, first lap, last lap or None, start, end or None], start and end in seconds of race."""
    p = race.periods()
    return sorted(([k, leader_lap(race, a), None if b == OPEN else leader_lap(race, b), round(a - race.started), None if b == OPEN else round(b - race.started)]
                   for k in ("sc", "vsc", "red") for a, b in p[k] if race.started and b > race.started), key=lambda x: x[3])


def place(race):
    """What the phone needs to put the cars on the circuit."""
    name, passes = tracks.circuit(race.info), race.passes
    size = passes.size
    if not race.started or not all(size):  # the whole lap may not have been seen yet
        size = [max(a, b) for a, b in zip(size, (tracks.track(name) or {}).get("counts") or size)]
    points = (passes.learned or tracks.points(name, size)) if all(size) else []
    return dict(circuit=name if tracks.track(name) else None, points=points, loss=tracks.loss(name), start=iso(race.started)), size


def build(race, chances, forecast=True, past=None):
    """Everything the phone shows, in one object."""
    drivers, cars = race.raw.get("DriverList") or {}, []
    where, size = place(race)
    for num in {int(k) for k in drivers if k.isdigit()} | set(race.cars):
        d, c, line = drivers.get(str(num)) or {}, race.car(num), race.line(num)
        out = bool(line.get("Retired")) or bool(line.get("KnockedOut"))
        compound, age = race.tyres(c, c.done + 1)
        # The feed keeps "Stopped" for a car standing still on track.
        car = dict(num=num, code=d.get("Tla") or str(num), team=d.get("TeamName"), color=d.get("TeamColour"),
                   pos=number(line.get("Position")), gap=line.get("GapToLeader") or "",
                   ahead=(line.get("IntervalToPositionAhead") or {}).get("Value") or "", lap=c.done,
                   tyre=compound, age=max(age - 1, 0) if age else None, stops=len(race.stops(c)), pit=c.in_pit, out=out,
                   sets=[[race.tyres(c, 1)[0], 1]] + [tyre_set(race, c, v) for v in race.stops(c)])
        if past and num in past:
            car["past"] = past[num][:c.done]
        # The latest timing point passed: [second of race, place in `points`]. And the last lap, which gives the pace.
        at, last = race.passes.last.get(num), c.laps[c.done]["lap_time"] if c.laps else None
        if at and race.started and where["points"]:
            car["at"] = [round(at[0] - race.started, 1), race.passes.index(*at[1:], size)]
        if last:
            car["last"] = round(last, 3)
        best = seconds((line.get("BestLapTime") or {}).get("Value")) if race.info.get("Name") not in ("Race", "Sprint") else None
        if best:
            car["best"] = best
        p = chances.get(num)
        if p and not out and not race.finished and c.done - p["lap"] <= 1:
            car |= dict(p3=p["p3"], p8=p["p8"], none=p["none"])
        cars.append(car)
    cars.sort(key=lambda c: (c["out"], c["pos"] or 99))
    w = race.weather[-1] if race.weather else None
    # Blue flags and deleted lap times would push out the messages that matter.
    rc = [m for _, m in sorted(race.rc.items()) if m.get("Flag") != "BLUE" and " DELETED - " not in str(m.get("Message"))][-8:]
    return dict(key=race.info.get("Key"), name=(race.info.get("Meeting") or {}).get("Name"), session=race.info.get("Name"), date=(race.info.get("StartDate") or "")[:10],
                lap=race.lap, laps=race.total_laps, started=race.started is not None, finished=race.finished, track=race.track(), neutral=neutral(race), time=iso(race.now),
                forecast=forecast and race.info.get("Name") == "Race",
                rain=bool(w[1]) if w else None, track_temp=w[2] if w else None, cars=cars, **where,
                messages=[dict(t=iso(m["t"]), text=m.get("Message"), flag=m.get("Flag"), lap=m.get("Lap")) for m in reversed(rc)])


def changes(old, new):
    """What to send so that a page showing `old` shows `new`."""
    out = {k: v for k, v in new.items() if k != "cars" and old.get(k) != v}
    before = {c["num"]: c for c in old.get("cars", [])}
    cars = {}
    for c in new["cars"]:
        was = before.get(c["num"], {})
        diff = {k: v for k, v in c.items() if k not in was or was[k] != v} | {k: None for k in was if k not in c}
        if diff:
            cars[c["num"]] = diff
    return out | (dict(cars=cars) if cars else {})


def keys(race):
    return dict(session_key=race.info.get("Key"), meeting_key=(race.info.get("Meeting") or {}).get("Key"))


def sessions(race):
    i, m = race.info, race.info.get("Meeting") or {}
    return [keys(race) | dict(session_name=i.get("Name"), session_type=i.get("Type"), date_start=i.get("StartDate"), gmt_offset=i.get("GmtOffset"),
                              location=m.get("Location"), circuit_key=(m.get("Circuit") or {}).get("Key"),
                              circuit_short_name=(m.get("Circuit") or {}).get("ShortName"), year=number((i.get("StartDate") or "")[:4]))] if i else []


def drivers(race):
    return [keys(race) | dict(driver_number=int(k), name_acronym=d.get("Tla"), full_name=d.get("FullName"), broadcast_name=d.get("BroadcastName"),
                              team_name=d.get("TeamName"), team_colour=d.get("TeamColour")) for k, d in (race.raw.get("DriverList") or {}).items() if k.isdigit()]


def laps(race):
    """`estimated` is ours: the lap was missed while disconnected, and its date is a guess."""
    out = []
    for c in race.cars.values():
        after_stop = {v["lap"] + 1 for v in c.visits}
        out += [keys(race) | dict(driver_number=c.num, lap_number=n, date_start=iso(x["t0"]), lap_duration=x["lap_time"] and round(x["lap_time"], 3),
                                  is_pit_out_lap=n in after_stop, estimated=x["estimated"]) for n, x in sorted(c.laps.items())]
    return out


def stints(race):
    out = []
    for c in race.cars.values():
        starts = [1] + [v["lap"] + 1 for v in race.stops(c)]
        for i, first in enumerate(starts):
            compound, age = race.tyres(c, first)
            out.append(keys(race) | dict(driver_number=c.num, stint_number=i + 1, lap_start=first, compound=compound,
                                         lap_end=starts[i + 1] - 1 if i + 1 < len(starts) else max(c.done, first),
                                         tyre_age_at_start=None if age is None else age - 1))
    return out


def pit(race):
    """As in OpenF1, `date` is the pit exit, so a visit appears once the car has left."""
    return [keys(race) | dict(driver_number=c.num, lap_number=v["lap"], date=iso(v["t_out"]), lane_duration=round(v["t_out"] - v["t_in"], 3))
            for c in race.cars.values() for v in c.visits if v["t_in"] and v["t_out"]]


def race_control(race):
    return [keys(race) | dict(date=iso(m["t"]), lap_number=m.get("Lap"), category=m.get("Category"), flag=m.get("Flag"), scope=m.get("Scope"),
                              sector=m.get("Sector"), driver_number=number(m.get("RacingNumber")), message=m.get("Message")) for _, m in sorted(race.rc.items())]


def weather(race):
    names = dict(air_temperature="AirTemp", track_temperature="TrackTemp", humidity="Humidity", pressure="Pressure", rainfall="Rainfall",
                 wind_speed="WindSpeed", wind_direction="WindDirection")
    return [keys(race) | dict(date=iso(t)) | {k: float(raw[v]) for k, v in names.items() if raw.get(v)} for t, _, _, raw in race.weather]


TABLES = dict(sessions=sessions, drivers=drivers, laps=laps, stints=stints, pit=pit, race_control=race_control, weather=weather,
              position=lambda race: [keys(race) | x for x in race.positions], intervals=lambda race: [keys(race) | x for x in race.intervals])
