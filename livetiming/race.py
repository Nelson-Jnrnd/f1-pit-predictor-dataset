"""The state of one session, built message by message from the F1 feed.

`Race.apply(topic, data, t)` takes one message and the time it was sent. Nothing here looks ahead:
whatever the object says at time t comes from messages sent at t or before.
"""
import re
from datetime import datetime, timezone
from .passes import Passes

DRY, WET = ("SOFT", "MEDIUM", "HARD"), ("INTERMEDIATE", "WET")
SAME_TYRE_WAIT = 60.  # seconds after the pit exit without new tyres before a visit stops counting as a stop
OPEN = float("inf")


def when(text):
    """UTC timestamp from the feed's date text. It has no time zone, and up to seven decimals."""
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?", str(text or ""))
    if not m:
        return None
    return datetime.fromisoformat(m[1]).replace(tzinfo=timezone.utc).timestamp() + float(m[2] or 0)


def iso(t):
    return None if t is None else datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds")


def seconds(text):
    """'1:21.383' or '21.383' in seconds. None when there is no time."""
    try:
        total = 0.
        for part in str(text).split(":"):
            total = total * 60 + float(part)
        return total
    except ValueError:
        return None


def merge(old, new):
    """Apply a partial update. Lists are updated by an object whose keys are positions."""
    if isinstance(new, dict) and isinstance(old, dict):
        for k, v in new.items():
            if k == "_deleted":
                for gone in v:
                    old.pop(gone, None)
            else:
                old[k] = merge(old.get(k), v)
        return old
    if isinstance(new, dict) and isinstance(old, list):
        for k, v in new.items():
            if k == "_deleted":
                for i in sorted(map(int, v), reverse=True):
                    if i < len(old):
                        del old[i]
                continue
            if not k.isdigit():
                continue
            i = int(k)
            old.extend([None] * (i + 1 - len(old)))
            old[i] = merge(old[i], v)
        return old
    if isinstance(new, dict):
        return merge({}, new)
    return list(new) if isinstance(new, list) else new


def items(x):
    """The feed sends a list first, then objects keyed by position."""
    if isinstance(x, list):
        return [(i, v) for i, v in enumerate(x) if v is not None]
    return sorted((int(k), v) for k, v in (x or {}).items() if k.isdigit())


