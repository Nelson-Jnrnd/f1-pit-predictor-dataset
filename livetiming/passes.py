"""Where the cars are on the circuit, without GPS: the feed says when each car passes each timing point of the lap.

A point is known by its sector and its place in that sector. Its share of the lap time is learned from clean laps
of the session itself, so it stays right when the timing points move from one year to the next.
"""
import statistics
from collections import defaultdict

ENOUGH, FEW = 60, 3  # samples per point: to stop learning, to start using them
CLEAN = 1.07         # a lap slower than this times the best one says nothing about the usual pace


class Passes:
    def __init__(self):
        self.size = [0, 0, 0]            # timing points seen in each sector
        self.last, self.run = {}, defaultdict(list)  # car -> latest (time, sector, place), and those of the lap being run
        self.best, self.samples, self.learned, self.full = None, defaultdict(list), None, False

    def start(self):
        """The formation lap is over: cars stand on the grid."""
        self.last, self.run = {}, defaultdict(list)

    def index(self, i, j, size=None):
        return sum((size or self.size)[:i]) + j

    def take(self, num, sectors, t, snapshot):
        for i, sector in pairs(sectors):
            for j, x in pairs(sector.get("Segments") if isinstance(sector, dict) else None):
                if i > 2:
                    continue
                if j >= self.size[i]:
                    self.size[i], self.learned, self.full = j + 1, None, False
                # A snapshot says which points were passed, not when.
                if not snapshot and isinstance(x, dict) and x.get("Status"):
                    self.passed(num, i, j, t)

    def passed(self, num, i, j, t):
        was, n = self.last.get(num), sum(self.size)
        if was and t - was[0] < 30:
            step = (self.index(i, j) - self.index(*was[1:])) % n
            if not 0 < step <= n / 2:
                return  # the colour of an earlier point has changed
        self.last[num] = t, i, j
        self.run[num].append((t, i, j))

    def lap(self, num, t0, t1, clean):
        """A lap has ended: when it was a normal one, it tells where the points are."""
        run, self.run[num] = self.run[num], []
        if self.full or not clean or t1 <= t0:
            return
        self.best = min(self.best or t1 - t0, t1 - t0)
        if t1 - t0 > self.best * CLEAN:
            return
        for t, i, j in run:
            share = (t - t0) / (t1 - t0)
            if .004 < share < .999:
                self.samples[i, j].append(share)
        self.learn()

    def learn(self):
        keys = [(i, j) for i in range(3) for j in range(self.size[i])][:-1]
        few = min((len(self.samples[k]) for k in keys), default=0)
        if few < FEW:
            return
        points = [round(statistics.median(self.samples[k]), 4) for k in keys] + [1.]
        if all(a < b for a, b in zip(points, points[1:])):
            self.learned, self.full = points, few >= ENOUGH


def pairs(x):
    """A list, or an object keyed by position."""
    if isinstance(x, list):
        return enumerate(x)
    return ((int(k), v) for k, v in (x or {}).items() if k.isdigit())
