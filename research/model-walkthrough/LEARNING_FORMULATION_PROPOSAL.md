# Learning formulation proposal, 2 December 2026

Status: reviewed proposal for discussion; no experiments or fit budget approved. Independent scoped review: https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset/pull/69#issuecomment-7339345859

Read the intermediate thesis report section3.6 (printedpage41/PDF57) and defence slides22–26, including formula images. The concern is evaluating probability evolution and timing distance across races. It does not demonstrate that conditional binary likelihood training is intrinsically wrong. The current H1 reference already constructs a full next-event timing distribution, unlike the thesis's original flat next-lap classifier.

Proposed hypotheses:

1. Matched comparison of conditional versus directly normalized next-stop timing-distribution learning, with explicit no-event probability and learner/end-treatment controls.
2. Prioritized hypothesis: train with full-distribution log loss plus an ordered timing-distance term, versus the same learner with ordinary loss. Keep no-event separate from imaginary late timing and retain the open final region. Existing RPS reporting does not train the forest.
3. Later diagnostic: event-balanced training weights versus checkpoint emphasis, retaining no-event cases and assessing possible probability distortion.

Keep the exact saved forest and 23% warning comparator. Preserve canonical target, legal inputs, full probability output, unknowns, chronology and protected2026 boundaries. Any implementation needs a fresh bounded protocol and fit/candidate budget after the user chooses the tests. A single predicted lap or reinforcement-learning strategy optimizer is not the proposed first step. No model promotion or output-semantic change is approved.

The full private report and source-evidence package accompany the conversation deliverable. The defence reward/cost formula has a sign/orientation ambiguity and missing edge-case definitions; do not silently implement it unchanged.
