# Tactical night playtest

This slice replaces automatic murder on room selection with six shared time steps.
The first question for playtesting is whether planning the order of actions feels interesting.
The numbers are starting balance values, not a claim of equal weapon power.

## What actually advances

Each step is five minutes, from 19:45 to 20:15. Movement and waiting each take one step.
An attack resolves at the start of its interval; arrivals and photographs then resolve
chronologically while that action takes time. End night spends the remaining interval.
You can end without murdering anyone. A room entry resolves its trap before its item offer.
An item offer pauses decisions without advancing the world clock.

| Weapon | Action and cost | Tradeoff |
| --- | --- | --- |
| Bare Hands | One attack, 2 steps | Straightforward, no extra effect |
| Knife | Up to two attacks, 1 step each | Actual kills leave blood; cleanup costs 2 steps and does not erase witnesses |
| Pen | One attack, 2 steps | Prepare the forged note before attacking; a 10% signature backfire can implicate you |
| C4 | Plant in your room, 2 steps; later detonate, 1 step | Must spend an intervening action, can kill you too, one night cooldown; witnesses see actual planting or the blast |
| Stopwatch | One attack, 3 steps | Slower, but distorts the immediate witnesses' memory and inclines them to vouch |
| Voodoo Blade | One attack, 3 steps | Changes your body and leaves the former body behind; costs time and creates visible identity consequences |
| Dark Magic | Compel an attack, 2 steps | Requires both other people in your room; the controlled person remembers your control |
| Love | Spend time together, 2 steps | Builds affection and a real shared encounter, but supplies no innate kill |

Movement competes with attacks and cleanup. For example, moving into a room, attacking twice
with Knife and cleaning up costs five steps. Adding another move costs the sixth step.
C4 can use all six: enter, plant, leave, detonate and one other move or wait. A photograph
or another guest can arrive during those actions. Killing a photographer before capture
prevents that photograph; killing them afterwards leaves the captured image intact.

Watch This Drive grants its earned basic attack without another weapon effect. You still
need to reach the victim, so reserve movement time. Choosing End night may forfeit unused
opportunities. Items are currently used at discussion decision points; their persistent
and scheduled effects still shape the next night. This slice does not add night inventory use.

## Evidence and memory

Own arrivals, actual encounters, departures, attacks, surviving an attempt, observed cleanup,
photography and corpse discoveries become persistent experiences. A person arriving later
can discover a corpse and report it, but is never turned into a retroactive murder witness.
Cameras record visible living people and bodies at the actual capture moment. Camera owners
remember operating them. The player sees photography only when actually present.

Private experience retention does not depend on being the next speaker. Divine Revelation
is delivered and retained as a personal perception; a character may question it or choose
another concern. Unselected reply drafts remain unspoken. The memory-wipe item is the explicit
exception to ordinary retention.

Speech and vote requests use a private XML snapshot followed by committed dialogue in order.
An NPC's actual prior speech uses assistant messages; other speakers and impersonated speech
use labelled external messages. Historical names are frozen, and internal mind IDs never
enter model input. Active feelings remain in the instruction layer while active.

## What to judge

- Do the six steps produce meaningful choices without making exploration feel punished?
- Is it clear what you saw, what you missed and why somebody remembers your movements?
- Is avoiding or accepting a photograph a useful choice?
- Do Knife, C4 and the slower weapons feel different enough to choose for a particular run?
- Can a nonlethal night support an interesting item-based strategy without becoming a chore?

NPC room intentions from dialogue are not yet binding machine actions. Their arrivals still
follow the room allocator and Room Reservation. A future planning pass should resolve public
intentions, reservations and capacity together rather than silently treating speech as orders.
Live model quality, actual microphone behavior and balance need human playtesting; offline
checks cover state transitions, evidence provenance and controls.
