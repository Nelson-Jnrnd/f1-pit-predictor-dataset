# 2026: the final test

The model still beats the official baseline on 2026, but it does clearly worse than on 2025, and its lead over the older forest is not proven.

`PLAN.md`, the models and the cuts were frozen in commit 313676e before any 2026 race was downloaded. The scored run was made once, with no code change. 23 races, 26,401 laps.

| | 2025 | 2026 |
| --- | ---: | ---: |
| Log loss, B0 | 2.407 | 2.412 |
| Log loss, H1 | 2.179 | 2.281 |
| Log loss, blend | 2.131 | 2.258 |
| Gain over B0 (95% interval) | 0.275 (0.199 to 0.350) | 0.154 (0.050 to 0.250) |
| Gain over H1 (95% interval) | 0.047 (0.024 to 0.070) | 0.023 (-0.018 to 0.064) |
| Average precision, 3 laps | 0.350 | 0.281 |
| Average precision, 8 laps | 0.611 | 0.545 |
| "Imminent" is right | 46% | 40% |
| "Probable" is right | 61% | 58% |

- **Against the plan:** the comparison with B0 passes. The one with H1 does not, because its interval crosses zero.
- **By race:** the blend beats B0 in 18 of 23 races. It loses in Monaco, Silverstone, Sepang, Singapore and Interlagos.
- **Reliability:** the chances are too high in the middle of the scale. For 40-50% announced within 8 laps, 31% were seen (22 to 42).
- **Why it drops is not known.** The new cars and tyres are a likely cause, but nothing here tests that.

## Limits

- This is a replay, not a live run. The inputs of every race were rebuilt from data cut at random instants and did not move, but the public files may contain corrections made after the race.
- All 23 races have at least 99% of their laps. Canada keeps its earlier distance of 70 laps, as the plan requires, although the winner completed 68.
- 2026 has now been used. Any later change of the model needs new races for a fair test.

## Run

Check out commit 313676e: `replay.py` refuses to run if the frozen code, data or models moved. The model files are in the project folder `battre-baseline/modeles-2026`.

```sh
python freeze.py checkpoints.parquet MODELS_DIR
python replay.py laps.parquet MODELS_DIR RAW_2026 OUT_2026 2026 checkpoints.parquet
```
