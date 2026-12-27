"""Download the 2023-2025 race sessions from OpenF1 into a raw cache.

2026 is not in YEARS on purpose: it is the final test, read only by ../season-2026/replay.py.
"""
import json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

API = "https://api.openf1.org/v1/"
ENDPOINTS = {"laps": 4, "stints": 8, "pit": 8, "race_control": 8, "weather": 8,
             "session_result": 12, "drivers": 8}
YEARS = (2023, 2024, 2025)


def get(endpoint, params):
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                time.sleep(2.1)  # the free tier allows 30 requests a minute
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            time.sleep(5 * 2 ** attempt)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"giving up on {url}")


def pit_visits(years=YEARS):
    """Independent pit-lane visits from Jolpica, with car numbers, to date the OpenF1 tyre changes."""
    def pages(path):
        offset = 0
        while True:
            url = f"https://api.jolpi.ca/ergast/f1/{path}.json?limit=100&offset={offset}"
            for attempt in range(6):
                try:
                    with urllib.request.urlopen(url, timeout=60) as r:
                        d = json.load(r)["MRData"]
                    break
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(5 * 2 ** attempt)
            else:
                raise RuntimeError(url)
            time.sleep(0.35)
            yield from d["RaceTable"]["Races"]
            offset += 100
            if offset >= int(d["total"]):
                return
    rows = []
    for year in years:
        number, rounds = {}, set()
        for race in pages(f"{year}/results"):
            rounds.add(int(race["round"]))
            for r in race["Results"]:
                number[race["round"], r["Driver"]["driverId"]] = int(r["number"])
        for n in sorted(rounds):
            for race in pages(f"{year}/{n}/pitstops"):
                rows += [dict(season=year, round=n, driver_number=number[race["round"], p["driverId"]],
                              lap_number=int(p["lap"])) for p in race["PitStops"]]
    return rows


def main(out, years=YEARS):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    sessions = [s for y in years for s in get("sessions", {"year": y, "session_name": "Race"})]
    assert {s["year"] for s in sessions} <= set(years)
    (out / "sessions.json").write_text(json.dumps(sessions))
    if not (out / "visits.json").exists():
        (out / "visits.json").write_text(json.dumps(pit_visits(years)))
    keys = [s["session_key"] for s in sessions if not s.get("is_cancelled")]
    for endpoint, size in ENDPOINTS.items():
        path = out / f"{endpoint}.json"
        if path.exists():
            continue
        rows = []
        for i in range(0, len(keys), size):
            rows += get(endpoint, [("session_key", k) for k in keys[i:i + size]])
        path.write_text(json.dumps(rows))
        print(endpoint, len(rows), len({r["session_key"] for r in rows}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
