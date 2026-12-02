"""Real Qt reward and carryover paths with isolated profiles and fake services."""
from unittest.mock import patch
import unittest

from items import DraftState, ITEM_CATALOGUE
from progression import ProfileError
from tests import test_love_potion_integration as fixtures


class ItemRewardGameplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.LovePotionIntegrationTests.setUpClass.__func__(cls)

    setUp = fixtures.LovePotionIntegrationTests.setUp
    tearDown = fixtures.LovePotionIntegrationTests.tearDown

    def prepare_pool(self):
        pool = tuple(key for key, item in ITEM_CATALOGUE.items() if item.rarity == "gold" and not item.retired)
        self.window.run_item_pool = pool
        self.window.item_drafts = DraftState(self.window.player_owner_id, pool)
        return pool

    def use(self, item, target=None, **kwargs):
        entry = self.window.inventory.grant(item)
        with patch.object(self.window, "run_single_response"):
            self.assertTrue(self.window.use_inventory_item(
                entry.instance_id, self.window.body_id(target) if target else None, **kwargs))
        return entry

    def test_loan_shares_rerolls_without_spending_room_pick_and_repaid_only_on_choice(self):
        window = self.window
        pool = self.prepare_pool()
        held = window.inventory.grant("soul")
        window.item_drafts.arm_extra_pick()
        self.use("loan_shark")
        offer = window.item_drafts.pending_offer
        self.assertEqual(offer.source_kind, "loan")
        self.assertEqual(len(offer.options), 3)
        self.assertNotIn(held.item_id, offer.options)
        self.assertTrue(set(offer.options) <= set(pool))
        self.assertEqual(window.item_drafts.reward_debt, 0)
        self.assertEqual(window.item_drafts.seen_nights, frozenset())
        self.assertFalse(window.can_use_items())
        self.assertEqual(window.overlay_host.current_title, "Loan Shark")
        old_button = window._loan_page.take_buttons[0]
        window._loan_page.reroll_buttons[0].click()
        current = window.item_drafts.pending_offer
        self.assertNotEqual(current.offer_id, offer.offer_id)
        self.assertEqual(window.item_drafts.rerolls_remaining, 0)
        before = window.inventory.entries
        old_button.click()
        self.assertEqual(window.inventory.entries, before)
        chosen = current.options[0]
        window._loan_page.take_buttons[0].click()
        self.assertIn(chosen, window.inventory.snapshot().item_ids)
        self.assertEqual(window.item_drafts.reward_debt, 2)
        self.assertTrue(window.item_drafts.extra_pick_armed)
        self.assertIsNone(window.item_drafts.pending_offer)
        self.assertIsNone(window._loan_context)
        self.assertTrue(window.can_use_items())
        self.assertIn("golden_handshake", window.profile.unlocked)
        window.choose_loan_offer(current.offer_id, 0)
        self.assertEqual(window.item_drafts.reward_debt, 2)

    def test_closing_loan_declines_without_debt_or_deadlocked_controls(self):
        self.prepare_pool()
        self.use("loan_shark")
        self.window.overlay_host.close_page()
        self.assertIsNone(self.window.item_drafts.pending_offer)
        self.assertEqual(self.window.item_drafts.reward_debt, 0)
        self.assertTrue(self.window.can_use_items())
        self.assertNotIn("golden_handshake", self.window.profile.unlocked)

    def bank_banana(self):
        banana = self.window.inventory.grant("banana")
        self.use("pocket_dimension", target_instance_id=banana.instance_id)
        self.assertNotIn(banana, self.window.inventory.entries)
        self.assertIsNone(self.window.profile_store.read_banked_item())
        self.assertIsNotNone(self.window._pocket_pending)
        return banana

    def win(self):
        for name, data in self.window.characters.items():
            data["alive"] = name == "Dave"
        self.window.end_game_screen(4)

    def test_pocket_winning_run_delivers_once_after_real_same_window_restart(self):
        self.bank_banana()
        self.win()
        self.assertEqual(self.window.profile_store.read_banked_item().item_id, "banana")
        self.window.restart_game()
        self.window.start_game()
        bare = next(weapon for weapon in self.window.weapons if weapon["id"] == "bare")
        self.window.select_weapon_and_start(bare)
        self.assertIsNone(self.window.profile_store.read_banked_item())
        self.assertEqual([entry.item_id for entry in self.window.inventory.entries], ["banana"])
        original = self.window.inventory.entries
        self.window.deliver_banked_reward()
        self.assertEqual(self.window.inventory.entries, original)

    def test_pocket_loss_forfeits_pending_item(self):
        self.bank_banana()
        self.window.player_alive = False
        self.window.end_game_screen(0)
        self.assertIsNone(self.window.profile_store.read_banked_item())
        self.assertIsNone(self.window._pocket_pending)
        self.assertFalse(self.window.pending_banked_rewards)

    def test_pocket_save_failure_can_recover_after_same_window_restart(self):
        self.bank_banana()
        with patch.object(self.window.profile_store, "bank_item", side_effect=ProfileError("Disk unavailable")):
            self.win()
        self.assertEqual(len(self.window.pending_banked_rewards), 1)
        self.window.restart_game()
        self.window.start_game()
        bare = next(weapon for weapon in self.window.weapons if weapon["id"] == "bare")
        self.window.select_weapon_and_start(bare)
        self.assertFalse(self.window.pending_banked_rewards)
        self.assertEqual([entry.item_id for entry in self.window.inventory.entries], ["banana"])

    def test_bank_read_failure_does_not_block_unrelated_item(self):
        with patch.object(self.window.profile_store, "read_banked_item", side_effect=ProfileError("Unreadable bank")):
            self.use("banana", "Dave")
            banana = self.window.inventory.grant("banana")
            pocket = self.window.inventory.grant("pocket_dimension")
            self.assertFalse(self.window.use_inventory_item(pocket.instance_id, target_instance_id=banana.instance_id))
            self.assertIn(pocket, self.window.inventory.entries)
            self.assertIn(banana, self.window.inventory.entries)

    def test_failed_delivery_then_ordinary_acquisition_keeps_bank_without_duplicate(self):
        window = self.window
        window.profile_store.bank_item("previous-bank", "previous-run", "banana")
        window.run_item_pool = ("banana",)
        window.item_drafts = DraftState(window.player_owner_id, window.run_item_pool)
        with patch.object(window.profile_store, "claim_banked_item", side_effect=ProfileError("Disk unavailable")):
            self.assertFalse(window.deliver_banked_reward())
        banana = window.inventory.grant("banana")
        self.assertTrue(window.deliver_banked_reward())
        self.assertEqual(window.inventory.entries, (banana,))
        self.assertEqual(window.profile_store.read_banked_item().item_id, "banana")
        window.inventory.consume(banana.instance_id)
        self.assertTrue(window.deliver_banked_reward())
        self.assertIsNone(window.profile_store.read_banked_item())
        delivered = window.inventory.entries
        self.assertEqual([entry.item_id for entry in delivered], ["banana"])
        self.assertTrue(window.deliver_banked_reward())
        self.assertEqual(window.inventory.entries, delivered)

    def test_same_window_reset_discards_unpresented_photographs_and_compiler_cache(self):
        self.window._prepared_photographs = {"old": (self.window.run_id, 2, "old scene")}
        self.window._compiled_photographs = {"old": {"identity": "old context"}}
        self.window.restart_game()
        self.assertEqual(self.window._prepared_photographs, {})
        self.assertEqual(self.window._compiled_photographs, {})

    def test_real_inventory_selects_item_instance_not_body_for_pocket(self):
        banana = self.window.inventory.grant("banana")
        pocket = self.window.inventory.grant("pocket_dimension")
        self.window.open_inventory()
        page = self.window.inventory_page
        box = page.target_boxes[pocket.instance_id]
        self.assertEqual(box.currentData(), banana.instance_id)
        page.use_buttons[pocket.instance_id].click()
        self.assertEqual(self.window._pocket_pending[2], "banana")


if __name__ == "__main__":
    unittest.main()
