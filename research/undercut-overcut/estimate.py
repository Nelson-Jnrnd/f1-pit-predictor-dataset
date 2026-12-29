"""The frozen estimates. Settings were chosen on 2021-2024 only, before 2025 was scored.

- Undercut: a logistic model on the gap, pace, tyres and traffic.
- Overcut: the gap alone. No richer model beat it on 2021-2024, so none is used.
- The simple rule, for both: a logistic model on the gap alone.
"""
import numpy as np, pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import HuberRegressor, LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

GAP = ["gap", "log_gap"]
FULL = GAP + ["pace_diff", "age_b", "age_a", "fade_b", "fade_a", "jam_b", "jam_a", "team_pair", "between",
              "comp_b", "comp_a", "room_a"]
INPUTS = {"undercut": FULL, "overcut": GAP}
MIN_AGE, MIN_LAP, MIN_LEFT = 5, 4, 16      # outside this range there are almost no real attempts to learn from
CLIP = 15                                  # seconds: limits the weight of very slow stops


def add_inputs(e):
    return e.assign(log_gap=np.log(e.gap + .3), jam_b=(e.traffic_b < 2).astype(int), jam_a=(e.traffic_a < 2).astype(int),
                    team_pair=e.teammates.astype(int))


def estimable(e):
    """Known at the time of the estimate: slick tyres, green track, normal stint, enough laps left."""
    return (e.comp_b.notna() & e.comp_a.notna() & e.green_before & e.pace_diff.notna() & (e.gap > 0)
            & (e[["age_b", "age_a"]].min(axis=1) >= MIN_AGE) & (e.lap >= MIN_LAP) & (e.left >= MIN_LEFT))


def attempts(e):
    """Past attempts with a known outcome. `green` and `dry` also look at what happened after the estimate."""
    e = add_inputs(e)
    e = e[estimable(e) & e.after.notna() & ~e.again].copy()
    e["win"], e["gain"] = (e.after < 0).astype(int), e.gap - e.after
    return e


class Estimate:
    def __init__(self, kind, inputs=None):
        self.kind, self.inputs = kind, inputs or INPUTS[kind]

    def fit(self, e):
        e = e[(e.kind == self.kind) & e.green & e.dry]
        parts = lambda: (SimpleImputer(), StandardScaler())
        self.chance_model = make_pipeline(*parts(), LogisticRegression(alpha=20 if len(self.inputs) > 2 else 1)).fit(e[self.inputs], e.win)
        gain = e.gain.clip(-CLIP, CLIP)
        self.gain_model = make_pipeline(*parts(), HuberRegressor(alpha=50, max_iter=500)).fit(e[self.inputs], gain)
        self.spread = np.quantile(gain - self.gain_model.predict(e[self.inputs]), [.1, .5, .9])
        return self

    def chance(self, e):
        return self.chance_model.predict_proba(e[self.inputs])[:, 1]

    def gain(self, e):
        """Seconds gained on the other car: low, middle and high. Eight cases in ten should fall between low and high."""
        return self.gain_model.predict(e[self.inputs])[:, None] + self.spread


def add_left(e, laps):
    n = laps.groupby(["season", "round"]).N.first()
    return e.assign(left=n.reindex(pd.MultiIndex.from_frame(e[["season", "round"]])).to_numpy() - e.lap)
