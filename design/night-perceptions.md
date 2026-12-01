# Night sound projection contract

`project_sound(SoundEvent(event_id, night, room, minute, kind), observers)` returns
immutable `SoundObservation` objects in supplied observer order. `kind` must be a
`SoundKind` enum: `EXPLOSION`, `STRUGGLE`, or `CRY`. `minute` is the actual event
minute within the day, rendered as HH:MM, rather than the final night clock.

Each `SoundObserver(body_id, mind_id, room, alive)` snapshots an occupant at that
instant. The adapter supplies only occupants who have arrived and are actually
present, using identities captured before any subsequent movement or soul swap.
Dead observers are filtered; absent bodies must not be supplied. Duplicate bodies
or minds and unknown rooms are rejected. The pure projector cannot independently
verify occupancy or living status.

Each result contains the original event ID, recipient body and mind IDs, event
minute, bounded direction, and a `MemoryRecord` with kind `experience` and source
`hearing`. Append that record to the captured recipient mind, using `receipt_key`
`(night, event_id, body_id, mind_id)` for persistence deduplication. Capture and
retain the result once per event: a retry must reuse its original recipients,
rather than sampling current occupants. Stable event IDs must identify identical
events. Projection is deterministic and does not itself persist or deduplicate.

The acoustic model places Attic on the top floor, Kitchen and Library on the
middle floor, and Basement and Cellar on the bottom floor. Rooms on the same
floor and rooms on adjacent floors are within ordinary hearing range. Ordinary
struggles and cries cannot cross two floors. Explosions reach every supplied
living occupant. This is a bounded acoustic abstraction, not a map of doors or
travel routes. The projector does not infer a source room from blast volume.

Narration includes the observer's own room and only relative sound direction:
nearby, above, below, or somewhere else on the same floor. It does not render a
remote source room, private IDs, attacker, victim, weapon, death, or visual facts.
Keep actual eyewitness memories separate. Emit `STRUGGLE` only for an actual
physical attack and `CRY` only when an actual cry occurred; instant nonphysical
effects do not automatically produce a scream. No model call or unverified
activity description is involved.
