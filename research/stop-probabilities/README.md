# Stop probabilities per car

A page that replays the races of 2024, 2025 and 2026 lap by lap. For each car it shows the chance of a tyre stop within 3 laps and within 8 laps, with two colours:

- **Imminent:** at least 40% within 3 laps.
- **Probable:** at least 50% within 8 laps.

The model is the blend of `../beat-baseline`, retrained after the stop correction described there. Its settings have not changed. The two cuts were chosen on 2021-2024.

## Can the percentages be trusted?

Roughly, but they have been too high since 2025. "Seen" is how often the stop really came. Brackets are 95% intervals from resampling whole races.

| Announced within 8 laps | Seen 2021-2024 | Seen 2025 | Seen 2026 |
| --- | --- | --- | --- |
| 20-30% | 26% (22 to 30) | 21% (14 to 28) | 23% (16 to 31) |
| 40-50% | 45% (39 to 51) | 35% (28 to 42) | 31% (22 to 42) |
| 60-70% | 60% (54 to 67) | 60% (51 to 71) | 58% (50 to 68) |
| 80-90% | 89% (83 to 94) | 83% (75 to 91) | 80% (74 to 87) |

- No correction is applied. One fitted on earlier seasons was tested up to 2025: it made 2022 and 2024 worse and changed almost nothing in 2023 and 2025. It was not tried on 2026, which was scored once with everything frozen.
- Under a safety car, VSC or red flag, the 3-lap chance was too low in 2021-2024 (6% announced, 10% seen) and in 2026 (5% against 9%), but too high in 2025 (6% against 4%).

| Colour | Right 2021-2024 | Right 2025 | Right 2026 | Random lap 2026 | Stops flagged 2026 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Imminent | 53% | 46% | 40% | 9% | 21% |
| Probable | 68% | 61% | 58% | 23% | 57% |

## Status

This is exploratory work, like `../beat-baseline`. It does not follow the full V2 review process, and it does not change the approved Replay Explorer. The approved prediction stays the full distribution; the two chances are sums over it.

## Run

`checkpoints.parquet`, `laps.parquet` and `DEV_DIR` come from `../beat-baseline`. `OUT_2026` and `RAW_2026` come from `../season-2026`.

```sh
pip install -r ../beat-baseline/requirements.txt
python forecast.py checkpoints.parquet DEV_DIR forecasts.parquet     # fits the 2025 models once, a few minutes
python calibrate.py forecasts.parquet laps.parquet calibration.json
python export.py forecasts.parquet laps.parquet calibration.json SITE OUT_2026 RAW_2026
python test_forecasts.py forecasts.parquet SITE OUT_2026/forecasts-2026.parquet
python -m http.server --directory SITE
```
