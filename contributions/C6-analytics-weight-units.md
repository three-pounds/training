# C6 draft issue: analytics mixes kg and lb

Target: wger-project/mcp-server, as an issue. Status: draft-ready. A person publishes it.

---

**Title:** Analytics sums weights without their unit, so lb logs are reported as kg

**What happens**

The analytics tools read each workout log's `weight` and never its `weight_unit`. `_accumulate`
in `src/wger_mcp/tools/analytics.py` adds `reps * weight` to a field called `volume_kg`, and
`personal_records` ranks raw weights through `_epley`. `log_set` accepts lb and defaults to the
trainee's profile unit, so lb logs are a normal case, not an edge case.

**Example (synthetic)**

- A trainee logs 3 sets of 10 at 100 lb. `exercise_history` reports `volume_kg: 3000`; the real
  volume is about 1361 kg.
- The same trainee has an older 100 kg set and a newer 225 lb set of the same exercise.
  `personal_records` reports 225 as the max weight, although 225 lb is about 102 kg; mixed logs
  also mix inside `volume_trend` and `compare_periods` buckets.

**Affected tools**

`weekly_summary`, `exercise_history`, `volume_trend`, `compare_periods` (through `_accumulate`)
and `personal_records` (raw weight into `max_weight`, `best_est_1rm`, `max_reps`).

**Proposal, for discussion**

Normalize each entry to one unit before aggregating, using the log's `weight_unit` (wger ids:
1 kg, 2 lb), and say in the output which unit the numbers are in. Two options:

1. Always report kg, converting lb entries (keeps the `volume_kg` name honest).
2. Report in the trainee's profile unit, renaming the field to `volume` plus a `weight_unit` key.

Option 2 reads naturally for lb users; option 1 changes less. Happy to send a PR for whichever
the maintainers prefer, with tests for lb-only and mixed logs.

**Checked before filing:** no open or closed issue or PR mentions analytics units (searched
`volume`, `weight_unit`, `unit`); the behavior is on `master` as of 2026-11-26.
