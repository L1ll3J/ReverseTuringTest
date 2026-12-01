# Camera timeline contract

`NPCItemState.capture_moment` records a scheduled capture against the actual room
occupants at that instant. Pass the stable equipment owner handle, living handles,
room assignments, and `HH:MM` night-clock time. Appearance names and body IDs are
copied into the immutable result. Later movement, death, and appearance changes do
not alter it.

A living Camera holder must occupy exactly one room. A dead or unequipped holder
returns `None`; malformed times and ambiguous locations raise `ValueError` before
changing the capture cache. A failed timed capture does not consume the night.
Replaying a successful capture returns the original snapshot, even after its owner
dies. The legacy `capture_night` entry point shares that cache, preventing a second
photograph when both APIs are called.

Timed snapshots expose `captured_at` and `capture_stage="night_clock"`. The public
description includes their recorded time. Legacy snapshots retain `captured_at=None`
and `capture_stage="before_player_action"`. The image still proves only its recorded
room and visible living people at one instant; it does not imply later whereabouts.

The caller owns event scheduling and private experiences. Use the returned frozen
owner and occupant identities for those experiences at capture time. Morning
presentation publishes the cached photograph once and remains possible after the
photographer dies. A publication failure leaves the photograph available to retry.
