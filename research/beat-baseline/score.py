"""Scores shared by every model. Races, not laps, are the independent units."""
import numpy as np
from sklearn.metrics import average_precision_score


def score(f, pmf):
    """Per-checkpoint log loss and chance of a stop within three laps."""
    y = f.y.to_numpy()
    logloss = np.array([-np.log(p[v] if v >= 0 else p[-1]) for p, v in zip(pmf, y)])
    soon = np.array([p[:min(3, len(p) - 1)].sum() for p in pmf])
    return logloss, soon


def soon_label(f):
    return f.y.between(0, 2).to_numpy()


def summary(f, logloss, soon):
    t = soon_label(f)
    return dict(logloss=logloss.mean(), brier3=np.mean((soon - t) ** 2), ap3=average_precision_score(t, soon))


def best_threshold(t, p):
    grid = np.arange(1, 100) / 100
    f1 = [2 * (t & (p >= g)).sum() / max(t.sum() + (p >= g).sum(), 1) for g in grid]
    return grid[np.flatnonzero(np.isclose(f1, max(f1)))[-1]]


def alerts(f, soon, cut):
    t = soon_label(f); a = soon >= cut
    ev = (f.season * 100 + f["round"]).astype(str) + "-" + f.driver.astype(str) + "-" + (f.lap + 1 + f.y).astype(str)
    stops, hit = set(ev[t]), set(ev[t & a])
    return dict(cut=cut, precision=(t & a).sum() / max(a.sum(), 1), recall=(t & a).sum() / t.sum(),
                f1=2 * (t & a).sum() / (t.sum() + a.sum()), false_alerts=int((a & ~t).sum()),
                stops=len(stops), stops_found=len(hit))


def race_interval(f, diff, draws=4000, seed=5302026):
    """Mean gain with a 95% interval from resampling whole races."""
    g = f.assign(d=diff).groupby(["season", "round"]).d.agg(["sum", "size"]).to_numpy()
    pick = np.random.default_rng(seed).integers(0, len(g), (draws, len(g)))
    b = g[pick, 0].sum(1) / g[pick, 1].sum(1)
    per_race = g[:, 0] / g[:, 1]
    return dict(gain=g[:, 0].sum() / g[:, 1].sum(), low=np.quantile(b, .025), high=np.quantile(b, .975),
                races_better=int((per_race > 0).sum()), races=len(g))
