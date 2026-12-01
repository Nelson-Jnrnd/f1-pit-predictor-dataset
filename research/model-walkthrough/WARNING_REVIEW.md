# Warning cutoff and training review

Independent scoped review PASS: https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset/pull/69#issuecomment-7315083998

Reviewer: `/root/independent_review`. The substantive report and saved calculations are private deliverables associated with the model walkthrough.

The warning cutoff is not used in forest fitting. Separating timing forecasts from warning decisions is an appropriate baseline. The current warning performance does not establish operational reliability. Recommended follow-up is to retain the frozen comparator, add distinct-warning-episode/lead-time evaluation, audit the observed near-term probability overstatement and register any later probability-correction/policy comparison separately. Neither gains from that proposed work nor the cutoff as the main bottleneck are established.

Saved 2025 judged-checkpoint estimates average 11.83% versus 8.30% observed stop-soon frequency. All ten saved probability groups overstate observed frequency. The highest-estimate group contains 745 positive windows out of 2,467 (30.20%) versus a mean predicted 36.74%, showing useful sorting information alongside the probability mismatch. These are exposed development diagnostics, not new final-test results.

Review only: no retraining, threshold search, protected 2026 outcome reads, model promotion, viewer changes, merge or deployment.
