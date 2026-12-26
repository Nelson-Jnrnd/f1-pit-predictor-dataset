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
