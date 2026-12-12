# C4 draft comment: swim logs need distance and time on the same entry

Target: wger-project/wger#2510, as a comment. Status: published on 2026-12-09, as below.

Context checked on 2026-12-06:
- #2510 is open.
- #2128 was closed by a maintainer, who prefers to derive heart rate from measurements and to add heart rate as a unit, not as a field on the log. #2563 tracks that direction.
- On 2.8.0-dev.6, a workout log has two value slots, `repetitions` + `repetitions_unit` and `weight` + `weight_unit`, plus `rest`, `rir` and `notes`.
- Repetition units include Meters, Kilometers, Miles, Minutes and Seconds.
- Weight units are kg, lb, Plates, Body Weight, km/h and mph.

---

Data point from real use. I swim as cardio alongside lifting and log both in wger.

Every swim set has a distance and, almost always, a time (e.g. 4×200 m, each 200 timed). Distance fits in `repetitions` with Meters, but the second slot only takes weight or speed units, so time ends up as km/h or in the notes. km/h is hard to read for swimming (people think in pace per 100 m), and notes can't be charted.

Small proposal: allow Minutes and Seconds as units of the second slot, like km/h today, so a set reads "200 Meters · 5 Minutes". No model change, and it fits the units direction from #2128 and #2563. If that slot must stay a load, an optional duration field would also work.

Happy to help with a PR for either.
