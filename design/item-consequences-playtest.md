# Item consequences playtest

This slice has 47 active items, including 35 defaults. Guardian Angel, Mass Discombobulator, Loan Shark, Show of Hands, Booby Trap, Revolver and Proposal Ring are now available from the start. Cold Shower, Shortlist Stamp, Round-robin Bell and the old Hot Potato effect are benched. Majority Charter, Letter of Introduction, Cold Feet and Coalition Contract remain benched. Optional items only enter later runs after unlocking and can be disabled. Offers use Common 40%, Uncommon 30%, Epic 20% and Legendary 10%, excluding unavailable tiers. Rerolls stay in the same tier.

Each night starts with one three-item offer before player actions. Room entry never grants an item. Deep Pockets upgrades your next nightly offer to take all three; Loan Shark debt skips your next two nightly offers. Choice does not advance time.

## New toys

| Item | Tier | Effect | Unlock |
| --- | --- | --- | --- |
| Straw Poll | Epic | Reveal an ordinary nonbinding ballot from everyone, then resume discussion. Real vote effects remain armed. | Default |
| Compulsory Attendance | Epic | The next actual vote requires an eligible voter to choose another living person. | Default |
| Can of Laughter | Common | Make somebody burst out laughing. Their feelings and everyone else's interpretation remain their own. | Give a banana after surviving a vote in that run |
| Golden Handshake | Epic | Receive a random eligible Legendary without debt. | Accept a Loan Shark offer |
| Backwards Crown | Legendary | The living nominee with the fewest weighted votes, including zero, is executed. A tie executes nobody. | Survive an actual vote where every other eligible voter votes for you, with at least two other eligible voters |
| Borrowed Time | Legendary | Your next lethal night attack leaves the victim alive through the morning discussion. Their injured body dies at the end of the following night. | Use Tea Service and Bottled Thunder during the same night |
| Pocket Dimension | Legendary | Remove one unused item from your inventory and bank it. Winning delivers it in your next eligible run; losing forfeits it. | Win holding three unused item types |
| Deepfake | Epic | Write a scene. A compiler turns it into a still-photograph description, presented the next morning without changing actual history. | Caught in 4K: a genuine Camera photographs you and a future victim together, you kill them later that night, and survive the next actual vote |

Loan Shark now offers up to three enabled, unlocked, unheld Legendaries from your frozen run pool. Accepting adds a debt of two nightly rewards. Declining consumes Loan Shark without debt. Its rerolls share your run's reroll balance. Golden Handshake uses the same eligibility boundary. Neither can bypass disabled or locked items.

Pocket Dimension has one bank slot. Disabled rewards stay banked until an eligible future run; they are not silently lost. Delivery is recorded once even if saving or retrying fails. The bank cannot duplicate items or unlock content. Banking and delivery errors use the existing profile retry flow.

## Revised night tools

- Dowsing Rod locates a chosen guest's actual current location while you are outside. It records the time, rather than exposing their whole night.
- Tin-can Chime and Banana Peel are placed in your current room during the night. Existing occupants do not trigger them. A later entry does; unused placements persist.
- Chime entrants discover the rig, while actual nearby listeners hear directional noise. A Peel causes a real slip and departure, with memories of those events.
- Long Stick is optional. Personally triggering your own Chime, Peel or Booby Trap unlocks it.
- Watch This Drive is now Hold My Beer. Its marked-kill extra basic attack is unchanged.
- Show of Hands and Spare Paper are Uncommon. Divine Revelation, Hold My Beer, Listening Glass and (Un)Lucky Coin are Common. Stay of Execution and Love Potion are Epic. False Moustache unlocks by using Throw Voice as your still-living former body after Soul Transfusion.

Borrowed Time's victim remembers a pleasant shared encounter and mild warmth. Witnesses retain what they actually saw. Guardian prevents the original attack normally. The delayed injury stays with the body through a swap; another real death ends the pending injury. Actual kill credit occurs when death occurs.

Spin the Dagger visibly spins towards one living person, who silently picks it up and stabs themselves. The player is a possible target. These are public events, separate from spoken dialogue. Guardian interventions now produce a visible blinding flash. If Guardian prevents the dagger's death, the dagger disappears and there is no stab wound. During the night, the flash is remembered only by actual local witnesses. Stay of Execution does not produce this supernatural effect.

Public actions now enter NPC context at their actual position between spoken lines. They use plain `<action>...</action>` records without round, source or ordering attributes. An NPC's own actual speech uses the assistant role; other speakers and actions use the user role. Actions are not duplicated in the opening memory snapshot or presented as examples of the NPC's own speech. The selector receives the same chronological public history. Private memories and current conditions remain in the opening context. Past names and authorship stay captured through body swaps; memory wipes remove old recalled history without changing your transcript.

## Try these combinations

1. Arm Spare Paper, Compulsory Attendance or Backwards Crown, then use Straw Poll. The rehearsal must not spend the real vote effects or satisfy actual-vote challenges.
2. Use Loan Shark during discussion and during a night step. Accept, reroll or decline. The night should continue only when the choice is finished.
3. Bank a spare item, win, return to the menu in the same window and begin another run. Check delivery once. Repeat with a loss and with the banked optional item disabled.
4. Use Borrowed Time with a witnessed attack, then compare the victim's account with the witness's. Try an earlier execution, Guardian and a body exchange before the deadline.
5. Write a Deepfake, including a scene involving a dead person or a false accusation. Check next-morning evidence and distinguish it from genuine Camera history.
6. Place your own Chime or Peel, leave and come back. Compare your experience with somebody in a nearby room.

The automated checks mock models and media. They test state, routing, persistence, retries and layout. Natural character behavior and the photograph compiler's interpretation still require live playtesting.

New sprites and their exact generation prompts are recorded in [item-consequences-artwork.json](item-consequences-artwork.json). They were generated with the built-in image tool and retain transparency.
