"""Compare the split models with the current blend on the same forecasts.

Usage: split_score.py checkpoints.parquet laps.parquet DEV_DIR SPLIT_DIR OUT.json
"""
import json, sys
import numpy as np, pandas as pd
import models as M, score as S
from compare import FOLDS
from final import BLEND
from split import GREEN, add_kind

join = lambda a, b: 1 - (1 - a) * (1 - b)


def soon3(f, h):
    return np.array([1 - np.prod(1 - z[:3]) for z in np.split(h, np.cumsum(np.maximum((f.N - f.lap).to_numpy() - 1, 0))[:-1])])


def at_recall(t, p, r):
    s = np.sort(p[t])[::-1]; a = p >= s[int(np.ceil(r * len(s))) - 1]
    return dict(false=int((a & ~t).sum()), precision=float(t[a].mean()))


if __name__ == "__main__":
    path, lpath, dev, sp, out = sys.argv[1:6]
    f = pd.read_parquet(path); f = add_kind(f[f.season.isin(FOLDS)], pd.read_parquet(lpath))
    L, P, T, V = {}, {}, {}, []
    for y in FOLDS:
        va = f[f.season == y].reset_index(drop=True); V.append(va)
        q = float(np.load(f"{dev}/B0-{y}.npz")["q"])
        one = {n: np.load(f"{dev}/{n}-{y}.npz")["h"] for n in BLEND}
        g = {n: np.load(f"{sp}/{n}-green-{y}.npz")["h"] for n in GREEN}
        dr, fa = np.load(f"{sp}/boost_xt-direct-{y}.npz")["h"], np.load(f"{sp}/lgb-factored-{y}.npz")["h"]
        G, cur = M.blend(list(g.values())), M.blend(list(one.values()))
        hz = {"H1": one["H1"], "current": cur, "split_direct": join(G, dr), "split_factored": join(G, fa), "split_both": join(G, (dr + fa) / 2)}
        hz["current+split"] = M.blend([cur, hz["split_both"]])
        hz["one boost_xt"], hz["split boost_xt"] = one["boost_xt"], join(g["boost_xt"], (dr + fa) / 2)
        for n, h in hz.items():
            ll, so = S.score(va, M.to_pmf(va, h, q)); L.setdefault(n, []).append(ll); P.setdefault(n, []).append(so)
        for n, h in {"green part": G, "current": cur, "direct": dr, "factored": fa}.items(): T.setdefault(n, []).append(soon3(va, h))
    va = pd.concat(V, ignore_index=True); t = S.soon_label(va); res = {}
    L, P, T = ({k: np.concatenate(v) for k, v in d.items()} for d in (L, P, T))
    for n in L:
        r = S.summary(va, L[n], P[n]) | {f"recall{int(100 * k)}": at_recall(t, P[n], k) for k in (.3, .5)}
        r["vs_current"] = S.race_interval(va, L["current"] - L[n]); res[n] = r; g = r["vs_current"]
        print(f"{n:15s} ll {r['logloss']:.4f} br {r['brier3']:.4f} ap {r['ap3']:.3f} P@30 {r['recall30']['precision']:.3f} P@50 {r['recall50']['precision']:.3f} FA {r['recall50']['false']} vs current {g['gain']:+.4f} [{g['low']:+.4f},{g['high']:+.4f}] {g['races_better']}/88")
    tg = t & ~va.neutral_stop.to_numpy(); tn = t & va.neutral_stop.to_numpy()
    from sklearn.metrics import average_precision_score as ap
    for nm, y, ks in (("strategic", tg, ("green part", "current")), ("neutralised", tn, ("direct", "factored", "current"))):
        keep = ~(t & ~y)  # stops of the other kind are left out
        res[nm] = {k: dict(ap=ap(y[keep], T[k][keep]), **at_recall(y[keep], T[k][keep], .5)) for k in ks}; print(nm, int(y.sum()), res[nm])
    now = va[["sc", "vsc", "red"]].max(axis=1).to_numpy() > 0
    print("rows under neutral now", now.sum(), {k: round(ap(t[now], P[k][now]), 3) for k in ("current", "split_both", "current+split")}, "loss", {k: round(L[k][now].mean(), 3) for k in ("current", "split_both", "split_direct", "split_factored")})
    json.dump(res, open(out, "w"), indent=1, default=float)
