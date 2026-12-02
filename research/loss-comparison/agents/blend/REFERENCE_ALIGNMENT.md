# Historical reference and uncertainty inspection

Preservation note reconstructed from the successfully read pre-outage note. No new verification or fitting.

Saved H1 reference is under F1_Hypothesis_H1_Evidence_59/research/hypotheses/evaluation/H1_PERCENT/{year}. complete.json files maps bind saved predictions and scores. Expected historical accounting: 130,836 attempts, 122,816 forecasts, 93,650 scored checkpoints, 115 races. Historical mean log loss: 2.1614642550615435.

Require exact checkpoint keys, observation/episode/initialization identity, target identity, region grid and realized outcome agreement. Counts alone are insufficient. Unknowns remain unknown.

pipeline/comparison.py uncertainty() supplies race CR2+t, 9,999 Webb draws with seed 5302026, and leave-one-race-out sensitivity. Average three seed losses within each checkpoint before applying it. Seeds are not independent extra checkpoints. Compare five non-DIRECT_LOG conditions against DIRECT_LOG. H1 is one frozen historical saved seed and is a descriptive external reference.

The old saved RPS places no further stop after timing bins. It differs from the new hierarchical DISTANCE score, which separates no-stop probability from ordered conditional event timing. Recompute shared scores from full forecasts.
