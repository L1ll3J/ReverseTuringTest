# Reactive night and catalogue playtest

This slice adds eight usable items, bringing the catalogue to 33 items with 21 available by default. New unlocks enter the next run's frozen pool. Optional unlocked items can be excluded from the Items tab. Draft rarity remains green 40%, blue 30%, purple 20%, gold 10%, normalized when a tier has no eligible items. Held item types are excluded from offers.

## New items

| Item | Tier and availability | Actual effect | Unlock route |
| --- | --- | --- | --- |
| Blood Capsule | Purple, default | One living body visibly appears bloodstained for the discussion. The stain clears before the next night; observations remain in memory. It supplies a visible condition, not proof of murder. | Available initially. |
| Spite Powder | Purple, default | One suspect feels consuming resentment towards a chosen other person for the discussion. The newest emotional dose supersedes active Love Potion or Spite. Completed feelings remain personal experiences; imposed Spite does not invent a prior love episode or a later Love hangover. | Available initially. |
| Majority Charter | Purple, default | The next actual execution requires strictly more than half the eligible voting weight, including extra ballot copies and excluding blocked ballots. A plurality below that threshold causes no execution. | Available initially. |
| Red Glove | Blue, optional | A suspect physically punches another living person in front of the group. It causes no death, stun or Guardian consumption. The actor remembers the impulse and the recipient remembers the punch. | Use Mail-in Ballot to cast another person's ballot for your current body, then survive that vote. |
| Cupid's Dare | Blue, optional | A suspect abruptly kisses another living person in public. Both retain the experience; affection, embarrassment and later choices remain their own. | Use Love Potion and Soul Transfusion in one run. |
| Letter of Introduction | Green, optional | Introduce two other suspects. Each gains a mild lasting warm disposition towards the other. | Give bananas to two distinct minds in one run. Repeated gifts to one recipient do not qualify. |
| Cold Feet | Blue, optional | A suspect cannot cast a ballot at the next actual vote. Their voting weight is zero and they remain a legal nominee. It overrides a reserved Mail-in Ballot for that voter. | Survive an actual vote after voluntarily abstaining. |
| Coalition Contract | Blue, optional | Your next ballot and extra copies follow a chosen suspect's actual final ballot, including a Mail-in Ballot. If that ballot targets you, your own ballot becomes abstention. If the subject dies before the vote, you vote normally. | Survive a vote in which your Spare Paper copies counted. |

All eight items are single use. Invalid targets do not consume them. The paired controls choose distinct living people; Letter of Introduction requires two suspects other than the player. Presidential Decree preserves the new effects that wait for an actual vote. Captured social-event names and experiencing minds remain tied to the original observation across later body swaps.

## Night behaviour

Before the night starts, each NPC chooses ranked room preferences from their own context. Room Reservation takes priority, rooms retain capacity two, and spoken dialogue plans do not silently become bookings. A failed planning or reaction request exposes the existing retry flow; it does not invent a successful choice.

NPCs react to actual arrivals, encounters, attacks, corpse discoveries, heard sounds and reports delivered to them. Their requests contain their private knowledge and bounded local situation. Events outside their perception do not become personal eyewitness evidence. Photographs retain the actual moment and visible scene; they do not certify an all-night alibi.

After an observation, a character can stay or choose a legal destination and decide whether to share an actually acquired account. Movement takes two clock minutes, with at most two ordinary moves per mind per night. Corpse discovery requires departure, with an emergency exit available when the normal movement budget is exhausted. Moving characters are absent from their old room until arrival. Other people learn departures, arrivals and reports only where those events are perceived.

Reports remain hearsay for the listener. A muffled speaker cannot deliver a spoken report. Hearing a struggle, cry or explosion supplies the audible event and direction; it does not reveal a hidden attacker. Existing player action costs, Guardian checks and physical attack outcomes still apply. The night continues resolving its remaining scheduled events before the morning discussion.

## Focused playtest

1. Inspect all eight items in the Items tab, including unlock goals and optional pool toggles. Confirm the three new default purples appear in fresh-run drafts.
2. Use paired items on distinct people, including the player as a recipient where permitted. Check the public action, participants' retained experiences and later voluntary reactions.
3. Apply Love, then Spite, and repeat in reverse order. Check the newest current feeling, retained completed experiences, next-night expiry and body-swap ownership.
4. Combine Cold Feet with Mail-in Ballot, Coalition with Spare Paper, and Majority Charter with a plurality below half. Check the actual displayed ballots, execution result and unlock timing.
5. Compare arriving before and after a murder. Follow witnesses leaving, listeners receiving hearsay, camera moments, and different reactions to a discovery. Characters should explain what they perceived rather than gain knowledge from hidden world state.

## Offline visual evidence

Run `python design/capture_reactive_catalogue.py --output <directory outside checkout>`. It creates actual Qt catalogue, inventory and room-reward captures for 1280x720, 1920x1080 and 2560x1440, plus `layout-report.json`. It uses temporary profiles, fake media and deterministic night responses, with network connections blocked. The screenshots establish layout and asset rendering; live model quality and physical audio input require a separate manual playtest.
