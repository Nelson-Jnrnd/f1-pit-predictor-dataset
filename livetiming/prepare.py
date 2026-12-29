"""Make the model folder the live server needs, once after each training.

Usage: python -m livetiming.prepare RESEARCH_MODELS OUT LAPS.parquet [MORE_LAPS.parquet ...]
Needs PyTorch, to read the neural network. The server does not.
"""
import shutil, sys
from pathlib import Path
import joblib, pandas as pd
from .forecast import BLEND, F, PlainNet

if __name__ == "__main__":
    src, out, laps = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    out.mkdir(parents=True, exist_ok=True)
    for n in (*BLEND, "B0"):
        if n != "net":
            shutil.copyfile(src / f"{n}.joblib", out / f"{n}.joblib")
    joblib.dump(PlainNet(joblib.load(src / "net.joblib")), out / "net.joblib", compress=3)
    d = pd.concat([pd.read_parquet(p) for p in laps], ignore_index=True)
    history = pd.DataFrame([F.race_summary(r) for _, r in d.groupby(["season", "round"])])
    history.to_json(out / "history.json", orient="records")
    print(f"{len(history)} races of history, up to {history.date.max()}")
