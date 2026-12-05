# C7 draft issue: let users record the equipment they have

Target: wger-project/wger, as an issue. Status: awaiting evidence. Publish only after the local
profile (`read_profile` / `save_profile`) has been used for real program designs and the
"Evidence" section below holds what that use showed, including where a plain text file was
enough. A person publishes it.

---

**Title:** Let users record the equipment they have available

**What happens**

wger knows the equipment each exercise needs (`/api/v2/equipment/`, `exercise.equipment`), but
not the equipment a user has. `/api/v2/userprofile/` has no field for it, nor for training
preferences. A client that builds or checks routines (a coach, an MCP client, the routine
builder itself) has to ask the user every time, or keep that list outside wger.

**Example (synthetic)**

A trainee trains at home with dumbbells, a bench and a pull-up bar. Every routine suggestion that
uses a barbell or a cable machine has to be caught by hand. With the list in wger, a client could
filter exercises by `equipment ⊆ available` before suggesting them.

**Evidence**

To fill in after real use: how many program designs read the list, how often it changed, and
which exercises it filtered out. If the list turns out not to need structure, say so and do not
publish.

**Proposal, for discussion**

- An optional many-to-many `available_equipment` on the user profile, exposed in the API.
- Gaps found along the way: wger has no equipment entry for machines, so machine exercises come
  with no equipment and cannot be filtered; a "Machine" equipment entry may be a separate issue.
