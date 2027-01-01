"""Write a replay as plain files: the same page, fed by a list of changes instead of a server.

Every picture in it was computed from the messages received up to that moment, as the live server does.
"""
import json, shutil
from pathlib import Path
from . import view
from .race import Race
from .server import WEB

EVERY = 4.  # seconds of race between two pictures


def pictures(events, forecaster):
    race, chances, past, last, laps, end = Race(), {}, {}, None, 0, None
    begin = next(t for t, topic, d in events if topic == "SessionStatus" and d.get("Status") == "Started") - 60
    for t, topic, d in events:
        if t >= begin and (last is None or t - last >= EVERY):
            last, done = t, sum(c.done for c in race.cars.values())
            if forecaster and done != laps:
                laps, table = done, forecaster.table(race)
                chances = forecaster.from_table(table) if table is not None else {}
                view.remember(past, chances)
            # Through JSON, so that a comparison sees what the page would see.
            yield t - begin, json.loads(json.dumps(view.build(race, chances, forecaster is not None, past)))
            # Behind the winner, places still change until everyone is home.
            end = end or t + 600 if race.finished else None
            if race.closed or end and t > end:
                return
        race.apply(topic, d, t)


def export(events, forecaster, out):
    out, old, frames = Path(out), {}, []
    for t, new in pictures(events, forecaster):
        diff = view.changes(old, new)
        old = new
        if set(diff) - {"time"}:
            frames.append([round(t), diff])
    out.mkdir(parents=True, exist_ok=True)
    for p in WEB.iterdir():
        if p.is_file():
            shutil.copy(p, out)
    if old.get("circuit"):
        (out / "circuits").mkdir(exist_ok=True)
        shutil.copy(WEB / "circuits" / f"{old['circuit']}.json", out / "circuits")
    page = (WEB / "index.html").read_text().replace("<body>", '<body data-replay="replay.json">').replace('<link rel="manifest" href="manifest.webmanifest">\n', '')
    (out / "index.html").write_text(page)
    (out / "replay.json").write_text(json.dumps(frames, separators=(",", ":"), ensure_ascii=False))
    print(f"{len(frames)} pictures, {(out / 'replay.json').stat().st_size / 1e6:.1f} MB")
