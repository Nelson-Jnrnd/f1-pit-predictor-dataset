# Three interface proposals

Three ways to show the same stop forecasts, to compare before replacing the page in `research/stop-probabilities/`.

| Proposal | File | Question it answers |
| --- | --- | --- |
| Ma voiture | `view-duel.js` | Which direct rival is about to stop? |
| Le peloton | `view-peloton.js` | How many cars are about to stop together? |
| La course | `view-course.js` | How do the strategies unfold over the race? |

`data.js` is the only file that knows the data format. `app.js` holds the shared state and controls.

`data/` contains the output of `research/stop-probabilities/export.py` (pull request 76), 2024 and 2025 only.
After retraining, replace those files. The accuracy figures on the page are read from `calibration.json`.
To add a season, add its file and its year to `SEASONS` in `data.js`.

Run it with `python3 -m http.server` in this directory.
