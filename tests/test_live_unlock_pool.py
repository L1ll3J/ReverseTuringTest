"""Saved item unlocks extend current rewards without rewriting choices or preferences."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from content import CONTENT_CATALOGUE
from items import DraftState, Inventory, InventoryError
from progression import ProfileError, ProfileStore, ProgressEvent
from tests import test_item_integration as fixtures
from unlock_ui import UnlockPage


class DraftPoolExtensionTests(unittest.TestCase):
    def test_extension_preserves_pending_offer_and_all_run_resources(self):
        inventory = Inventory('player')
        draft = DraftState('player', ('banana', 'muffle'))
        draft.add_rerolls(3)
        draft.arm_extra_pick()
        draft.add_reward_debt(1)
        self.assertIsNone(draft.begin_night(1, inventory.snapshot()))
        offer = draft.begin_night(2, inventory.snapshot())
        snapshot = (draft.seen_nights, draft.rerolls_remaining, draft.extra_pick_armed,
                    draft.reward_debt, inventory.entries)
        self.assertEqual(draft.add_eligible_items(('thunder_bottle', 'thunder_bottle')), ('thunder_bottle',))
        self.assertIs(draft.pending_offer, offer)
        self.assertEqual(snapshot, (draft.seen_nights, draft.rerolls_remaining,
                                   draft.extra_pick_armed, draft.reward_debt, inventory.entries))
        self.assertEqual(draft.add_eligible_items(('thunder_bottle',)), ())
        draft.skip(offer.offer_id)
        future = draft.begin_night(3, inventory.snapshot())
        self.assertEqual(set(future.options), {'banana', 'muffle', 'thunder_bottle'})

    def test_invalid_additions_are_atomic_and_held_types_stay_excluded(self):
        inventory = Inventory('player')
        draft = DraftState('player', ('banana',))
        for invalid in (('unknown',), ('majority_charter',), (['banana'],)):
            with self.subTest(invalid=invalid), self.assertRaises(InventoryError):
                draft.add_eligible_items(invalid)
            self.assertEqual(draft.eligible_item_ids, ('banana',))
        held = inventory.grant('borrowed_time')
        draft.add_eligible_items(('borrowed_time', 'guardian_angel'))
        offer = draft.offer_legendary_loan(inventory.snapshot())
        self.assertEqual(offer.options, ('guardian_angel',))
        draft.skip(offer.offer_id)
        inventory.consume(held.instance_id)
        self.assertEqual(set(draft.offer_legendary_loan(inventory.snapshot()).options),
                         {'borrowed_time', 'guardian_angel'})


class UnlockEnablementTests(unittest.TestCase):
    def test_new_unlock_enables_stale_disabled_flag_atomically_but_repeat_respects_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.json'
            path.write_text(json.dumps({'version': 1, 'counters': {}, 'unlocked': [],
                'disabled_items': ['thunder_bottle', 'future_item'], 'last_sequences': {}}))
            store = ProfileStore(path, CONTENT_CATALOGUE)
            update = store.record(ProgressEvent('run', 1, 'heard_player_kill'))
            self.assertEqual(update.newly_unlocked, ('thunder_bottle',))
            self.assertEqual(update.profile.disabled_items, {'future_item'})
            store.set_item_enabled('thunder_bottle', False)
            repeated = store.record(ProgressEvent('run', 2, 'heard_player_kill'))
            self.assertEqual(repeated.newly_unlocked, ())
            self.assertNotIn('thunder_bottle', store.item_pool())


class LiveUnlockPoolTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    tearDown = fixtures.ItemIntegrationTests.tearDown

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self)
        self.window.phase = 'conversation'
        self.window.round_number = 1
        self.window.run_item_pool = ('banana',)
        self.window.run_weapons = ('bare',)
        self.window.item_drafts = DraftState(self.window.player_owner_id, ('banana',))

    def test_saved_item_unlock_joins_current_pool_without_replacing_current_offer(self):
        w = self.window
        pending = w.item_drafts.begin_night(1, w.inventory.snapshot())
        with patch.object(w.overlay_host, 'enqueue_unlock', wraps=w.overlay_host.enqueue_unlock) as notify:
            w.queue_progress('heard_player_kill')
            self.assertIn('thunder_bottle', w.profile.unlocked)
            self.assertNotIn('thunder_bottle', w.profile.disabled_items)
            self.assertEqual(w.run_item_pool, ('banana', 'thunder_bottle'))
            self.assertEqual(w.item_drafts.eligible_item_ids, w.run_item_pool)
            self.assertIs(w.item_drafts.pending_offer, pending)
            self.assertEqual(pending.options, ('banana',))
            w.flush_progress()
            self.assertEqual(notify.call_count, 1)
        w.item_drafts.skip(pending.offer_id)
        self.assertEqual(set(w.item_drafts.begin_night(2, w.inventory.snapshot()).options),
                         {'banana', 'thunder_bottle'})

    def test_legendary_unlock_is_available_to_future_loans_and_random_legendary_gifts(self):
        w = self.window
        w.queue_progress('tea_and_thunder_same_night')
        self.assertIn('borrowed_time', w.item_drafts.eligible_item_ids)
        loan = w.item_drafts.offer_legendary_loan(w.inventory.snapshot())
        self.assertEqual(loan.options, ('borrowed_time',))
        w.item_drafts.skip(loan.offer_id)
        while isinstance(w.overlay_host.current_page, UnlockPage):
            w.overlay_host.current_page.continue_button.click()
        gift = w.inventory.grant('golden_handshake')
        self.assertTrue(w.use_inventory_item(gift.instance_id))
        self.assertIn('borrowed_time', w.inventory.snapshot().item_ids)

    def test_disabled_earned_item_and_new_weapon_do_not_change_the_current_pool(self):
        w = self.window
        w.profile_store.record(ProgressEvent('older-run', 1, 'heard_player_kill'))
        w.profile = w.profile_store.set_item_enabled('thunder_bottle', False)
        w.queue_progress('heard_player_kill')
        self.assertEqual(w.run_item_pool, ('banana',))
        w.queue_progress('player_kill')
        self.assertIn('knife', w.profile.unlocked)
        self.assertEqual(w.run_weapons, ('bare',))
        self.assertEqual(w.run_item_pool, ('banana',))

    def test_failed_save_does_not_grant_item_and_retry_adds_it_once(self):
        w = self.window
        with patch.object(w.profile_store, 'record', side_effect=ProfileError('Unavailable disk')):
            w.queue_progress('heard_player_kill')
        self.assertNotIn('thunder_bottle', w.profile.unlocked)
        self.assertEqual(w.run_item_pool, ('banana',))
        self.assertTrue(w.flush_progress())
        self.assertEqual(w.run_item_pool, ('banana', 'thunder_bottle'))
        self.assertTrue(w.flush_progress())
        self.assertEqual(w.run_item_pool.count('thunder_bottle'), 1)
        self.assertEqual(w.profile_store.read().counters['heard_player_kill'], 1)

    def test_lost_saved_response_recovers_pool_without_counting_event_twice(self):
        w = self.window
        original = w.profile_store.record
        def save_then_lose_response(event):
            original(event)
            raise ProfileError('Saved response was lost')
        with patch.object(w.profile_store, 'record', side_effect=save_then_lose_response):
            w.queue_progress('heard_player_kill')
        self.assertEqual(w.run_item_pool, ('banana',))
        self.assertTrue(w.flush_progress())
        self.assertEqual(w.run_item_pool, ('banana', 'thunder_bottle'))
        self.assertEqual(w.profile_store.read().counters['heard_player_kill'], 1)

    def test_partial_commit_extends_only_successful_unlocks_before_retry(self):
        w = self.window
        events = [ProgressEvent(w.run_id, 1, 'heard_player_kill'),
                  ProgressEvent(w.run_id, 2, 'tea_and_thunder_same_night')]
        w.pending_progress.extend(events)
        original = w.profile_store.record
        def fail_second(event):
            if event.sequence == 2:
                raise ProfileError('Unavailable disk')
            return original(event)
        with patch.object(w.profile_store, 'record', side_effect=fail_second):
            self.assertFalse(w.flush_progress())
        self.assertIn('thunder_bottle', w.run_item_pool)
        self.assertNotIn('borrowed_time', w.run_item_pool)
        self.assertTrue(w.flush_progress())
        self.assertEqual(w.run_item_pool.count('thunder_bottle'), 1)
        self.assertEqual(w.run_item_pool.count('borrowed_time'), 1)

    def test_unlock_copy_distinguishes_live_item_pool_from_next_run_weapon_selection(self):
        w = self.window
        item_page = w.build_unlock_page('thunder_bottle')
        weapon_page = w.build_unlock_page('knife')
        from PyQt5.QtWidgets import QLabel
        self.assertEqual(item_page.findChild(QLabel, 'unlockAvailability').text(), 'Added to the item pool.')
        self.assertEqual(weapon_page.findChild(QLabel, 'unlockAvailability').text(), 'Available next run.')
        item_page.deleteLater()
        weapon_page.deleteLater()


if __name__ == '__main__':
    unittest.main()
