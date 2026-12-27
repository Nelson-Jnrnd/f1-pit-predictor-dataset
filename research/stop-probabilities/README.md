# Stop probabilities per car

A page that replays 2024 and 2025 races lap by lap. For each car it shows the chance of a tyre stop within 3 laps and within 8 laps, with two colours:

- **Imminent:** at least 40% within 3 laps.
- **Probable:** at least 50% within 8 laps.

The model is the blend frozen in `../beat-baseline`. It has not changed. The two cuts were chosen on 2021-2024.

## Can the percentages be trusted?

On average yes, within a margin. "Seen" is how often the stop really came. Brackets are 95% intervals from resampling whole races.

| Announced within 8 laps | Seen 2021-2024 | Seen 2025 |
| --- | --- | --- |
| 20-30% | 26% (22 to 30) | 22% (15 to 29) |
| 40-50% | 45% (38 to 51) | 35% (28 to 41) |
| 60-70% | 61% (55 to 68) | 60% (50 to 71) |
| 80-90% | 88% (83 to 93) | 84% (76 to 91) |

- In 2025 the model is too confident between 10% and 60%.
- No correction is applied. One fitted on earlier seasons gave a clearly worse log loss in 2022 and 2024 and almost no change in 2023 and 2025. The error changes direction from season to season.
- Under a safety car, VSC or red flag, the 3-lap chance is too low: 8% announced, 15% seen in 2021-2024. The page shows a warning.

| Colour | Right 2021-2024 | Right 2025 | Stops flagged 2025 | Right for a random lap, 2025 |
| --- | ---: | ---: | ---: | ---: |
| Imminent | 52% | 47% | 22% | 8% |
| Probable | 68% | 63% | 53% | 22% |

2025 had already been scored once in `../beat-baseline`, so it is not a blind test. 2026 was not read.

## Doubtful stops in the data

366 of the 4,035 recorded stops since 2021 look like the car kept its tyres: same compound, and the tyre age goes on. Examples are Australia 2025 (41) and Canada 2025 (49). The likely causes are laps through the pit lane and red flags without a tyre change.

The blend was trained and scored with these stops. Removing the 16 races with at least five of them leaves the conclusions above unchanged (`calibration.json`, `doubtful_stops`). The page marks the affected races. Fixing this means rebuilding the table and refitting the models, which is not done here.

## Status

This is exploratory work, like `../beat-baseline`. It does not follow the full V2 review process, and it does not change the approved Replay Explorer. The approved prediction stays the full distribution; the two chances are sums over it.

## Run

`checkpoints.parquet`, `laps.parquet` and `DEV_DIR` come from `../beat-baseline`.

```sh
pip install -r ../beat-baseline/requirements.txt
python forecast.py checkpoints.parquet DEV_DIR forecasts.parquet     # fits the 2025 models once, a few minutes
python calibrate.py forecasts.parquet laps.parquet calibration.json
python export.py forecasts.parquet laps.parquet calibration.json SITE
python test_forecasts.py forecasts.parquet SITE
python -m http.server --directory SITE
```
