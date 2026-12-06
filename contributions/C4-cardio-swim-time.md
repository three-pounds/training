# C4 draft comment: swim logs need distance and time on the same entry

Target: wger-project/wger#2510, as a comment. Status: draft-ready. A person publishes it.

Context checked on 2026-12-06:
- #2510 is open.
- #2128 was closed by a maintainer, who prefers to derive heart rate from measurements and to add heart rate as a unit, not as a field on the log. #2563 tracks that direction.
- On 2.8.0-dev.6, a workout log has two value slots, `repetitions` + `repetitions_unit` and `weight` + `weight_unit`, plus `rest`, `rir` and `notes`.
- Repetition units include Meters, Kilometers, Miles, Minutes and Seconds.
- Weight units are kg, lb, Plates, Body Weight, km/h and mph.

---

Some data from real use, in case it helps scope this. I logged about a month of pool swimming in a separate tracker before moving my training to wger, and tried to map it onto the current log model.

**What the swims look like**

- Every set has a distance. Almost every set also has a time.
- About a third of the sessions are intervals, for example 4×200 m with a time for each 200.
- Several sessions mix strokes: freestyle, then backstroke, then breaststroke, plus drill and technique sets.
- None recorded heart rate.

**What maps today**

- One log per set or interval, with the distance in `repetitions` and the unit Meters.
- Rest between intervals in `rest`.
- Stroke as the exercise. The catalog only has "Swimming 50m sprints", so this means custom exercises per stroke, which is fine.

**The gap: time.** The second slot only takes weight and speed units. Today the only way to keep "200 m in 5 min" is to convert it to 2.4 km/h, or to write it in the notes. Swimmers think in pace per 100 m, so km/h is hard to read, and a note cannot be charted.

**A small option, for discussion:** allow Minutes and Seconds as units of the second slot, the way km/h already is. A swim, run or row set would then read "200 Meters · 5 Minutes". This keeps the model as it is and fits the units direction from #2128 and #2563.

If the second slot has to stay a load, a single optional duration on the log would also work. A contributor on #2128 said duration made sense either way.

Happy to help with a PR for whichever shape the maintainers prefer.
