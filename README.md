# 3 pounds · training

> **Work in progress.** This is not medical advice. It is not a substitute for a physician.
> See a doctor before starting a training program, especially if you have a medical condition.

An MCP server that gives an AI client a deterministic, evidence-checked way to start and review a
training program. It is meant to sit next to [wger](https://github.com/wger-project/wger)'s MCP
server, which holds the data. Licensed AGPL-3.0-or-later.

## What it does

The reasoning happens in your MCP client. This server never calls a language model and holds no
model keys. It exposes:

- `screen_readiness`: applies the outcome of the official [PAR-Q+](https://www.eparmedx.com) from
  the question numbers you answered yes to. A yes to question 2 or 7 stops the design and
  recommends a physician. The server never reproduces the questionnaire; you complete it on the
  official site.
- `assess_decision_basis`: checks whether the variables that justified a program's methodology
  still hold. If one moved beyond its tolerance, only a full redesign is allowed, never a patch.
- `reevaluate_body_composition`: decides the next step after body-composition scans in a fixed
  order (verify the scan, loss rate, fat that did not fall, protein, strength, methodology last).
  Nutrition findings are handed off, never prescribed.
- `design_gate`: issues a token tied to the decision basis of the one-screen design you approved.
  It binds the program to that basis; it does not prove the approval by itself, which the
  `nuevo-programa` prompt asks for.
- `validate_program`: decides whether a program may be written to wger and lists every violation.
  It blocks only on safety (a current, cleared PAR-Q+), a complete and still valid decision basis
  with its design-gate token, wger's own limits, and coherence: training days, unit, equipment,
  a progression wger can express, rests that fit the session, verified citations, a re-entry week
  after 14+ days off, and no nutrition. Evidence-based checks only warn, each with its firmness:
  weekly sets per major muscle group, sessions per week, a heavy multi-joint lift for strength,
  sets per exercise, estimated session time, deload cadence and type, increments above 10%, short
  rests on multi-joint lifts, exercises wger lists without equipment, missing progressions, a
  weight progression with no starting load, and a weight progression on a bodyweight exercise
  with no added load.
- `check_decision_citations`: rejects a decision that cites nothing or cites a source that is not
  in the evidence registry, and flags sources that conflict or do not apply to the person.
- `read_profile` and `save_profile`: keep your training profile (preferences, schedule, health
  conditions, and a `## Equipment` list of wger equipment names) in a private Markdown file on
  your machine, `~/.config/three-pounds/profile.md` or the path in `THREEPOUNDS_PROFILE`, so the
  coach does not ask again what it already knows. It is never sent anywhere else; saving writes
  the whole file atomically, readable only by you.
- `off_program_exercises`: given a date's routine day and that date's logs from wger, lists the
  exercises done outside the program, so the coach can tell you when it reports how a day went,
  after you log a session and in the weekly review.
- Prompts `nuevo-programa` and `revisar-semana`, which open with the medical notice and walk the
  client through these tools. `nuevo-programa` reads your profile first and asks only what it
  does not say; it saves what changed only if you agree.

## Strength trend from workout logs

`strength_trend_from_logs` turns logged sets into the `strength_trend` that the reevaluation
accepts. It estimates a 1RM per set (load x (1 + (reps + RIR)/30)) from sets with RIR and at most
10 reps, keeps the best per exercise per session, skips deload sets, and needs at least 6 sessions
over at least 4 weeks per exercise. Each exercise is compared only with itself; pounds are
converted to kilograms. The flat band is the person's own typical error (Hopkins 2000), taken from
the residuals of the fit. With too little data it returns no trend and lists what is missing. The
formula, the rep cutoff, the window and the deload rule are labeled inference in the evidence
registry (`strength-trend-from-logs`), not published guidelines.

## Reevaluate from wger

`scripts/reevaluate_from_wger.py` is read-only: it sends only GET requests (a guard refuses any
other method) and never writes to wger. It builds the scans from the "Body weight" and "Masa libre
de grasa" measurements that `import_scans.py` writes, takes the strength trend from the workout
logs, runs the reevaluation tree and prints a JSON report. Days missing either value are skipped
and listed.

```
uv run python scripts/reevaluate_from_wger.py --env ACCOUNT.env --standardized
```

wger does not record scan conditions, so pass `--standardized` only when every scan was taken under
the same ones; without it the tree answers `rescan_standardized`. `--lean-tolerance-kg` and
`--protein-g-per-kg-ffm` are passed through; the tree reports what is missing otherwise.

It reports only when a scan is newer than the last one evaluated. That date (nothing else) is kept
in `~/.local/state/three-pounds/last-reevaluation.json` (`--state PATH` to change it), written with
mode 0600 only after a successful evaluation. `--force` evaluates anyway.

## Safety: a single layer

Safety here is one layer: the screening above and the method. There is no second check in wger
itself, and none exists until wger accepts one upstream. The only path that writes a routine is
`scripts/write_program.py`, which runs `validate_program` first and writes nothing when it reports
a violation; keep the wger MCP server's routine-writing tools off so the client cannot go around
it. Each run prints the account it writes to as `USER@HOST`, and `--apply` writes only when
`--target` repeats that account, so the wrong account file refuses instead of writing. The AGPL "no warranty" clause protects the author, not someone who hosts
this service for other people.

## Supported clients

Built for Claude Code and Claude Desktop, which can run a local stdio server. End-to-end testing
in those clients is still pending. The claude.ai website needs a remote server, and this project
has none yet. No promise is made for other clients.

## Run

```
uv run threepounds-training
```

This starts the server over stdio.

## Contributing

Never put personal data in this repository. A CI check blocks a configured list of names and
terms.
