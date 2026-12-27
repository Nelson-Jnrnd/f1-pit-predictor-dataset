"""Fit the seven models once on 2018-2025 and save them, before any 2026 race is downloaded.

Usage: freeze.py checkpoints.parquet MODELS_DIR
Writes the models and frozen.json: a fingerprint of the data, of each model file and of the code.
"""
import hashlib, json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent; BASE = HERE.parent / "beat-baseline"
sys.path.insert(0, str(BASE))
import joblib, pandas as pd
from compare import CANDIDATES
from final import BLEND

CODE = [BASE / n for n in ("build.py", "features.py", "models.py", "compare.py", "final.py", "score.py", "fetch.py", "relabel.py", "test_no_future.py", "calendar.csv")]
CODE += [HERE / "replay.py", HERE.parent / "stop-probabilities" / "calibrate.py"]
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def fit(job):
    name, path, out = job
    import torch; torch.set_num_threads(1)
    f = pd.read_parquet(path); assert f.season.max() == 2025
    joblib.dump(CANDIDATES[name]().fit(f), f"{out}/{name}.joblib", compress=3); return name


if __name__ == "__main__":
    path, out = sys.argv[1:3]; Path(out).mkdir(parents=True, exist_ok=True); names = sorted((*BLEND, "B0"), key=lambda n: n != "boost_xt")
    todo = [n for n in names if not Path(f"{out}/{n}.joblib").exists()]
    with ProcessPoolExecutor(4) as pool:
        for n in pool.map(fit, [(n, path, out) for n in todo]): print(n, flush=True)
    json.dump(dict(data=sha(path), models={n: sha(f"{out}/{n}.joblib") for n in names}, code={p.name: sha(p) for p in CODE}),
              open(HERE / "frozen.json", "w"), indent=1)
