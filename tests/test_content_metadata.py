"""Production item metadata, durable unlock routes, and old-profile compatibility."""

import json
from pathlib import Path
import tempfile
import unittest

from content import CONTENT_CATALOGUE, UNLOCK_GOALS, available_content
from items import ITEM_CATALOGUE, eligible_item_pool
from progression import ProfileSnapshot, ProfileStore, ProgressEvent


class ContentMetadataTests(unittest.TestCase):
    def test_metadata_matches_every_implemented_item_without_unfinished_entries(self):
        items = {entry.content_id: entry for entry in CONTENT_CATALOGUE if entry.category == "item"}
        self.assertEqual(tuple(items), tuple(item_id for item_id, item in ITEM_CATALOGUE.items() if not item.retired))
        self.assertEqual(len(items), 47)
        self.assertEqual(sum(entry.default for entry in items.values()), 34)
        self.assertTrue(items["love_potion"].default)
        self.assertTrue(items["soul"].default)
        self.assertTrue(items["cupids_dare"].default)
        self.assertIsNone(items["cupids_dare"].unlock_rule)
        for item_id in ("guardian_angel", "mass_discombobulator", "loan_shark", "show_of_hands",
                        "booby_trap", "revolver", "proposal_ring"):
            self.assertTrue(items[item_id].default)
            self.assertIsNone(items[item_id].unlock_rule)
            self.assertEqual(UNLOCK_GOALS[item_id], "Available from the start.")
        self.assertEqual(ITEM_CATALOGUE["deepfake_photo"].name, "Deepfake")
        retired = {"majority_charter", "letter_of_introduction", "cold_feet", "coalition_contract"}
        self.assertTrue(all(ITEM_CATALOGUE[item].retired for item in retired))
        self.assertFalse(retired.intersection(items))
        self.assertFalse(retired.intersection(eligible_item_pool(retired)))
        for item_id, entry in items.items():
            self.assertEqual(entry.default, ITEM_CATALOGUE[item_id].default)
            if not entry.default:
                self.assertTrue(UNLOCK_GOALS[item_id])
                self.assertIsNotNone(entry.unlock_rule)
                self.assertEqual(entry.unlock_rule.required_count, 1)
        self.assertEqual(available_content(ProfileSnapshot(), "item"), eligible_item_pool())

    def test_optional_routes_use_completed_conditions_and_enable_only_after_unlock(self):
        routes = {
            "thunder_bottle": "heard_player_kill",
            "red_glove": "survived_stolen_self_vote",
            "deepfake_photo": "survived_camera_victim_vote",
            "long_stick": "own_placed_hazard_triggered",
            "borrowed_time": "tea_and_thunder_same_night",
            "pocket_dimension": "victory_three_unused_item_types",
            "can_of_laughter": "banana_after_survived_vote",
            "golden_handshake": "legendary_loan_accepted",
            "backwards_crown": "survived_unanimous_vote",
            "false_moustache": "former_body_voice_used",
            "presidential_decree": "survived_spare_paper_vote",
            "occult_ritual": "reserved_room_kill",
            "spin_the_dagger": "three_item_types_victory",
        }
        for item_id, event_type in routes.items():
            with self.subTest(item=item_id), tempfile.TemporaryDirectory() as directory:
                store = ProfileStore(Path(directory) / "profile.json", CONTENT_CATALOGUE)
                self.assertNotIn(item_id, store.item_pool())
                update = store.record(ProgressEvent("run", 1, event_type))
                self.assertIn(item_id, update.newly_unlocked)
                self.assertIn(item_id, store.item_pool())
                store.set_item_enabled(item_id, False)
                self.assertNotIn(item_id, store.item_pool())
                store.set_item_enabled(item_id, True)
                self.assertIn(item_id, store.item_pool())

    def test_coin_and_guardian_are_default_without_unlock_notifications(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ProfileStore(Path(directory) / "profile.json", CONTENT_CATALOGUE)
            self.assertIn("lucky_coin", store.item_pool())
            self.assertIn("guardian_angel", store.item_pool())
            for sequence, kind in enumerate(("survived_vote", "guardian_intervention_run_survived",
                                             "coin_survived_run_alive"), 1):
                update = store.record(ProgressEvent("run", sequence, kind))
                self.assertNotIn("guardian_angel", update.profile.unlocked)
                self.assertNotIn("guardian_angel", update.newly_unlocked)

    def test_crown_new_route_ignores_old_zero_vote_events_and_keeps_earned_unlocks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            store = ProfileStore(path, CONTENT_CATALOGUE)
            old_event = store.record(ProgressEvent("run", 1, "survived_zero_votes"))
            self.assertNotIn("backwards_crown", old_event.profile.unlocked)
            earned = store.record(ProgressEvent("run", 2, "survived_unanimous_vote"))
            self.assertIn("backwards_crown", earned.newly_unlocked)
            document = json.loads(path.read_text(encoding="utf-8"))
            document["counters"] = {"survived_zero_votes": 1}
            path.write_text(json.dumps(document), encoding="utf-8")
            original = path.read_bytes()
            self.assertIn("backwards_crown", ProfileStore(path, CONTENT_CATALOGUE).read().unlocked)
            self.assertEqual(path.read_bytes(), original)

    def test_fresh_pool_and_legacy_earned_unlocks_survive_changed_requirements(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            store = ProfileStore(path, CONTENT_CATALOGUE)
            self.assertEqual(store.item_pool(), eligible_item_pool())
            self.assertFalse(path.exists())
            document = {
                "version": 1, "counters": {"player_kill": 3, "bare_hands_no_item_victory": 1},
                "unlocked": ["c4", "voodoo", "guardian_angel"], "disabled_items": ["guardian_angel"],
                "last_sequences": {"legacy": 2}, "custom_local_data": {"keep": True},
            }
            path.write_text(json.dumps(document), encoding="utf-8")
            original = path.read_bytes()
            self.assertEqual(store.available_weapons(), ("bare", "c4", "voodoo"))
            self.assertEqual(store.item_pool(), eligible_item_pool())
            self.assertEqual(path.read_bytes(), original)
            update = store.record(ProgressEvent("new_run", 1, "survived_vote"))
            self.assertTrue({"c4", "voodoo", "guardian_angel"} <= update.profile.unlocked)
            self.assertIn("guardian_angel", update.profile.disabled_items)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["custom_local_data"], {"keep": True})

    def test_legacy_lifetime_counts_do_not_unlock_new_run_conditions(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ProfileStore(Path(directory) / "profile.json", CONTENT_CATALOGUE)
            update = store.record(ProgressEvent("run", 1, "player_kill", 100))
            self.assertEqual(update.newly_unlocked, ("knife",))
            update = store.record(ProgressEvent("run", 2, "bare_hands_no_item_victory"))
            self.assertNotIn("voodoo", update.profile.unlocked)
            update = store.record(ProgressEvent("run", 3, "three_kills_one_run"))
            self.assertEqual(update.newly_unlocked, ("c4",))
            update = store.record(ProgressEvent("run", 4, "soul_transfusion_used"))
            self.assertEqual(update.newly_unlocked, ())
            update = store.record(ProgressEvent("run", 5, "former_body_killed_following_night"))
            self.assertEqual(update.newly_unlocked, ("voodoo",))


if __name__ == "__main__":
    unittest.main()
