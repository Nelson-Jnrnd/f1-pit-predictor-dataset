"""Pit-stop timing models that share one output: a full distribution over the next stop.

A model gives the chance of stopping on each future lap, provided the car has not stopped yet.
`to_pmf` turns this into the project's official output, with an explicit chance of no stop.
B0 and H1 reproduce the two references of the repository, with the same settings.
"""
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler, SplineTransformer
from sklearn.impute import SimpleImputer

SEED, FLOOR = 5702026, 1e-6
META = {"driver", "team", "T", "y", "y_red", "season", "round", "date", "circuit", "lap", "race", "counts"}


def expand(f, train):
    """Checkpoint index and laps ahead `h`. In training, laps after the stop are left out."""
    K = (f.N - f.lap).to_numpy(int)
    y = f.y.to_numpy(int)
    n = np.maximum(K - 1, 0)
    if train:
        n = np.where(y >= 0, np.minimum(y + 1, n), n)
    idx = np.repeat(np.arange(len(f)), n)
    h = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    hit = h == y[idx]
    if train and "counts" in f:  # stops of the other kind end the wait but are not a target
        hit &= f.counts.to_numpy(bool)[idx]
    return idx, h, hit.astype(np.int8)


def q_open(f):
    y, K = f.y.to_numpy(), (f.N - f.lap).to_numpy()
    last = (y < 0) | (y >= K - 1)
    return float((y[last] < 0).mean())


def to_pmf(f, hazard, q):
    """List of arrays: one probability per remaining lap, then the chance of no stop."""
    K = (f.N - f.lap).to_numpy(int); out = []; o = 0
    for k in K:
        z = hazard[o:o + k - 1]; o += k - 1
        s = np.concatenate([[1.], np.cumprod(1 - z)])
        p = np.concatenate([s[:-1] * z, [s[-1] * (1 - q), s[-1] * q]])
        out.append(p * (1 - (k + 1) * FLOOR) + FLOOR)
    return out


THREADS = 1


def sample(idx, h, y, n_neg, rng):
    pos, neg = np.flatnonzero(y), np.flatnonzero(y == 0)
    if len(neg) <= n_neg:
        return idx, h, y, np.ones(len(y))
    keep = np.sort(np.concatenate([pos, rng.choice(neg, n_neg, replace=False)]))
    w = np.where(y[keep] == 1, 1., len(neg) / n_neg)
    return idx[keep], h[keep], y[keep], w


class B0:
    """Official reference: the average stop rate by number of laps ahead."""
    def fit(self, f):
        _, h, y = expand(f, True); h = np.minimum(h, 40)
        self.rate = np.bincount(h, y, 41) / np.maximum(np.bincount(h, minlength=41), 1)
        self.q = q_open(f); return self
    def hazard(self, f):
        return self.rate[np.minimum(expand(f, False)[1], 40)]


def h1_design(f, idx, h):
    """The 24 inputs of H1_PERCENT, the best forest so far in the repository."""
    N, L, c = (f[k].to_numpy(float)[idx] for k in ("N", "lap", "compound"))
    age = f.age.to_numpy(float)[idx]; miss = c < 0
    cols = [L / N, h / N, (L + h) / N, 1 / N, np.where(miss, -1, (age + h) / N), miss]
    cols += [c == i for i in range(5)] + [np.zeros(len(c))]
    last, best = f.last_lap, f.last_lap - f.pace_vs_best
    for v in (last, best, f.pace_vs_best, f.position, f.gap_leader, f.gap_ahead):
        v = v.to_numpy(float)[idx]
        cols += [np.where(np.isnan(v), -1, v), np.isnan(v)]
    return np.column_stack(cols).astype(np.float32)


class H1:
    def fit(self, f):
        idx, h, y, w = sample(*expand(f, True), 150000, np.random.default_rng(SEED))
        self.m = RandomForestClassifier(64, max_depth=12, min_samples_leaf=100, max_features="sqrt",
                                        criterion="log_loss", random_state=SEED, n_jobs=THREADS)
        self.m.fit(h1_design(f, idx, h), y, sample_weight=w); self.q = q_open(f); return self
    def hazard(self, f):
        idx, h, _ = expand(f, False)
        return self.m.predict_proba(h1_design(f, idx, h))[:, 1]


STATE = ["compound", "stops", "stint_laps", "just_pitted", "must_change", "mandatory_left", "position", "running"]
PACE = ["last_lap", "pace_vs_best", "pace_vs_stint_best", "pace_drop3", "pace_slope", "pace_vs_field"]
TRAFFIC = ["gap_ahead", "gap_leader", "gap_behind", "ahead_since_stop", "ahead_age_diff", "behind_since_stop",
           "behind_age_diff", "cars_in_pit_window", "clear_after_stop"]
