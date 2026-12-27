"""Measure the estimates on real attempts. Usage: score.py events.parquet laps.parquet SEASON [OUT.json]

Each season is forecast by a model fitted on earlier seasons only.
"""
import json, sys
import numpy as np, pandas as pd
from sklearn.metrics import log_loss, roc_auc_score
from estimate import GAP, Estimate, add_left, attempts
from pairs import load


def cutoff(train):
    """Best yes/no rule on the gap alone: 'it works under X seconds'."""
    options = np.arange(0, 8.01, .1)
    return float(options[np.argmax([((train.gap < x) == (train.win == 1)).mean() for x in options])])


def measure(train, test, kind):
    tr, te = train[train.kind == kind], test[test.kind == kind].copy()
    fit_rows = tr[tr.green & tr.dry]
    model, rule = Estimate(kind).fit(tr), Estimate(kind, GAP).fit(tr)
    te["p"], te["simple"], te["base"] = model.chance(te), rule.chance(te), fit_rows.win.mean()
    low, mid, high = model.gain(te).T
    te["inside"] = (te.gain >= low) & (te.gain <= high)
    x = cutoff(fit_rows); out = dict(simple_cutoff_s=x)
    for name, t in (("green", te[te.green & te.dry]), ("all", te)):
        y = t.win.to_numpy(); yes = t.p >= .5
        r = dict(n=len(t), races=int(t["round"].nunique()), succeeded=y.mean(),
                 right=(yes == y).mean(), right_simple=((t.gap < x) == y).mean(), right_always_no=1 - y.mean(),
                 yes_said=int(yes.sum()), yes_right=y[yes].mean() if yes.any() else None,
                 successes_found=yes[y == 1].mean(), gain_inside_80=t.inside.mean(), auc=roc_auc_score(y, t.p), auc_simple=roc_auc_score(y, t.simple))
        for k in ("p", "simple", "base"):
            r["log_loss_" + k] = log_loss(y, t[k], labels=[0, 1])
        # Uncertainty: draw whole races again, because pairs of one race are linked.
        loss = lambda q: -(y * np.log(q) + (1 - y) * np.log(1 - q))
        parts = pd.DataFrame(dict(r=t["round"], simple=loss(t.simple) - loss(t.p), base=loss(t.base) - loss(t.p), n=1.)).groupby("r").sum()
        draw = np.random.default_rng(0).integers(0, len(parts), (4000, len(parts)))
        for k in ("simple", "base"):
            v = parts[k].to_numpy()[draw].sum(1) / parts.n.to_numpy()[draw].sum(1)
            r[f"gain_over_{k}"] = [parts[k].sum() / len(t), *np.quantile(v, [.025, .975])]
        bins = pd.cut(t.p, [0, .1, .2, .3, .5, 1])
        r["table"] = [dict(range=str(b), n=len(g), said=g.p.mean(), seen=g.win.mean()) for b, g in t.groupby(bins, observed=True)]
        out[name] = r
    return out


if __name__ == "__main__":
    season = int(sys.argv[3])
    e = attempts(add_left(pd.read_parquet(sys.argv[1]), load(sys.argv[2])))
    result = {k: measure(e[e.season < season], e[e.season == season], k) for k in ("undercut", "overcut")}
    text = json.dumps(result, indent=1, default=float)
    if len(sys.argv) > 4:
        open(sys.argv[4], "w").write(text + "\n")
    print(text)
