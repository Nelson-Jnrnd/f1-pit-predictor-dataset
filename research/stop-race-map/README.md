# Race map

One row per car for the whole race: tyres, stops and past chances on the left of the current lap, forecasts on the right.
Choose up to six cars to compare their forecasts and their gaps in seconds. It replays 2024, 2025 and 2026.

Nelson chose this view among three proposals. The other two are in the first commit of this branch.

| File | Role |
| --- | --- |
| `data.js` | The only file that knows the data format |
| `map.js` | The map |
| `compare.js` | The panel for the chosen cars |
| `app.js` | State and controls |
| `gaps.py` | Writes `data/gaps-<season>.json` from the corrected lap tables of `research/beat-baseline/` and `research/season-2026/` |

`data/races-*.json` and `data/calibration.json` come from `research/stop-probabilities/export.py` (pull request 76).
They use the corrected model, frozen before 2026 was scored once. After retraining, replace them. The accuracy figures on the page are read from `calibration.json`.

## Undercut and overcut

The estimates come from `research/undercut-overcut/export.py` (pull request 77). Copy its files to `data/`.
`undercut-<season>.json` holds one object per race:

```json
{"round": 4, "pit_loss": 219, "fields": ["lap", "behind", "ahead", "undercut", "overcut", "undercut_gain"], "rows": [[12, 16, 63, 306, 78, 20]]}
```

`undercut-fiabilite.json` holds the scores. The page always shows them next to the score of answering "no" every time.
The pit loss uses the whole race, so the page shows it only with the real stops.

Seasons with this file are listed in `UNDERCUT_SEASONS` in `data.js`. 2026 has none yet, and the page says so.

Chances are in thousandths and gains in tenths of a second. `null` or a missing pair shows "pas d'estimation".

Run it with `python3 -m http.server` in this directory.
