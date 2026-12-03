# Completed learning-loss comparison

All 108 registered fits completed successfully across six chronological pre-2026 folds. Independent source and result reviews passed. No model, cutoff or viewer adoption changed.

The controlled experiment gives no convincing reason to change the full timing prediction problem. The combined loss is almost neutral against the usual-loss control. Pure timing-distance training performs worse, including on its own distance score. Equal stop weighting detects more distinct stops while worsening ordinary timing probabilities and false-warning burden. Direct versus conditional output remains inconclusive under this fixed setup.

| Condition | Mean full timing log loss, lower better |
| --- | ---: |
| Saved H1_PERCENT research forest | 2.161464 |
| New DIRECT_LOG control | 2.192887 |
| BRIER | 2.215108 |
| DISTANCE | 2.301592 |
| BLEND | 2.192248 |
| CONDITIONAL_LOG | 2.196445 |
| EVENT_WEIGHT_LOG | 2.316499 |

New-condition numbers average scores from three separately evaluated seeds, never an ensemble. H1 is its one saved historical research run. A comparison against H1 also changes learner, capacity and final no-stop treatment; this is not an arbitrary forest split-loss comparison. Fixed training settings do not establish each loss's best attainable performance.

The 130,836 attempted checkpoints comprise 122,816 eligible forecasts and 8,020 indeterminate attempts without forecasts. Timing scores use 93,650 known outcomes; 29,166 forecasted outcomes remain unknown. All model runs use identical keys. The warning cutoff stays at 23%, summing the first min(3,K) timing regions with the registered final-open-region exception. Warning correctness and distinct-stop detection have separate denominators.

The recommendations are to retain the usual loss as the experimental control, consider a separately registered optimisation/capacity diagnostic, and evaluate warning policies at equal false-warning burden before choosing one for higher detection. No further fit budget or adoption follows from this report.

## Deliverables and evidence

The owner received the nine-slide visual walkthrough, full report, source note and persistent evidence index in the task conversation. These private retrieval links are deliberately excluded from this public source summary.

- Report: F1_Learning_Loss_Comparison_Report.md
- Source and retrieval note: F1_Learning_Loss_Comparison_Source_Note.md
- Evidence index: F1_Loss_Comparison_Evidence_Index.json
- [Independent prefit review](https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset/pull/71#issuecomment-7372387371)
- [Independent result review](https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset/pull/71#issuecomment-7373221581)

Models, full forecasts, scores, input/known-outcome caches, seals and read ledgers are preserved privately in six per-year archives and Core evidence. The private Review evidence archive retains detailed hypothesis interpretations and audit outputs at their original research/loss-comparison paths. Audit source and public passing review records remain under reviews/.

Fitted source: commit70db7bc87a74f4bc33e7cf9fde17f85ef9632f3b, tree90fa12e3664bba9a3119a8d3f3a87ec5ac1553bc. Canonical SUMMARY SHA256: 6f7cef392ad6de6645a9c90b593c6e597859b0cef8e15a500f8f7d7d7dcf7bdf. The native nine-slide presentation was reviewed at sequence5. No protected2026 outcome read, threshold search, Replay Explorer change, merge or deployment.
