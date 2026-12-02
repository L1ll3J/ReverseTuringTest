"""One paused item opportunity per night, independent of room movement."""
from unittest.mock import Mock
import unittest

import test_item_integration as fixtures
from items import DraftState, Inventory, InventoryError


class NightlyRewardRuleTests(unittest.TestCase):
    def test_night_identity_is_validated_before_any_debt_or_offer_mutation(self):
        inventory = Inventory("player")
        drafts = DraftState("player", ("banana", "muffle"))
        drafts.add_reward_debt(2)
        for invalid in (0, -1, True, "1", None, 1.5):
            with self.subTest(night=invalid), self.assertRaises(InventoryError):
                drafts.begin_night(invalid, inventory.snapshot())
            self.assertEqual(drafts.reward_debt, 2)
            self.assertFalse(drafts.seen_nights)
        self.assertIsNone(drafts.begin_night(1, inventory.snapshot()))
        self.assertIsNone(drafts.begin_night(1, inventory.snapshot()))
        self.assertEqual(drafts.reward_debt, 1)
        self.assertIsNone(drafts.begin_night(2, inventory.snapshot()))
        self.assertEqual(drafts.reward_debt, 0)
        self.assertIsNotNone(drafts.begin_night(3, inventory.snapshot()))

    def test_replaced_offer_retains_night_identity_through_reroll_and_extra_picks(self):
        inventory = Inventory("player")
        drafts = DraftState("player", ("banana", "muffle", "forged_note", "room_reservation"))
        drafts.arm_extra_pick()
        first = drafts.begin_night(1, inventory.snapshot())
        updated = drafts.reroll(first.offer_id, 0, inventory.snapshot())
        self.assertEqual((updated.source_kind, updated.night_number, updated.room_id), ("night", 1, ""))
        drafts.choose(updated.offer_id, 0, inventory)
        second = drafts.pending_offer
        self.assertEqual((second.source_kind, second.night_number), ("night", 1))
        self.assertIs(drafts.begin_night(1, inventory.snapshot()), second)
        drafts.skip(second.offer_id)
        self.assertIsNone(drafts.begin_night(1, inventory.snapshot()))


class NightlyRewardIntegrationTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    night = fixtures.ItemIntegrationTests.night
    conversation = fixtures.ItemIntegrationTests.conversation
    give = fixtures.ItemIntegrationTests.give
    wait_for_workers = fixtures.ItemIntegrationTests.wait_for_workers

    def test_beginning_offer_pauses_world_and_all_movement_until_resolved(self):
        self.night(keep_offer=True)
        window = self.window
        first = window.item_drafts.pending_offer
        self.assertEqual((first.source_kind, first.night_number, first.room_id), ("night", 1, ""))
        self.assertEqual(window.rooms_visited, [])
        self.assertIsNone(window.tactical_night.location)
        before = (window.tactical_night.minute, window.tactical_night.remaining,
                  window.night_arrivals.cursor, tuple(window.night_activity.transits))
        window.choose_room("Kitchen")
        window.loiter_button.click()
        self.app.processEvents()
        self.assertEqual((window.tactical_night.minute, window.tactical_night.remaining,
                          window.night_arrivals.cursor, tuple(window.night_activity.transits)), before)
        self.assertIs(window.item_drafts.pending_offer, first)
        window.choose_item_offer(first.offer_id, first.options.index("banana"))
        self.assertEqual([entry.item_id for entry in window.inventory.entries], ["banana"])
        self.assertEqual(window.tactical_night.remaining, 6)
        self.assertTrue(window.tactical_available())
        for room in ("Kitchen", "Library", "Attic", "Basement", "Cellar"):
            window.choose_room(room)
            self.assertIsNone(window.item_drafts.pending_offer)
            self.assertIsNone(window.draft_page)
        self.assertEqual(len(window.inventory.entries), 1)
        self.assertEqual(window.item_drafts.seen_nights, {1})

    def test_reentry_and_skipping_never_reopen_a_night_but_next_night_does(self):
        self.night(keep_offer=True)
        window = self.window
        first = window.item_drafts.pending_offer
        old_page = window.draft_page
        window.skip_item_offer(first.offer_id)
        continuation = Mock()
        window.offer_night_item(continuation)
        continuation.assert_called_once_with()
        self.assertIsNone(window.draft_page)
        window.run_action_phase()
        second = window.item_drafts.pending_offer
        self.assertEqual(second.night_number, 2)
        self.assertNotEqual(first.offer_id, second.offer_id)
        old_page.take_buttons[0].click()
        old_page.leave_button.click()
        self.assertIs(window.item_drafts.pending_offer, second)
        self.assertFalse(window.inventory.entries)
        self.assertEqual(window.item_drafts.seen_nights, {1, 2})

    def test_deep_pockets_takes_all_three_at_next_night_without_spending_steps(self):
        self.night()
        self.conversation()
        self.give("deep_pockets")
        window = self.window
        window.run_action_phase()
        first = window.item_drafts.pending_offer
        self.assertEqual(first.picks_remaining, 3)
        for _ in range(3):
            window.draft_page.take_buttons[0].click()
        self.assertEqual(len(window.inventory.entries), 3)
        self.assertEqual(len({entry.item_id for entry in window.inventory.entries}), 3)
        self.assertEqual(window.tactical_night.remaining, 6)
        self.assertIsNone(window.draft_page)
        window.choose_room("Kitchen")
        self.assertIsNone(window.draft_page)

    def test_loan_repayment_skips_two_distinct_future_nights_not_rooms(self):
        self.night()
        self.conversation()
        window = self.window
        window.item_drafts = DraftState(window.player_owner_id, ("banana", "muffle", "soul", "guardian_angel"))
        self.give("loan_shark")
        offer = window.item_drafts.pending_offer
        window.choose_loan_offer(offer.offer_id, 0)
        self.assertEqual(window.item_drafts.reward_debt, 2)
        for expected_day, debt in ((2, 1), (3, 0)):
            window.run_action_phase()
            self.assertEqual(window.round_number, expected_day)
            self.assertEqual(window.item_drafts.reward_debt, debt)
            self.assertIsNone(window.item_drafts.pending_offer)
            self.assertTrue(window.tactical_available())
            for room in ("Kitchen", "Library"):
                window.choose_room(room)
                self.assertIsNone(window.item_drafts.pending_offer)
                self.assertEqual(window.item_drafts.reward_debt, debt)
        window.run_action_phase()
        self.assertEqual(window.item_drafts.pending_offer.night_number, 4)
        self.assertEqual(window.item_drafts.reward_debt, 0)


if __name__ == "__main__":
    unittest.main()
