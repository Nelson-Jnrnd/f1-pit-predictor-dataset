# Frozen inputs and guarded targets

The completed feature cache covers all 133 admitted pre-2026 races. Its 137,821 eligible checkpoint vectors were checked, value for value as float32, against the archived H1_PERCENT design at future offset zero. Validation covers 130,836 original attempts and 122,816 eligible forecasts across 115 races. Maximum K is 87, within the registered 128-slot bound. This check opened no target payloads.

`DATA_CHECKS.json` records the validation and source identities. The runtime cache is `/workspace/scratch/ec8a6744a06b/loss-comparison-data`. Its feature-builder-source.py preserves the exact source that created the sealed cache. Later changes to data.py added target-reader safeguards and saved outcome fields; the completed feature cache was preserved. Its source hash and the current reader hash are deliberately separate. Preserve both in the evidence package.

## Data interface

`load_features(cache, races)` concatenates races in the supplied order. Within each race, rows retain the original canonical checkpoint order. `key[:,2]` stores the completed lap as a string, so consumers must convert it to an integer for chronological diagnostics. Feature arrays contain no targets or event ids.

| Array | Meaning |
| --- | --- |
| x | Finite float32 feature matrix, 24 columns |
| K, L, N | Valid timing-region count, completed lap, scheduled laps |
| key | Original race, driver and completed-lap key |
| observation_ref, episode_ref, initialization_ref | Original source identity bindings |
| compound, age | Diagnostic context; missing age is NaN |

Every row in `load_labels(...)` aligns with the same race's feature row. `index`, `key` and `observation_ref` make this binding explicit. Targets are read only through this accessor, which verifies the global all-133 feature seal first and appends an actual-read ledger before accessing targets. `TRAIN` requires a race strictly before the registered fold's first validation race date. `VALIDATE` additionally requires the race seal with all registered six arms and three seeds, matching feature hash, and matching forecast or failure file hashes.

| Label array | Meaning |
| --- | --- |
| j | Event region 0..K-1; -1 known no event; -2 unknown; -3 bounded region set |
| exact, known | Exact/no-event membership; known membership including bounded sets |
| y3 | Saved target interpreted for first min(3,K) regions: 0/1, or -1 unknown |
| in_lap | Actual saved outcome.in_lap; -1 unavailable. Never infer it from an open timing region |
| event_ref, group | Saved event identity and training-only weighting group |
| a, b | Bounded region endpoints where present; -1 otherwise |
| kind | Original target status |

Model training uses exact/no-event rows only; map j=-1 to global none index128. Unknowns must remain visible and cannot become negative examples. Bounded outcomes are retained for honest accounting, without silently adding interval training. Before any fit, the root coordinator must complete the independent source-review gate.

## Checks and preservation

`python research/loss-comparison/tests_data.py` passes ten constructed access-control fixtures. These include missing/incomplete global builds, changed seals, invalid feature binding, incomplete/duplicate/unregistered combinations, tampered forecasts/failures, wrong cutoffs and current validation race used as training. Failed guards do not call the target archive reader.

An initial feature-only build stopped after encountering extra provider/calendar fields in later manifests. All 133 core date/path/season/round/session identities matched. The check was corrected to compare that fixed core while retaining full manifest-hash verification. The incomplete cache and exact source were preserved as loss-comparison-data-incomplete-v1. A completed earlier feature-only cache and exact source are preserved as loss-comparison-data-feature-v2. No targets or fitted models were created during these builds. No completed work was deleted or overwritten.
