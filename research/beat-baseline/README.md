# Beating the pit-stop baselines

Question: given what is known when a car finishes a lap, when is its next tyre stop?
The output keeps the project's meaning: one probability for each remaining lap, plus the chance of no further stop.

## Choice frozen before 2025 was scored

- Test season: 2025, scored once by `final.py`. 2026 is never downloaded.
- Model: an equal-weight average of the log-odds of six models (H1, logistic, forest, two boosted-tree models, neural network). Settings are in `compare.py`.
- References: B0, the project's official lap baseline, and H1, its best forest. Both are refitted here with their original settings, on the new data.
- Main score: mean log loss over all known outcomes. Uncertainty: 95% interval from resampling whole races.
- Alert threshold: the best F1 on the 2021-2024 forecasts.
- The choice used 2021-2024 only. Fifteen models and blends were compared there, so those scores are slightly optimistic.

The choice above was written before the first 2025 score. The commit came just after it, because the first commit command failed.

## Result

The blend beats both references on 2025 (23 races, 25,246 checkpoints). Lower log loss is better.

| Model | Log loss 2021-2024 | Log loss 2025 | 2025 gain over H1 (95% interval) | Average precision, stop within 3 laps |
| --- | ---: | ---: | --- | ---: |
| blend | 2.1206 | 2.2021 | +0.0380 (+0.0118 to +0.0638) | 0.339 |
| forest | 2.1595 | 2.2060 | +0.0341 (+0.0013 to +0.0638) | 0.327 |
| boost_xt | 2.1421 | 2.2153 | +0.0248 (-0.0054 to +0.0539) | 0.335 |
| H1 | 2.1862 | 2.2401 | reference | 0.281 |
| net | 2.2300 | 2.2619 | -0.0219 (-0.0878 to +0.0355) | 0.328 |
| boost | 2.1469 | 2.2772 | -0.0371 (-0.0859 to +0.0110) | 0.298 |
| logit | 2.1928 | 2.2797 | -0.0397 (-0.0919 to +0.0078) | 0.298 |
| B0 | 2.3946 | 2.4513 | -0.2112 (-0.2866 to -0.1302) | 0.077 |

- Against B0 the blend gains 0.249 (0.154 to 0.340). It beats H1 in 18 of 23 races.
- When both catch half of the checkpoints followed by a stop within three laps, the blend raises 2,374 false alerts and H1 3,173. This comparison was added after the scoring.
- Two alerts in three are still false at that setting. The blend also states slightly high chances between 5% and 40%.
- These numbers cannot be compared with the older 2.16 for H1: the races, data source and known outcomes differ.

## Correction of the stops (27 December 2026)

416 of the 5,660 recorded stops of 2018-2025 were pit visits on the same tyres, 93 of them in 2025. The results above were trained and scored with them. `build.py` now drops them.

- **They are not missing data.** Every one of these laps has a compound and a tyre age. OpenF1 measures how long a car stood still in 29 races of 2024-2025. Under a safety car or VSC, 1 of the 122 dropped visits has such a time, against 165 of the 181 kept stops. Race control says "safety car through the pit lane" in the worst races.
- The rule: the next lap has the same compound and the tyre age simply goes on. Drive-through and stop-go penalties are dropped too. A few visits may remain wrongly counted, for example three in Australia 2025 where the source restarts the tyre age.

All models judged on the corrected stops. `relabel.py` makes this table; the old blend keeps its old training.

| Model | Log loss 2021-2024 | Log loss 2025 | Average precision 2025, 3 laps | 8 laps |
| --- | ---: | ---: | ---: | ---: |
| B0 | 2.3882 | 2.4068 | 0.071 | 0.203 |
| H1 | 2.1692 | 2.1786 | 0.284 | 0.563 |
| Old blend | 2.1061 | 2.1403 | 0.348 | 0.608 |
| New blend | 2.1050 | 2.1314 | 0.350 | 0.611 |

- The new blend beats B0 by 0.275 (0.199 to 0.350) and H1 by 0.047 (0.024 to 0.070) on 2025.
- Retraining brings no proven gain: 0.009 over the old blend on 2025 (-0.002 to +0.021). The correction makes the scores right; it does not make the model better.

The 2026 result is in `../season-2026`.

## Data

- 2018-2022: the CSV files of this repository. 2023-2025: OpenF1. Pit visits from Jolpica correct OpenF1 stop dates. Total: 166 races.
- Excluded: Austria 2020, Belgium 2021, Austria 2022 and Miami 2025. The reasons are in `build.py`.
- Red-flag tyre changes count as stops, as the approved target requires.
- The files were published after the races, so later corrections may be present.
- This is an exploratory comparison. It does not follow the full V2 review process and changes no approved model or viewer.

## Run

```sh
pip install -r requirements.txt
python fetch.py RAW                                  # about 4 minutes, API rate limits
python build.py RAW calendar.csv laps.parquet
python features.py laps.parquet checkpoints.parquet
python test_no_future.py laps.parquet RAW            # inputs do not change when the future is removed
python explore.py checkpoints.parquet explore.json
python compare.py checkpoints.parquet dev
python final.py checkpoints.parquet dev final.json
```
