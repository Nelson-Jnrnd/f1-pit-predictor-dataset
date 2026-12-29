"""Chance of a tyre stop for every car, from what the live feed has said so far.

This is the only file that reaches outside `livetiming/`: it uses the inputs and models of
`research/beat-baseline`. Without a model folder the live timing works, and shows no chances.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd
from .race import OPEN

RESEARCH = Path(__file__).resolve().parents[1] / "research" / "beat-baseline"
sys.path.insert(0, str(RESEARCH))
import features as F, models as M  # noqa: E402

BLEND = ("H1", "logit", "forest", "boost", "boost_xt", "net")
STATUS = ("sc", "vsc", "red", "yellow")
FAR = 1e12  # an instant after the end of any race
CIRCUITS = json.loads((Path(__file__).parent / "circuits.json").read_text())


class PlainNet(M.Net):
    """The research neural network without PyTorch: same weights, same numbers, a much lighter server."""
    def __init__(self, net):
        self.__dict__.update({k: v for k, v in net.__dict__.items() if k != "nets"})
        self.layers = [[(p.weight.detach().numpy(), p.bias.detach().numpy()) for p in n if hasattr(p, "weight")] for n in net.nets]

    def hazard(self, f):
        idx, h, _ = M.expand(f, False)
        X, miss = self._x(f, idx, h)
        Z, out = self._scale(X, miss), []
        for layers in self.layers:
            z = Z
            for i, (w, b) in enumerate(layers):
                z = z @ w.T + b
                if i < len(layers) - 1:
                    z = z / (1 + np.exp(-z))
            out.append(1 / (1 + np.exp(-z[:, 0])))
        return np.mean(out, 0).astype(float)


def circuit(info):
    meeting = info.get("Meeting") or {}
    key = str((meeting.get("Circuit") or {}).get("Key"))
    return CIRCUITS["keys"].get(key) or CIRCUITS["names"].get(meeting.get("Name"), "unknown")


def lap_table(race):
    """The laps done so far, with the columns the research code expects."""
    periods, info = race.periods(), race.info
    weather = [w[0] for w in race.weather]
    rows = []
    for c in race.cars.values():
        team = ((race.raw.get("DriverList") or {}).get(str(c.num)) or {}).get("TeamName")
        stops = {v["lap"] for v in race.stops(c)}
        for n, x in sorted(c.laps.items()):
            compound, age = race.tyres(c, n)
            r = dict(driver=c.num, team=team, lap=n, t0=x["t0"], t1=x["t1"], lap_time=x["lap_time"], compound=compound,
                     age=np.nan if age is None else age, service=n in stops)
            for k in STATUS:
                r[k] = any(x["t0"] < b and x["t1"] > a for a, b in periods[k])
            i = max(np.searchsorted(weather, x["t0"]) - 1, 0)
            r["rain"], r["track_temp"] = race.weather[i][1:3] if weather else (0., 35.)
            rows.append(r)
    if not rows:
        return None
    # The research code compares laps with each other to tell if a status still held at the line,
    # and it leaves out the end of the race. Two kinds of helper rows give it what it needs live:
    # one says since when each status is off, the other says the race is not over.
    last = max(r["lap"] for r in rows)
    ghost = dict(driver=0, team=None, lap_time=np.nan, compound=None, age=np.nan, service=False, rain=0., track_temp=0.)
    for i, k in enumerate(STATUS):
        if not any(b == OPEN for _, b in periods[k]):
            off = max([b for _, b in periods[k]], default=0.)
            rows.append(ghost | {s: s != k for s in STATUS} | dict(lap=last + 2 + i, t0=off, t1=OPEN))
    rows.append(ghost | {s: True for s in STATUS} | dict(lap=last + 1, t0=np.nan, t1=FAR))
    d = pd.DataFrame(rows)
    d["lap_time"] = d.lap_time.astype(float)
    d["season"], d["round"], d["date"] = int(info["StartDate"][:4]), 0, info["StartDate"][:10]
    d["circuit"], d["N"], d["used_before"] = circuit(info), race.total_laps, None
    return d


class Forecaster:
    def __init__(self, folder):
        import joblib
        folder = Path(folder)
        self.models = {n: joblib.load(folder / f"{n}.joblib") for n in (*BLEND, "B0")}
        self.history = pd.read_json(folder / "history.json", dtype=dict(date=str), convert_dates=False)

    def table(self, race):
        """The model learned from races only: no chances in practice, qualifying or a sprint."""
        ready = race.total_laps and race.started and not race.finished and race.info.get("Name") == "Race"
        return lap_table(race) if ready else None

    def inputs(self, table):
        """The latest lap of each car, or None before the first one."""
        f = F.race_features(table)
        if "lap" not in f:
            return None
        return F.add_history(f.loc[f.groupby("driver").lap.idxmax()].reset_index(drop=True), self.history)

    def chances(self, f):
        p = M.to_pmf(f, M.blend([self.models[n].hazard(f) for n in BLEND]), self.models["B0"].q)
        within = lambda w: [float(x[:min(w, len(x) - 1)].sum()) for x in p]
        return f.assign(p3=within(3), p8=within(8), none=[float(x[-1]) for x in p]), p

    def from_table(self, table):
        """{car number: chances after its latest lap}"""
        f = self.inputs(table)
        if f is None:
            return {}
        f, _ = self.chances(f)
        return {int(r.driver): dict(lap=int(r.lap), p3=round(r.p3, 3), p8=round(r.p8, 3), none=round(r.none, 3)) for r in f.itertuples()}
