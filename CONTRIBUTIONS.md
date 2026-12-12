# Upstream contributions

What this project intends to give back to the open source projects it builds on, and where each
piece stands. Nothing here is published until a person publishes it: an entry reaches
`published` only when its link points at a real issue or pull request.

Status values: `idea`, `draft-ready`, `published`, `answered`, `closed`.

| id | upstream | what | status | link | next action | last change |
|---|---|---|---|---|---|---|
| C1 | wger-project/mcp-server | Document in `log_set` that wger's weight field is non-negative and has no meaning of its own, and what that implies for assisted, bodyweight and added loads | idea | | Draft a `docs` pull request against the `log_set` docstring | 2026-11-04 |
| C2 | wger-project/mcp-server | Optional `load_kind` on `log_set` and a `WGER_ASSISTED_EXERCISE_IDS` setting, so an assisted exercise cannot be logged as added load | idea | | Open a short issue first, with the prototype in a fork as evidence; independent precedent: openGym models assistance per exercise, weight meaning the help | 2026-11-04 |
| C3 | wger catalog | Correct exercise data that contradicts itself: category and muscle of "Side Lateral Raise (Cable)", the equipment field of "Assisted Pull-Up", and the name versus description of "High-Cable Lateral Raise" | idea | | Find out how catalog corrections are submitted and reviewed | 2026-11-04 |
| C4 | wger-project/wger | Review the cardio logging request (#2510) against real swim logs: a set needs distance and time together, and the second value slot only takes load or speed ([draft](contributions/C4-cardio-swim-time.md)) | published | [wger#2510](https://github.com/wger-project/wger/issues/2510) | Wait for a maintainer reply; P8 stays blocked until then | 2026-12-09 |
| C5 | wger-project/wger | Represent assisted load in the core, once there is use evidence from C2 | idea | | Wait for use evidence; open an issue before any code | 2026-11-04 |
| C6 | wger-project/mcp-server | Analytics sums weights without their unit, so lb logs are reported as kg and mixed logs mix units ([draft](contributions/C6-analytics-weight-units.md)) | draft-ready | | A person publishes the issue | 2026-11-26 |
| C7 | wger-project/wger | Let users record the equipment they have available, so clients can filter exercises instead of asking every time ([draft](contributions/C7-user-equipment.md)) | awaiting evidence | | Use the local profile in real program designs, fill in the evidence, then decide whether to publish | 2026-12-04 |

## Rules

- Issue before code in a core project.
- One small branch per topic in a fork.
- No blocking rule is proposed without evidence from real use, false positives included.
- The agent drafts; a person publishes.
