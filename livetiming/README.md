# Live timing

Our own small version of OpenF1: it reads the official F1 feed during a race, records it, and serves a phone app with tyres, gaps and stop chances.
It also replays past races through a stand-in for the F1 server, so everything can be tested and used outside race weekends.

This folder is separate from the rest of the repository. Only `forecast.py` reaches outside: it uses the inputs and models of `research/beat-baseline/`. Without models, the live timing still works and shows no chances. `render.yaml`, at the top of the repository, is the one other file: the host looks for it there.

## Host it

The phone needs a server that runs during the race. Nothing has to be set except one password.

- **[Deploy to Render](https://render.com/deploy?repo=https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset)**, from the phone. It asks for the password and gives a private address. The free plan sleeps after 15 minutes without a visitor, wakes up in about a minute, and keeps no recording. A paid plan stays on, but needs a disk on `/data` to keep the races through a restart (see `render.yaml`).
- **Any machine with Docker:** `docker build -f livetiming/Dockerfile -t livetiming .` from the top of the repository, then `docker run -p 8000:8000 -v live:/data -e LIVETIMING_PASSWORD=... livetiming`. Put HTTPS in front of it: without it, the phone cannot keep its screen on or install the app.

It uses about 260 MB of memory. It refuses to start in the image without `LIVETIMING_PASSWORD`. Changing the password shuts every phone out.

## Use it on a computer

```sh
pip install -r livetiming/requirements-models.txt   # requirements.txt alone gives everything but the stop chances

# A past race, as if it were live, at its real rhythm
python -m livetiming replay research/development-race/sources/11 --host 0.0.0.0
python -m livetiming replay 11326 --lap 19 --speed 5    # Silverstone 2026 from OpenF1, from lap 19, five times faster

# A real race, on the day
python -m livetiming serve --record recordings --host 0.0.0.0
```

Then open `http://<address of the computer>:8000` on the phone. Set `LIVETIMING_PASSWORD` before you leave the home network.

The trained models are in `model/`, made by `python -m livetiming.prepare` after each training (see the file). That step needs PyTorch, the server does not.

`python -m livetiming export RACE OUT` writes a replay page that needs no server. `demo/` holds one race made this way (gzip of its `replay.json`), so the app has something to show on its first day.

## The phone app

| Moment | What the app does |
| --- | --- |
| Between races | Shows the next race in the phone's time, and past races to replay from the start |
| A session starts | Goes live by itself |
| The TV runs late | Waits for it. One touch when the leader crosses the line on TV measures the delay, up to one lap. The server holds the data back, so nothing newer reaches the phone |
| Something happens | Shows an alert: safety car, red flag, and stops, likely stops and retirements of the followed drivers, or of the first three when none is followed |
| The phone slept | Reconnects, and lists what was missed |
| The network drops | Says so, with the age of the data, and tries again |
| After the flag | Shows the result, and keeps the race to replay if the server has a disk |
| The race is neutral | Hides the chances, which are far too low then (see Limits) |

Alerts show only while the app is open: there is no notification on a locked phone.

## How it fits together

```
F1 server ──┐
            ├─► feed.py ─► race.py ─► server.py ─► phone page, /v1 tables
simulator ──┘                 └─► forecast.py ─┘
```

| File | Role |
| --- | --- |
| `feed.py` | Connects to the feed, reconnects after a cut |
| `race.py` | Turns messages into laps, stops, tyres and track status |
| `forecast.py` | Computes the stop chances after each lap end |
| `server.py`, `view.py` | The pictures sent to the phone, the replays and the tables |
| `door.py`, `calendar.py` | The password, the next races |
| `web/` | The app: `app.js` (sources, sleep, settings), `draw.js` (what is shown), `alerts.js` (what is worth telling) |
| `simulator.py`, `sources.py` | Send a past race with the protocol of the F1 server |
| `measure.py`, `results.json` | Compares live chances with after-race chances |
| `prepare.py`, `export.py` | Make the model folder, and the replay page that needs no server |

`/v1/laps`, `stints`, `pit`, `position`, `intervals`, `race_control`, `weather`, `drivers` and `sessions` use OpenF1's names and filters, for example `/v1/laps?driver_number=4&lap_number>=10`. So the paid OpenF1 access can replace our reader with little work, if the official feed closes.

## What the simulator can and cannot show

| Source | What it is |
| --- | --- |
| Spain and Austria 2024, in `research/development-race/sources/` | The official feed as it was sent, with its delays and its mistakes |
| Any race recorded with `--record` | The same, for our own recordings |
| An OpenF1 race number, 2023 to 2026 | Rebuilt from tables published after the race: real times and gaps, but cleaner than a real feed. New tyres are announced 3.3 s after the pit exit, the usual delay in 2024 |

The simulator can cut the connection (`--cut-every 20`).

## The official feed

Checked on 2026-12-29, outside a session:

- It answers without an account, and returned the full final state of Abu Dhabi 2026.
- It did not return car telemetry or GPS positions. We do not use them.
- **Not checked:** that updates keep coming without an account during a session. The first chance is the next F1 session in 2027.
- The feed is unofficial for this use and can close or change without notice. The archive of past sessions now answers 401.

## Traps found in the feed

- A new set of tyres is often announced as "unknown, not changed" and corrected later, up to 15 laps later in Austria 2024.
- Race control changed its words in 2026. "VIRTUAL SAFETY CAR DEPLOYED" became "VSC DEPLOYED", and red flags lost their flag field. `race.py` reads both, and also the track status, which uses fixed codes. **`research/beat-baseline/build.py` does not know the new words**, so the 2026 tables miss every VSC and red flag.
- OpenF1 dates a pit visit by its exit, not its entry.

## Do the chances lose accuracy when computed live?

No loss was measured on 2026, and a very small one on the two official recordings. One lap end in six was checked: the race was stopped there, the chances were computed from the messages received so far, and compared with those from the after-race tables. Same models, same laps. Lower log loss is better.

| | Lap ends checked | Log loss, after-race tables | Log loss, live | Mean change of the 8-lap chance | Changes above 10 points |
| --- | ---: | ---: | ---: | ---: | ---: |
| 23 races of 2026, rebuilt from OpenF1 | 4,395 | 2.272 | 2.271 | 1.0 point | 2.0% |
| Spain and Austria 2024, official feed | 446 | 1.830 | 1.843 | 0.5 point | 0.9% |

- The two rows cannot be compared: the models learned from 2024, so its scores are flattered. Only the difference inside a row counts.
- The 2024 recordings are the better test of a real feed, and there are only two. They also lack the weather, replaced by fixed values.
- Part of the changes in 2026 come from the VSC and red flags that the after-race tables miss, so "after-race" is not the truth there.
- On the page, a new chance came at most one second after the lap end, in 17 lap ends at real speed. On a tenth of a processor, as the smallest hosts give, it took about 11 seconds, and 20 seconds to start.

Details by race are in `results.json`.

## Limits

- Exploratory work, like `research/beat-baseline/`. It does not follow the full V2 review process and changes no approved model or viewer.
- The chances change when a car ends a lap, not in the middle of one. A safety car shows on the page at once, but moves the chances only at the next line crossing, and even then they stay too low: at Silverstone 2026, 17 cars stopped under the safety car of lap 48, with 1 to 9% announced for the next 3 laps. The app hides them while it lasts.
- After a late connection, past lap dates are estimated, so the chances use less of the pace until a few laps have been seen.
- OpenF1's data is for non-commercial use. No code from OpenF1 or undercut-f1 is used here.

## Tests

- `python -m unittest livetiming.tests.test_livetiming` needs only `aiohttp`. It replays the two official recordings, through a real connection, with cuts and a restart, and checks the password, the TV delay and the replays.
- `node --test livetiming/tests/alerts.test.mjs` checks the alerts.
- The workflow also builds the image and starts it in 512 MB of memory.
