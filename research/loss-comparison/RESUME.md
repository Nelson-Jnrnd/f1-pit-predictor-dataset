# Resume checkpoint

The execution environment became unavailable on 2 December 2026 before any real-race fitting. The independent prefit review is BLOCKED, not PASS. Do not train from this preservation snapshot until the source and tests are verified after recovery.

This commit preserves source recovered from the successful pre-outage tool payloads and exact later patches. Recovery is not fresh verification. Compare it byte-for-byte with any surviving workspace and reported source hashes. Preserve both versions if they differ. Do not repeat completed fitting; no new comparison fits had started at this interruption.

Six conditions, six chronological pre-2026 folds and three fixed seeds remain registered. Required next steps: verify recovered code, finish the independent prefit check, commit a passing review for the exact source, freeze source/data identities, then execute the 108 fits. After that validate all forecasts and obtain the independent results review before presenting findings. No protected 2026 reads, threshold changes, viewer changes, promotion, merge or deployment.

Feature cache: /workspace/scratch/ec8a6744a06b/loss-comparison-data. Source archives are identified in DATA.md and the prior F1_Stint_Yellow_65_Evidence_Index.json. Original source archives remain in the user's saved evidence; regenerate only feature-only caches if unavailable, and preserve any recovered completed cache. The exact builder snapshot/hash and current guarded reader hash are separate.

Partial methods presentation: https://chatgpt.com/space/page_ac8c598f9be0819184ba1bd4174692bf . It contains no experiment results and is not the final deliverable.

Independent review status: https://github.com/Nelson-Jnrnd/f1-pit-predictor-dataset/pull/71#issuecomment-7347723454 . The reviewer independently executed 41 constructed checks before the outage. Authors/coordinator reported 64 in total. Do not call all 64 independently verified. The persisted PREFIT_REVIEW.json deliberately says BLOCKED and prevents training.

Data reader source in the first preserved commit was independently hash-confirmed in memory against its reported final hash: ecea5afcb11f5f8fce05c2ba2e735c211f7efc5af636e99645b03f68beb0e984. Recovered runner tests and metrics were not executed after reconstruction. Model/feature/scoring archives contain no new experiment results because fitting never started.
