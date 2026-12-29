"""Were the dropped pit visits really made on the same tyres, or is tyre data missing?

Usage: check_visits.py RAW_DIR laps_before.parquet laps_after.parquet OUT.json
OpenF1 publishes how long a car stood still since late 2024. That measure plays no part in the rule.
"""
import json, sys
import pandas as pd

raw, before, after, out = sys.argv[1:5]
a, b = pd.read_parquet(before), pd.read_parquet(after)
key = ["season", "round", "driver", "lap"]
v = a[a.service].merge(b[key + ["service"]], on=key, suffixes=("", "_after")); v["dropped"] = ~v.service_after
ses = pd.read_json(f"{raw}/sessions.json"); ses["day"] = pd.to_datetime(ses.date_start.astype(str).str[:10])
v["day"] = pd.to_datetime(v.date)
v = pd.merge_asof(v.sort_values("day"), ses[["day", "session_key"]].sort_values("day"), on="day", direction="nearest", tolerance=pd.Timedelta("1D"))
pit = pd.read_json(f"{raw}/pit.json").rename(columns=dict(driver_number="driver", lap_number="lap"))
v = v.merge(pit[["session_key", "driver", "lap", "stop_duration"]].drop_duplicates(["session_key", "driver", "lap"]), how="left", on=["session_key", "driver", "lap"])
known = v[v.groupby("session_key").stop_duration.transform(lambda s: s.notna().mean()) > .3]
known = known.assign(track=known.red.map({True: "red flag", False: None}).fillna((known.sc | known.vsc).map({True: "safety car or VSC", False: "green"})))
t = known.groupby(["dropped", "track"]).stop_duration.agg(visits="size", stood_still="count").reset_index()
res = dict(visits=len(v), dropped=int(v.dropped.sum()), tyre_data_missing=int(v[["compound", "age"]].isna().any(axis=1).sum()),
           by_season=v.groupby("season").dropped.agg(["sum", "size"]).reset_index().to_dict("records"),
           races_with_stop_times=int(known.session_key.nunique()), standing_still=t.to_dict("records"))
json.dump(res, open(out, "w"), indent=1, default=int); print(json.dumps(res, default=int)[:600]); print(t)
