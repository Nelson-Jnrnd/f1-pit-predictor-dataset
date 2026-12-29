# Undercut and overcut

Question: car B is less than 8 seconds behind car A. If one of them stops at the end of the next lap and the other
within the five laps after that, is B ahead once both have stopped?

- **Undercut**: B stops first. **Overcut**: A stops first.
- Position is read at the line when the second car finishes its out-lap. Two laps later it is the same in 96% of undercuts and 98% of overcuts.

## Real attempts, 2018-2025, dry and green

| Gap before the stops | Undercuts that worked | Overcuts that worked |
| --- | ---: | ---: |
| under 1 s | 78% of 97 | 27% of 162 |
| 1 to 2 s | 50% of 221 | 16% of 245 |
| 2 to 3 s | 34% of 251 | 8% of 221 |
| 3 to 5 s | 18% of 534 | 3% of 375 |
| 5 to 8 s | 7% of 688 | 4% of 491 |

## How good are the estimates?

Each season is forecast from earlier seasons only. 2021-2024 were used to choose the models. 2025 was scored once, after
the choice was committed (`88b2cf1`). The simple rule uses the gap alone. Lower log loss is better.

| | Undercut 2024 | Undercut 2025 | Overcut 2024 | Overcut 2025 |
| --- | ---: | ---: | ---: | ---: |
| Attempts | 371 | 247 | 292 | 196 |
| Worked | 27% | 22% | 7% | 6% |
| Log loss, estimate | 0.438 | 0.454 | 0.236 | 0.196 |
| Log loss, simple rule | 0.457 | 0.469 | same model | same model |
| Log loss, constant chance | 0.585 | 0.531 | 0.263 | 0.226 |
| Right at a 50% cut | 81% | 79% | 93% | 94% |
| Right when always saying "no" | 73% | 78% | 93% | 94% |
| Right when it says 50% or more | 73% of 59 | 54% of 28 | never says it | never says it |

- **Undercut: the gap does most of the work.** Pace, tyres and traffic add a little: 0.018 in 2024 (95% interval -0.006 to
  0.043) and 0.015 in 2025 (-0.011 to 0.040). Neither season proves the gain. In 2025 the interval against a
  constant chance also touches zero (0.077, -0.009 to 0.139).
- **Overcut: only the gap is used.** Nothing richer beat it on 2021-2024. It ranks pairs, but it never says "yes".
- Read the numbers as chances, not as yes or no. The stated chances roughly match what happened; see `table` in `results-*.json`.
- The scores that also count attempts disturbed by a safety car or rain are under `all` in the same files. They are close.

## Limits

- Teams choose when to try. The estimates are measured on real attempts, not on stops that nobody would make.
- The rival is assumed to stop within five laps. The later it answers, the better the undercut works: with a gap under 3 s,
  37% when it answers on the next lap and 73% when it waits five laps. This delay is not known in advance, so it is not an input.
- No estimate is given on wet tyres, under a safety car or red flag, on tyres younger than 5 laps, in the last 15 laps, or
  for a pair unlike any real attempt.
- Slow stops and the choice of new tyres are not known in advance. They are part of the uncertainty.
- About ten models and input sets were compared on 2021-2024, so the 2024 scores are slightly optimistic.
- 2026 is never read: `load` refuses it.

## Run

`laps.parquet` is the lap table of `research/beat-baseline/` with pit-lane visits without a tyre change removed. That fix is
separate work, not yet on `main`. Use the Python packages of `research/beat-baseline/requirements.txt`.

```sh
python pairs.py laps.parquet events.parquet                    # real attempts and their outcome
python test_no_future.py laps.parquet                          # inputs do not change when the future is removed
python score.py events.parquet laps.parquet 2025 results-2025.json
python export.py events.parquet laps.parquet OUT_DIR           # files for the race page
```

The export has one record per race: `round`, `pit_loss` (tenths of a second, measured over the whole race, `null` when
fewer than five clean stops), `fields` and `rows`. Chances are in thousandths, seconds in tenths. `low` and `high` should
hold the result eight times in ten: they did so 77% of the time in 2024 and 83% in 2025 for undercuts, 80% and 85% for overcuts.
