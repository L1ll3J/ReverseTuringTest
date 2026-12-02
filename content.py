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
    "guardian_angel": "Available from the start.",
    "booby_trap": "Available from the start.",
    "presidential_decree": "Survive a vote where your Spare Paper copies counted.",
    "occult_ritual": "Kill a suspect in the room you assigned them with Room Reservation.",
    "spin_the_dagger": "Win a run after using three different item types.",
    "revolver": "Available from the start.",
    "mass_discombobulator": "Available from the start.",
    "lucky_coin": "Available from the start.",
    "red_glove": "Use a stolen Mail-in Ballot to vote for yourself, then survive that vote.",
    "cupids_dare": "Use Love Potion and Soul Transfusion in the same run.",
    "letter_of_introduction": "Give bananas to two different people in one run.",
    "cold_feet": "Survive an actual vote in which you voluntarily abstained.",
    "coalition_contract": "Survive a vote where your Spare Paper copies counted.",
    "thunder_bottle": "Have another character hear you kill someone.",
}

ITEM_UNLOCK_RULES = {
    "thunder_bottle": UnlockRule("heard_player_kill", 1),
    "deepfake_photo": UnlockRule("survived_camera_victim_vote", 1),
    "borrowed_time": UnlockRule("tea_and_thunder_same_night", 1),
    "pocket_dimension": UnlockRule("victory_three_unused_item_types", 1),
    "long_stick": UnlockRule("own_placed_hazard_triggered", 1),
    "backwards_crown": UnlockRule("survived_unanimous_vote", 1),
    "can_of_laughter": UnlockRule("banana_after_survived_vote", 1),
    "golden_handshake": UnlockRule("legendary_loan_accepted", 1),
    "proposal_ring": UnlockRule("cupid_used", 1),
    "show_of_hands": UnlockRule("survived_proxy_paper_vote", 1),
    "loan_shark": UnlockRule("three_item_types_used", 1),
    "hot_potato": UnlockRule("survived_punched_vote", 1),
    "false_moustache": UnlockRule("former_body_voice_used", 1),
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
    "deepfake_photo": "Caught in 4K: survive an actual vote after a genuine Camera photographed you with someone you killed later that night.",
    "borrowed_time": "Have Tea Service and Bottled Thunder active in the same night.",
    "pocket_dimension": "Win a run holding at least three unused item types.",
    "proposal_ring": "Available from the start.",
    "show_of_hands": "Available from the start.",
    "loan_shark": "Available from the start.",
    "hot_potato": "Take a Red Glove punch, then survive that vote.",
    "false_moustache": "Use Soul Transfusion, then Throw Voice as your still-living former body.",
    "long_stick": "Personally trigger your own placed Chime, Peel or Booby Trap.",
    "backwards_crown": "Survive an actual vote where every other eligible voter votes for you, with at least two other eligible voters.",
    "can_of_laughter": "Give a banana after surviving an actual vote in the same run.",
    "golden_handshake": "Accept a Legendary item from Loan Shark.",
    "cupids_dare": "Available from the start.",
})


def available_content(profile, category):
    return tuple(content.content_id for content in CONTENT_CATALOGUE
                 if content.category == category and (content.default or content.content_id in profile.unlocked)
                 and (content.default or category != "item" or content.content_id not in profile.disabled_items))
