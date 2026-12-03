# R1 addendum: result and the owner's decision

Added 2026-12-03, after the R1 look. The pre-registration (`PREREG_fd_wp_refit_r1.md`) is unchanged; the gate
pins its sha256, so anything after the look goes here.

## The look

`refit_gate run` ran once, from commit `49fafaed` (clean), 2026-12-03 04:52-06:44 UTC, and wrote
`fd_wp_refit_r1.gate.json` (`status: complete`, exit 3 because one model did not pass).

| model | holdout | R1 - A Brier (97.5% upper) | R1 - A cal_err (97.5% upper) | result |
|---|---|---|---|---|
| fd | 14,816 plays, 511 games | +0.000142 (+0.000187) | -0.000081 (+0.00272) | **pass** |
| WP | 78,042 plays, 541 games | +0.000357 (+0.000985) | +0.000827 (+0.00497) | **fail** (Brier upper above 0.0005) |

- fd R1: `fd_model.ubj` sha256 `a14f3e1e71fbed464efa2eb49c3ba1cddaa4591266f14ba956ac903a2c9f0052`, 167,257 training rows.
  It passed although the holdout is in the shipped booster's training data (disclosure 1).
- WP R1: `wp_model.ubj` sha256 `912dacb9d8c106faac271d600c42d8dc08014561599ee3ed0fc7b66c4b9de21c`, 936,740 training rows.
  Its Brier was worse by 0.00036 with an upper limit of 0.00098; calibration stayed inside its margin.

## The owner's decision (2026-12-03)

Section 5 sends a split result to the owner and ships nothing on its own. The owner chose: **"Ship fd + register
WP R2"**.

- **fd:** the R1 refit ships as fit, to `nfl_model_artifacts`, with sdv-py repointed to it.
- **WP:** the shipped booster (`56444fc0…`) stays for now. The already-fit R1 candidate (`912dacb9…`, no refit) is
  scored against it once more on the 2026 regular season, the only season neither has seen, under a new
  pre-registration (`PREREG_wp_refit_r2.md`) with the same margins. If it passes it ships the same way; if it
  fails the shipped WP stays.