def number(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


class Car:
    def __init__(self, num):
        self.num = num
        self.laps = {}     # lap -> dict(t0, t1, lap_time, estimated)
        self.visits = []   # pit visits after the start: dict(lap, t_in, t_out, stint)
        self.in_pit = False
        self.first_stint = 0

    @property
    def done(self):
        return max(self.laps, default=0)


class Race:
    def __init__(self):
        self.raw = {}
        self.cars = {}
        self.now = None
        self.started = None
        self.finished = False    # the winner has crossed the line
        self.closed = False      # so has everyone else
        self.rc = {}         # race control messages by position
        self.weather = []    # (t, rain, track_temp, raw)
        self.positions, self.intervals = [], []
        self._last = {}
        self.passes = Passes()

    # ---- input

    def apply(self, topic, data, t, snapshot=False):
        self.now = max(self.now or t, t)
        if snapshot or not isinstance(data, dict):
            self.raw.pop(topic, None)
        self.raw[topic] = merge(self.raw.get(topic), data)
        handler = getattr(self, "_on_" + topic.replace(".", "_"), None)
        if handler and isinstance(data, dict):
            handler(data, t, snapshot)

    def car(self, num):
        return self.cars.setdefault(num, Car(num))

    def _on_SessionStatus(self, d, t, snapshot):
        status = d.get("Status")
        if status == "Started" and self.started is None and not snapshot:
            self._start(t)
        # Qualifying says "Finished" after each part, then starts again.
        over = status in ("Finalised", "Ends")
        if status == "Started":
            self.finished = self.closed = False
        elif over or status == "Finished" and self.info.get("Name") in (None, "Race", "Sprint"):
            self.finished, self.closed = True, over

    def _on_SessionData(self, d, t, snapshot):
        # After a late connection this is where the start time is found.
        if self.started is None:
            for _, x in items(self.raw["SessionData"].get("StatusSeries")):
                if x.get("SessionStatus") == "Started" and when(x.get("Utc")):
                    self._start(when(x["Utc"]), late=snapshot)
                    break

    def _start(self, t, late=False):
        self.started = t
        self.passes.start()
        for c in self.cars.values():
            c.visits = []
            # Tyres can be swapped on the grid: the race starts on the last set announced. A set
            # announced before a late connection cannot be told apart from a stop, so keep them all.
            c.first_stint = 0 if late else max(len(self.stints(c.num)) - 1, 0)

    def _on_TimingData(self, d, t, snapshot):
        for key, x in (d.get("Lines") or {}).items():
            num = number(key)
            if num is None or not isinstance(x, dict):
                continue
            c, n = self.car(num), number(x.get("NumberOfLaps"))
            if "InPit" in x and not snapshot:
                self._pit(c, bool(x["InPit"]), t)
            if n is not None and self.started is not None:
                self._laps(c, n, t, snapshot)
            value = (x.get("LastLapTime") or {}).get("Value")
            # Lap 1 has no official time: ours, measured from the start, stays.
            if value and c.done > 1 and seconds(value) and (n is not None or c.laps[c.done]["lap_time"] is None):
                c.laps[c.done]["lap_time"] = seconds(value)
            if "InPit" in x and snapshot:  # the laps come first here: they say on which lap the car is
                self._pit(c, bool(x["InPit"]), t)
            if "Sectors" in x:
                self.passes.take(num, x["Sectors"], t, snapshot)
            self._history(num, x, t)

    def _pit(self, c, inside, t):
        if inside == c.in_pit:
            return
        c.in_pit = inside
        if self.started is None:
            return
        if inside:
            c.visits.append(dict(lap=c.done + 1, t_in=t, t_out=None, stint=None))
        elif c.visits and c.visits[-1]["t_out"] is None:
            c.visits[-1]["t_out"] = t

    def _laps(self, c, n, t, snapshot):
        have = c.done
        if n < have:  # the feed corrected a lap count
            for lap in [k for k in c.laps if k > n]:
                del c.laps[lap]
            return
        if n == have:
            return
        t0 = c.laps[have]["t1"] if have else self.started
        # A lap seen as it ends is dated by its message. Laps missed while disconnected are estimated.
        missed = list(range(have + 1, n + 1 if snapshot else n))
        if missed:
            self._estimate(c, missed, t0, t)
        if not snapshot:
            t0 = c.laps[n - 1]["t1"] if n - 1 in c.laps else self.started
            known = n - 1 == 0 or not c.laps[n - 1]["estimated"]
            c.laps[n] = dict(t0=t0, t1=t, lap_time=t - self.started if n == 1 and known else None, estimated=False)
            # The first lap starts from the grid, and a stop changes the lap before it and the lap after.
            stopped = c.in_pit or any(v["lap"] in (n, n - 1) for v in c.visits)
            self.passes.lap(c.num, t0, t, n > 1 and known and not stopped)

    def _estimate(self, c, missed, t0, t):
        """Date missed laps with the leader's lap times, which the feed keeps, plus this car's gap."""
        lead = {}
        for _, x in items((self.raw.get("SessionData") or {}).get("Series")):
            if number(x.get("Lap")) and when(x.get("Utc")):
                lead[number(x["Lap"]) - 1] = when(x["Utc"])  # the start of lap 8 is the end of lap 7
        line = ((self.raw.get("TimingData") or {}).get("Lines") or {}).get(str(c.num)) or {}
        gap = seconds(str(line.get("GapToLeader") or "").lstrip("+")) or 0.
        for i, lap in enumerate(missed):
            guess = lead[lap] + gap * lap / missed[-1] if lap in lead else t0 + (t - t0) / (len(missed) - i + 1)
            t1 = min(max(guess, t0 + 1e-3), t)
            c.laps[lap] = dict(t0=t0, t1=t1, lap_time=None, estimated=True)
            t0 = t1

    def _history(self, num, x, t):
        gap, ahead = x.get("GapToLeader"), (x.get("IntervalToPositionAhead") or {}).get("Value")
        if gap is not None or ahead is not None:
            line = self.raw["TimingData"]["Lines"][str(num)]
            self.intervals.append(dict(date=iso(t), driver_number=num, gap_to_leader=gap_value(line.get("GapToLeader")),
                                       interval=gap_value((line.get("IntervalToPositionAhead") or {}).get("Value"))))
        pos = number(x.get("Position"))
        if pos and self._last.get(num) != pos:
            self._last[num] = pos
            self.positions.append(dict(date=iso(t), driver_number=num, position=pos))

    def _on_TimingAppData(self, d, t, snapshot):
        for key, x in (d.get("Lines") or {}).items():
            num = number(key)
            if num is None or not isinstance(x, dict) or "Stints" not in x or self.started is None:
                continue
            c = self.car(num)
            for i, _ in items(x["Stints"]):
                if i <= c.first_stint or i in [v["stint"] for v in c.visits]:
                    continue
                # New tyres belong to the pit visit that just ended, or is under way.
                last = c.visits[-1] if c.visits else None
                if snapshot or (number(self.line(num).get("NumberOfPitStops")) or 0) > len(c.visits):
                    self._missed_stop(c, i, snapshot)
                elif last and last["stint"] is None and (last["t_out"] is None or t - last["t_out"] < SAME_TYRE_WAIT):
                    last["stint"] = i
                # No visit: the feed corrects the set the car already has.
                elif last and any(v["stint"] is not None for v in c.visits):
                    next(v for v in reversed(c.visits) if v["stint"] is not None)["stint"] = i
                else:
                    c.first_stint = i

    def _missed_stop(self, c, i, snapshot):
        """A stop whose pit entry we did not see. The laps done on each earlier set give its lap."""
        lap = 0
        for k, s in enumerate(self.stints(c.num)[:i]):
            if k >= c.first_stint:
                lap += max((number(s.get("TotalLaps")) or 0) - (number(s.get("StartLaps")) or 0), 0)
        if not snapshot:
            lap = c.done
        near = next((v for v in c.visits if v["stint"] is None and abs(v["lap"] - lap) <= 1), None)
        if near:
            near["stint"] = i
        elif lap >= 1:
            c.visits.append(dict(lap=lap, t_in=None, t_out=None, stint=i))
            c.visits.sort(key=lambda v: v["lap"])

    def _on_RaceControlMessages(self, d, t, snapshot):
        for i, m in items(d.get("Messages")):
            if isinstance(m, dict):
                self.rc.setdefault(i, dict(t=when(m.get("Utc")) or t)).update(m)

    def _on_WeatherData(self, d, t, snapshot):
        w = self.raw["WeatherData"]
        try:
            self.weather.append((t, float(float(w["Rainfall"]) > 0), float(w["TrackTemp"]), dict(w)))
        except (KeyError, ValueError):
            pass

    # ---- what is known now

    @property
    def info(self):
        return self.raw.get("SessionInfo") or {}

    @property
    def total_laps(self):
        return number((self.raw.get("LapCount") or {}).get("TotalLaps"))

    @property
    def lap(self):
        """The lap the leader is running."""
        done = max((c.done for c in self.cars.values()), default=0)
        return min(done + 1, self.total_laps or done + 1) if self.started else 0

    def lap_start(self, back=0):
        """When the leader began the lap it is running, or one `back` laps earlier. None if there is no such lap."""
        lap = self.lap - back
        ends = [c.laps[lap - 1]["t1"] for c in self.cars.values() if lap - 1 in c.laps]
        return min(ends, default=self.started if lap == 1 else None)

    def line(self, num):
        return ((self.raw.get("TimingData") or {}).get("Lines") or {}).get(str(num)) or {}

    def stints(self, num):
        x = ((self.raw.get("TimingAppData") or {}).get("Lines") or {}).get(str(num)) or {}
        return [v for _, v in items(x.get("Stints"))]

    def stops(self, c):
        """Pit visits that count as tyre stops now, in lap order.

        A car in the pits is assumed to change tyres. The visit is dropped if it kept them.
        """
        stints, out = self.stints(c.num), []
        previous = stints[c.first_stint] if c.first_stint < len(stints) else {}
        for v in c.visits:
            if v["stint"] is None:
                if v["t_out"] is None or self.now - v["t_out"] < SAME_TYRE_WAIT:
                    out.append(v)
                continue
            new = stints[v["stint"]] if v["stint"] < len(stints) else {}
            start = number(new.get("StartLaps")) or 0
            # The feed often opens a new set as "UNKNOWN, tyres not changed" and corrects it laps later.
            # Only a set with the same known compound can be the old one.
            same = new.get("Compound") in DRY + WET and new.get("Compound") == previous.get("Compound") and (
                str(new.get("TyresNotChanged")) == "1" or 0 < start == number(previous.get("TotalLaps")))
            if not same:
                out.append(v)
                previous = new
        return out

    def tyres(self, c, lap):
        """Compound and age of the tyres used on a lap. Unknown until the feed announces the new set."""
        stints = self.stints(c.num)
        first, i = 1, c.first_stint
        for v in self.stops(c):
            if v["lap"] >= lap:
                break
            first, i = v["lap"] + 1, v["stint"]
        if i is None or i >= len(stints):
            return None, None
        compound = stints[i].get("Compound")
        return compound if compound in DRY + WET else None, (number(stints[i].get("StartLaps")) or 0) + lap - first + 1

    def periods(self):
        """Safety-car, virtual safety-car, red-flag and yellow periods. A period still open ends at infinity.

        Same rules as research/beat-baseline/build.py, so the forecasts get the inputs they learned from.
        Two differences. Race control changed its words in 2026 ("VSC DEPLOYED", and "RED FLAG" without the
        flag field), which that file does not know. And the track status of SessionData, which uses fixed
        codes, is read as well, in case they change again.
        """
        out, start = {k: [] for k in ("sc", "vsc", "red", "yellow")}, {}
        marks = []  # (time, what begins, what ends)
        for r in self.rc.values():
            m, flag = str(r.get("Message")).upper(), r.get("Flag")
            begin = ("vsc" if m.startswith(("VIRTUAL SAFETY CAR DEPLOYED", "VSC DEPLOYED")) else "sc" if m.startswith("SAFETY CAR DEPLOYED")
                     else "red" if flag == "RED" or m.startswith("RED FLAG") else "yellow" if flag in ("YELLOW", "DOUBLE YELLOW") else None)
            clear = r.get("Scope") == "Track" and flag in ("CLEAR", "GREEN")
            marks.append((r["t"], begin, tuple(out) if clear or begin == "red" else ("yellow",) if flag == "CLEAR" else ()))
        for _, x in items((self.raw.get("SessionData") or {}).get("StatusSeries")):
            word, t = str(x.get("TrackStatus") or ""), when(x.get("Utc"))
            begin = "vsc" if word == "VSCDeployed" else "sc" if word.startswith("SC") else "red" if word.startswith("Red") else None
            if t and (begin or word == "AllClear"):
                marks.append((t, begin, ("sc", "vsc", "red") if begin in (None, "red") else ()))
        for t, begin, ends in sorted(marks, key=lambda x: x[0]):
            for k in ends:
                if k != begin and k in start:
                    out[k].append((start.pop(k), t))
            if begin:
                start.setdefault(begin, t)
        for k, t in start.items():
            out[k].append((t, OPEN))
        return out

    def track(self):
        """One word for the phone: green, yellow, sc, vsc or red."""
        p = self.periods()
        return next((k for k in ("red", "sc", "vsc", "yellow") if any(b == OPEN for _, b in p[k])), "green")


def gap_value(text):
    """OpenF1 gives gaps in seconds, and keeps text such as '+1 LAP'. The leader has 0."""
    if text is None or text == "":
        return None
    if str(text).upper().startswith("LAP"):
        return 0.
    value = seconds(str(text).lstrip("+"))
    return str(text) if value is None else value
