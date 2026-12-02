# Event-balanced training weights

Owner: `/root/event_weights`. Condition: `EVENT_WEIGHT_LOG`.

The control is the shared `DIRECT_LOG` model. This condition changes only training weights. It retains the same inputs, head, probability floor, loss, initialization, optimizer, minibatch order, number of epochs and natural validation population.

## Hypothesis

A single physical stop contributes targets at several earlier checkpoints. Giving every known event group the same total training weight may change how much repeated views influence learning. The registered experiment tests whether that improves later-race predictions. No improvement is assumed.

For training checkpoints with resolved exact next-stop or known no-further-stop outcomes:

- Observed events group by the saved next-event identity.
- No-further-stop checkpoints group by `(race, driver, terminal-no-event)`.
- Unknown and bounded/ambiguous training targets remain excluded under the common registration.

With `N` known training checkpoints, `G` groups and `n_g` checkpoints in group `g`, each member receives `w_i = N / (G * n_g)`. Thus all weights average one, sum to `N`, and every group's total weight is `N/G`. Counts are computed on the resolved training population only, not validation or all cached outcomes.

The shared trainer must use `sum(w_i * loss_i) / batch_count`, with the registered L2 penalty separately added. It must not renormalize weights within each minibatch. Event identities are used only for these training weights and retrospective evaluation; they are never network inputs.

## Interpretation limits

Conditional timing-region expansion is a legitimate likelihood construction. Repeated views are not proof of an implementation defect. Event-balanced weighting changes the population emphasis and may damage probability estimates on ordinary checkpoints. A gain in detected events alone cannot establish better full timing probabilities.

Judge against the same-seed `DIRECT_LOG` forecasts on identical later-race keys. Preserve per-seed and per-season differences, full log loss, Brier and ordered timing scores, probability reliability, known near-stop event detection and false-warning accounting. Keep the frozen 23% diagnostic. Do not search a new threshold or promote this condition automatically.

## Engine verification

The shared NumPy engine uses the registered 24–32–129 architecture, Glorot-uniform hidden initialization, zero output residuals, and head-specific fixed offsets that produce the same initial distribution. The event-weight condition uses the direct head. The canonical floor applies only to valid event/none outcomes; padding remains zero.

Seven shared engine tests passed, including finite-difference checks for both distribution heads and all network parameters, K=1/2/87/128 grids, exact initialization pairing, masked logits, extreme logits and the first Adam update. No real fit is authorized by this note. Execution awaits the independent prefit gate.
