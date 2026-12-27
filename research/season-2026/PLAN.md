# 2026 test: plan written before any 2026 race was read

Nelson asked for this check on 27 December 2026. It replays the finished 2026 season lap by lap. At each lap the model only gets what was known when the car crossed the line.

## Frozen

- **Model:** the six-model blend, retrained on 2018-2025 with corrected stops. Settings are unchanged. It is not retrained during 2026.
- **References:** B0 (official lap baseline) and H1 (older best forest), trained on the same data.
- **Colours:** imminent is at least 40% within 3 laps, probable is at least 50% within 8 laps. Both were chosen earlier on 2021-2024 and were not changed after the stop correction.
- **Stop rule:** a pit visit on the same tyres is not a stop. Same rule as for 2018-2025.
- **Fingerprints:** `frozen.json` lists the training data, model files and code. `replay.py` refuses to run on 2026 if one of them moved.

## Measures

1. Main: mean log loss over all laps, with the gain over B0 and H1 and a 95% interval from resampling whole races. The model passes a comparison if the whole interval is above zero.
2. Reliability: announced against seen, in ten bands, at 3 and 8 laps.
3. Colours: how often each is right, the level of a random lap, and the share of stops flagged.
4. Average precision at 3 and 8 laps, results under a safety car, VSC or red flag, and each race.

2025 gives the point of comparison: models trained up to 2024, corrected stops. Its values are in `../beat-baseline/relabel.json`.

## Races

- All races with an official result, sprints excluded. A race is left out if OpenF1 lacks more than a tenth of its laps.
- A race cut short by two laps or more keeps the last full distance used at that circuit, because the cut was not known in advance.
- New circuits and new teams stay in. They have no history, and the model has to cope.

## Rules

- One scored run. No model, cut, feature or measure changes afterwards. If the code fails on the 2026 format, the fix is listed in the README.
- The 2026 rules changed cars and tyres a lot, so a drop is possible. The result is reported whatever it is.
- The public files were published after the races. Late corrections by the provider may be present, so this is a replay and not a live run.

## Rehearsal

The code was run on 2025 first. It rebuilt the 25,246 laps of the training table with identical inputs, and left out only Miami 2025.