FIELD = ["field_stopped_1", "field_stopped_3", "field_stopped_6", "field_more_stops", "field_mean_stops",
         "field_same_comp", "age_rank_same", "race_stint_len", "age_vs_race_stint", "mate_since_stop", "mate_stop_diff"]
TRACK = ["sc", "vsc", "red", "yellow", "neutral_laps", "neutral_so_far"]
WEATHER = ["rain", "rain_10", "track_temp", "temp_change", "on_wet", "wet_mismatch", "field_wet"]
HISTORY = ["hist_races", "hist_stops", "hist_pit_loss", "hist_neutral", "hist_first_stop", "hist_len", "age_vs_hist"]
GROUPS = dict(state=STATE, pace=PACE, traffic=TRAFFIC, field=FIELD, track=TRACK, weather=WEATHER, history=HISTORY)
RICH = sum(GROUPS.values(), [])
TIME = ["h", "lap_ahead", "progress", "laps_left_after", "age_then", "age_then_frac", "N"]


def rich_design(f, idx, h, cols=RICH):
    N, L, age = (f[k].to_numpy(float) for k in ("N", "lap", "age"))
    N, L, age = N[idx], L[idx], age[idx]
    t = [h, L + h + 1, (L + h + 1) / N, N - L - h - 1, age + h + 1, (age + h + 1) / N, N]
    X = f[cols].to_numpy(np.float32)[idx]
    extra = [t[4] - f.hist_len.to_numpy(float)[idx]] if "age_vs_hist" in cols else []
    extra += [t[4] - f.race_stint_len.to_numpy(float)[idx]] if "race_stint_len" in cols else []
    return np.column_stack(t + extra + [X]).astype(np.float32)


def names(cols=RICH):
    return (TIME + (["age_then_vs_hist"] if "age_vs_hist" in cols else [])
            + (["age_then_vs_race"] if "race_stint_len" in cols else []) + list(cols))


class Boost:
    """Gradient-boosted hazard on the rich inputs."""
    def __init__(self, cols=RICH, rounds=500, seeds=1, n_neg=600000, **params):
        self.cols, self.rounds, self.seeds, self.n_neg = cols, rounds, seeds, n_neg
        self.params = dict(objective="binary", learning_rate=.03, num_leaves=31, min_data_in_leaf=400, lambda_l2=20.,
                           feature_fraction=.4, bagging_fraction=.6, bagging_freq=1, verbose=-1, num_threads=THREADS,
                           max_bin=127) | params
    def fit(self, f):
        self.ms = []
        for s in range(self.seeds):
            idx, h, y, w = sample(*expand(f, True), self.n_neg, np.random.default_rng(SEED + s))
            X = rich_design(f, idx, h, self.cols)
            self.ms.append(lgb.train(self.params | dict(seed=SEED + s), lgb.Dataset(X, y, weight=w), self.rounds))
        self.q = q_open(f); return self
    def hazard(self, f):
        idx, h, _ = expand(f, False)
        X = rich_design(f, idx, h, self.cols)
        return np.mean([m.predict(X, num_threads=THREADS) for m in self.ms], 0)


# Inputs left out of the slim set: they mostly identify a race or a car.
SLIM = [c for c in RICH if c not in ("running", "last_lap", "pace_vs_best", "hist_races", "track_temp", "temp_change",
        "gap_leader", "neutral_so_far", "field_same_comp", "hist_neutral", "hist_pit_loss")]
CALM = dict(num_leaves=15, min_data_in_leaf=2000)


