# Joint log loss plus timing-distance feedback

Owner: `/root/loss_blend`. This is one experimental arm, not a replacement for the reference forest.

The hypothesis is that retaining the full-outcome log-loss signal while adding timing-distance feedback can improve where the forecast places probability. It may instead spread probability, worsen exact timing, or leave warnings unchanged. No advantage is assumed.

The training objective is the authoritative joint log loss plus exactly **1.0** times the authoritative distance loss. This coefficient is fixed before fitting. The loss modules are composed rather than reimplemented. There is no normalization by the observed size of the log-loss term and no coefficient search.

The distance component assesses no further entry separately from the conditional distribution of event timing. Its ordered term is zero on a one-region grid. Padding regions do not affect either component. The observed target remains unchanged.

The arm must use the shared direct-probability model, data, preprocessing, seeds, epochs, batch schedule and optimizer. The ordinary log-loss direct model is its matched control. The reference forest remains an external comparator. The warning cutoff stays 23%; it does not train this arm.

Fitting is blocked until the shared protocol and source checks pass independent review and the coordinating agent explicitly authorizes execution. Protected 2026 outcomes remain closed. Saved models and race forecasts must precede validation outcome reads. Completed artifacts are verified and reused, never silently refitted.
