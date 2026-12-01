"""Production content and human-readable unlock goals."""

from progression import ContentDefinition, UnlockRule
from items import ITEM_CATALOGUE


UNLOCK_GOALS = {
    "bare": "Available from the start.",
    "knife": "Kill your first victim.",
    "pen": "Survive a vote.",
    "c4": "Kill three victims in one run.",
    "love": "Give someone a Banana of Friendship.",
    "blackmagic": "Have two innocent suspects executed in one run.",
    "stopwatch": "Survive a vote while a living witness has seen you kill.",
    "voodoo": "Use Soul Transfusion, then kill your former body the following night.",
    "guardian_angel": "Survive using an (Un)Lucky Coin, then finish that run alive.",
    "booby_trap": "Kill the suspect marked with Watch This Drive in the next action phase.",
    "presidential_decree": "Survive a vote where your Spare Paper copies counted.",
    "occult_ritual": "Kill a suspect in the room you assigned them with Room Reservation.",
    "spin_the_dagger": "Win a run after using three different item types.",
    "revolver": "Kill three victims in one run.",
    "mass_discombobulator": "Use five different item types in one run.",
    "lucky_coin": "Available from the start.",
    "red_glove": "Use a stolen Mail-in Ballot to vote for yourself, then survive that vote.",
    "cupids_dare": "Use Love Potion and Soul Transfusion in the same run.",
    "letter_of_introduction": "Give bananas to two different people in one run.",
    "cold_feet": "Survive an actual vote in which you voluntarily abstained.",
    "coalition_contract": "Survive a vote where your Spare Paper copies counted.",
}

ITEM_UNLOCK_RULES = {
    "proposal_ring": UnlockRule("cupid_used", 1),
    "show_of_hands": UnlockRule("survived_proxy_paper_vote", 1),
    "loan_shark": UnlockRule("three_item_types_used", 1),
    "hot_potato": UnlockRule("survived_punched_vote", 1),
    "false_moustache": UnlockRule("survived_throw_voice_vote", 1),
    "red_glove": UnlockRule("survived_stolen_self_vote", 1),
    "cupids_dare": UnlockRule("love_and_soul_used", 1),
    "letter_of_introduction": UnlockRule("two_banana_recipients", 1),
    "cold_feet": UnlockRule("survived_voluntary_abstention", 1),
    "coalition_contract": UnlockRule("survived_spare_paper_vote", 1),
    "guardian_angel": UnlockRule("coin_survived_run_alive", 1),
    "booby_trap": UnlockRule("marked_kill_completed", 1),
    "presidential_decree": UnlockRule("survived_spare_paper_vote", 1),
    "occult_ritual": UnlockRule("reserved_room_kill", 1),
    "spin_the_dagger": UnlockRule("three_item_types_victory", 1),
    "revolver": UnlockRule("three_kills_one_run", 1),
    "mass_discombobulator": UnlockRule("five_item_types_used", 1),
}

CONTENT_CATALOGUE = (
    ContentDefinition("bare", "weapon", default=True),
    ContentDefinition("knife", "weapon", unlock_rule=UnlockRule("player_kill", 1)),
    ContentDefinition("pen", "weapon", unlock_rule=UnlockRule("survived_vote", 1)),
    ContentDefinition("c4", "weapon", unlock_rule=UnlockRule("three_kills_one_run", 1)),
    ContentDefinition("love", "weapon", unlock_rule=UnlockRule("banana_given", 1)),
    ContentDefinition("blackmagic", "weapon", unlock_rule=UnlockRule("two_innocents_executed", 1)),
    ContentDefinition("stopwatch", "weapon", unlock_rule=UnlockRule("survived_witnessed_vote", 1)),
    ContentDefinition("voodoo", "weapon", unlock_rule=UnlockRule("former_body_killed_following_night", 1)),
) + tuple(
    ContentDefinition(item_id, "item", default=item.default,
                      unlock_rule=None if item.default else ITEM_UNLOCK_RULES[item_id])
    for item_id, item in ITEM_CATALOGUE.items()
    if not item.retired
)

UNLOCK_GOALS.update({
    "proposal_ring": "Use Cupid's Dare.",
    "show_of_hands": "Survive a vote where a stolen ballot and your Spare Paper copies both counted.",
    "loan_shark": "Use three different item types in one run.",
    "hot_potato": "Take a Red Glove punch, then survive that vote.",
    "false_moustache": "Use Throw Voice, then survive that vote.",
    "cupids_dare": "Available from the start.",
})


def available_content(profile, category):
    return tuple(content.content_id for content in CONTENT_CATALOGUE
                 if content.category == category and (content.default or content.content_id in profile.unlocked)
                 and (content.default or category != "item" or content.content_id not in profile.disabled_items))