class Net:
    """Small neural network on the slim inputs, averaged over a few seeds."""
    def __init__(self, seeds=3, epochs=6, width=96, drop=.3):
        self.seeds, self.epochs, self.width, self.drop = seeds, epochs, width, drop
    def _x(self, f, idx, h):
        X = rich_design(f, idx, h, SLIM)
        c = f.compound.to_numpy()[idx]
        X = np.column_stack([X, np.exp(-h / 2.), np.exp(-h / 8.)] + [c == i for i in range(-1, 5)])
        return X, np.isnan(X[:, self.gaps]) if hasattr(self, "gaps") else None
    def _scale(self, X, miss):
        Z = np.clip((np.nan_to_num(X, nan=0.) * ~np.isnan(X) + np.isnan(X) * self.mu - self.mu) / self.sd, -4, 4)
        return np.hstack([Z, miss]).astype(np.float32)
    def fit(self, f):
        import torch
        from torch import nn
        self.nets = []
        for s in range(self.seeds):
            idx, h, y, w = sample(*expand(f, True), 250000, np.random.default_rng(SEED + s))
            X, _ = self._x(f, idx, h)
            if s == 0:
                self.mu, self.sd = np.nanmean(X, 0), np.nanstd(X, 0) + 1e-6
                self.gaps = np.flatnonzero(np.isnan(X).any(0))
            Z = torch.from_numpy(self._scale(X, np.isnan(X[:, self.gaps])))
            Y, W = torch.from_numpy(y.astype(np.float32)), torch.from_numpy((w / w.mean()).astype(np.float32))
            torch.manual_seed(SEED + s)
            net = nn.Sequential(nn.Linear(Z.shape[1], self.width), nn.SiLU(), nn.Dropout(self.drop),
                                nn.Linear(self.width, self.width), nn.SiLU(), nn.Dropout(self.drop), nn.Linear(self.width, 1))
            nn.init.constant_(net[-1].bias, -3.4)
            steps = self.epochs * (len(Z) // 1024 + 1)
            opt = torch.optim.AdamW(net.parameters(), 2e-3, weight_decay=.05)
            plan = torch.optim.lr_scheduler.OneCycleLR(opt, 4e-3, total_steps=steps)
            loss = nn.BCEWithLogitsLoss(reduction="none")
            for _ in range(self.epochs):
                for b in torch.randperm(len(Z)).split(1024):
                    opt.zero_grad(); (loss(net(Z[b])[:, 0], Y[b]) * W[b]).mean().backward(); opt.step(); plan.step()
            self.nets.append(net.eval())
        self.q = q_open(f); return self
    def hazard(self, f):
        import torch
        idx, h, _ = expand(f, False); X, miss = self._x(f, idx, h)
        with torch.no_grad():
            Z = torch.from_numpy(self._scale(X, miss))
            return np.mean([torch.sigmoid(torch.cat([n(z) for z in Z.split(100000)]))[:, 0].numpy() for n in self.nets], 0).astype(float)


def blend(hazards, weights=None):
    """Weighted average of the models' log-odds."""
    z = [np.log(np.clip(h, 1e-7, 1 - 1e-7) / (1 - np.clip(h, 1e-7, 1 - 1e-7))) for h in hazards]
    return 1 / (1 + np.exp(-np.average(z, axis=0, weights=weights)))


class Forest:
    """The repository's forest settings, on the rich inputs."""
    def __init__(self, cols=SLIM, n=100, depth=12, leaf=100, mf="sqrt"):
        self.cols, self.kw = cols, dict(n_estimators=n, max_depth=depth, min_samples_leaf=leaf, max_features=mf)
    def fit(self, f):
        idx, h, y, w = sample(*expand(f, True), 150000, np.random.default_rng(SEED))
        X = np.nan_to_num(rich_design(f, idx, h, self.cols), nan=-99.)
        self.m = RandomForestClassifier(**self.kw, criterion="log_loss", random_state=SEED, n_jobs=THREADS).fit(X, y, sample_weight=w)
        self.q = q_open(f); return self
    def hazard(self, f):
        idx, h, _ = expand(f, False)
        return self.m.predict_proba(np.nan_to_num(rich_design(f, idx, h, self.cols), nan=-99.))[:, 1]


class Logit:
    """Additive logistic model: smooth curves of each input, no interactions beyond compound and age."""
    def _x(self, f, idx, h):
        X = rich_design(f, idx, h)
        c = f.compound.to_numpy()[idx]; age = np.nan_to_num(X[:, 5])
        soon = np.exp(-h / 2.)
        nm = names(); g = lambda k: np.nan_to_num(X[:, nm.index(k)])
        inter = [(c == i) * 1. for i in range(-1, 5)] + [(c == i) * age for i in range(5)] + [soon]
        inter += [soon * g(k) for k in ("sc", "vsc", "red", "wet_mismatch", "rain", "field_stopped_1", "field_stopped_3",
                                        "ahead_since_stop", "pace_drop3", "age_vs_hist")]
        inter += [g("mandatory_left") * X[:, 2], g("mandatory_left") / np.sqrt(np.maximum(X[:, 3], 1.))]
        return X, np.column_stack(inter).astype(np.float32)
    def fit(self, f):
        idx, h, y, w = sample(*expand(f, True), 150000, np.random.default_rng(SEED))
        X, I = self._x(f, idx, h)
        self.a = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                               SplineTransformer(n_knots=5, degree=2, knots="quantile", extrapolation="constant"))
        self.b = StandardScaler()
        self.m = LogisticRegression(C=.02, max_iter=400).fit(np.hstack([self.a.fit_transform(X), self.b.fit_transform(I)]), y, sample_weight=w)
        self.q = q_open(f); return self
    def hazard(self, f):
        idx, h, _ = expand(f, False); out = []
        for part in np.array_split(np.arange(len(idx)), max(1, len(idx) // 200000)):
            X, I = self._x(f, idx[part], h[part])
            out.append(self.m.predict_proba(np.hstack([self.a.transform(X), self.b.transform(I)]))[:, 1])
        return np.concatenate(out)
