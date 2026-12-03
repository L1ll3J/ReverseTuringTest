"""Offline night projection equality and actual speculative worker lifecycle."""
from threading import Event
from time import monotonic
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
from PyQt5.QtTest import QTest
import main as game
from ai_context import MemoryRecord
from ai_runtime import AIRequestError
from items import DraftState
from night_arrivals import assign_guest_rooms
from night_behavior import NightBehavior
from night_decisions import NightPlan
from night_planning import project_next_night, rules_version
from tests.offline_night import REAL_NIGHT_PLANNING_WORKER


class NightPlanningTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    night = fixtures.ItemIntegrationTests.night
    action = fixtures.ItemIntegrationTests.action

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self)
        self.stack.enter_context(patch.object(self.window, 'start_night_planning_worker',
            REAL_NIGHT_PLANNING_WORKER.__get__(self.window, game.GameWindow)))

    def wait_until(self, condition):
        deadline = monotonic() + 5
        while not condition() and monotonic() < deadline:
            QTest.qWait(5)
        self.assertTrue(condition())

    def projected(self):
        w = self.window
        return project_next_night(run_id=w.run_id, day=w.round_number,
            runtime_key=w.night_runtime_key(), identity=w.identity_state,
            originals=getattr(w, '_temporary_appearances', {}), bodies=w.body_states(),
            minds=w.mind_data, rooms=w.rooms, closed_rooms=w.old_crime_scenes,
            rules=w.item_rules, public_events=w.recalled_public_events(), dialogue=w.recalled_dialogue())

    def voting(self):
        self.conversation()
        self.window.phase = 'voting'
        self.window.voting_resolved = True

    def test_startup_uses_allocator_without_planning_request(self):
        w = self.window
        w.item_drafts = DraftState(w.player_owner_id, ('banana', 'muffle', 'spare_paper'))
        with patch.object(w.ai_runtime, 'plan_night', side_effect=AssertionError('No startup API')), patch.object(
                game, 'assign_guest_rooms', wraps=assign_guest_rooms) as allocator:
            w.select_weapon_and_start(self.weapon())
        self.assertIsNotNone(w.night_arrivals)
        self.assertEqual(w.round_number, 1)
        self.assertEqual(w._night_plans, {})
        self.assertIsNone(allocator.call_args.kwargs['plans'])
        self.assertTrue(allocator.call_args.kwargs['first_night'])
        destinations = list(w.night_arrivals.destinations.values())
        self.assertLessEqual(sum(destinations.count(room) == 2 for room in set(destinations)), 1)
        self.assertIsNotNone(w.item_drafts.pending_offer)

    def assert_projection_matches_real_transition(self):
        w = self.window
        expected = self.projected()
        captured = []
        with patch.object(w, 'install_night_schedule'), patch.object(w.ai_runtime, 'plan_night',
                side_effect=lambda context, rooms, booking=None, **kwargs: NightPlan(tuple(rooms))):
            original = w.night_planning_batch
            def capture(*args):
                batch = original(*args)
                captured.append(batch)
                return batch
            with patch.object(w, 'night_planning_batch', side_effect=capture):
                w.run_action_phase()
        self.assertTrue(captured)
        self.assertEqual(expected, captured[0])
        return expected

    def test_projection_is_pure_and_matches_love_muffle_spite_blood_bookings(self):
        self.conversation()
        w = self.window
        dave, hank = w.body_id('Dave'), w.body_id('Hank')
        for item, target, kwargs in (
            ('love_potion', dave, {}), ('muffle', dave, {}),
            ('spite_powder', hank, {'secondary_body_id': dave}),
            ('blood_capsule', hank, {}), ('room_reservation', dave, {'room_id': 'Cellar'})):
            entry = w.inventory.grant(item)
            self.assertTrue(w.use_inventory_item(entry.instance_id, target, **kwargs))
        w.phase = 'voting'; w.voting_resolved = True
        before = (rules_version(w.item_rules), w.identity_state, w.round_number,
                  tuple((mind, tuple(data['experiences'])) for mind, data in w.mind_data.items()))
        projected = self.projected()
        self.assertEqual(before, (rules_version(w.item_rules), w.identity_state, w.round_number,
                  tuple((mind, tuple(data['experiences'])) for mind, data in w.mind_data.items())))
        self.assertEqual(w.phase, 'voting')
        self.assertEqual(projected.day, 2)
        self.assert_projection_matches_real_transition()

    def test_pending_public_vote_rules_match_preloaded_and_actual_night_contexts(self):
        self.conversation()
        w = self.window
        for item_id in ('backwards_crown', 'compulsory_attendance', 'presidential_decree'):
            entry = w.inventory.grant(item_id)
            self.assertTrue(w.use_inventory_item(entry.instance_id))
        skipped = w.item_rules.open_vote('skipped-public-rules', w.body_states(),
                                        w.body_id(w.player_name), day=1)
        self.assertTrue(skipped.skipped)
        w.item_rules.resolve_vote('skipped-public-rules', {})
        w.phase = 'voting'
        w.voting_resolved = True
        projected = self.assert_projection_matches_real_transition()
        self.assertTrue(projected.requests)
        for _, context, _ in projected.requests:
            self.assertTrue(context.vote_reversed)
            self.assertFalse(context.abstention_allowed)

    def test_projection_matches_curse_death_reopening_and_appearance_restore(self):
        self.conversation()
        w = self.window
        curse = w.inventory.grant('occult_ritual')
        self.assertTrue(w.use_inventory_item(curse.instance_id, w.body_id('Dave')))
        w.round_number = 2  # Rituals mature two days after activation.
        copy_item = w.inventory.grant('false_moustache')
        self.assertTrue(w.use_inventory_item(copy_item.instance_id, w.body_id('Hank')))
        w.old_crime_scenes = list(w.rooms[:4])
        w.phase = 'voting'; w.voting_resolved = True
        result = self.assert_projection_matches_real_transition()
        self.assertFalse(w.characters['Dave']['alive'])
        self.assertEqual(len(result.rooms), 2)

    def test_projection_matches_mind_owned_booking_after_swap_and_wipe(self):
        self.conversation()
        w = self.window
        target = w.body_id('Dave')
        entry = w.inventory.grant('room_reservation')
        self.assertTrue(w.use_inventory_item(entry.instance_id, target, room_id='Cellar'))
        original_player_body = w.body_id(w.player_name)
        w.exchange_player_mind(target)
        w.clear_npc_recollections()
        w.phase = 'voting'; w.voting_resolved = True
        result = self.assert_projection_matches_real_transition()
        self.assertEqual(dict(result.reservations), {original_player_body: 'Cellar'})
        self.assertTrue(all(context.vote_nominees is None for _, context, _ in result.requests))

    def test_finished_prefetch_consumes_without_second_batch(self):
        self.voting()
        w = self.window
        before = (w.phase, w.round_number, w.identity_state, rules_version(w.item_rules), w.night_arrivals)
        with patch.object(w.ai_runtime, 'plan_night', side_effect=lambda context, rooms, booking=None, **kwargs:
                NightPlan(tuple(rooms))) as planner, patch.object(w, 'install_night_schedule') as install:
            w.prepare_next_night_plans()
            self.wait_until(lambda: not w.active_workers)
            self.assertEqual(before, (w.phase, w.round_number, w.identity_state, rules_version(w.item_rules), w.night_arrivals))
            self.assertEqual(planner.call_count, 5)
            w.run_action_phase()
            install.assert_called_once()
            self.assertEqual(planner.call_count, 5)

    def test_pending_prefetch_waits_then_commits_once(self):
        self.voting()
        w = self.window
        gate = Event()
        def plan(context, rooms, booking=None, **kwargs):
            gate.wait(3)
            return NightPlan(tuple(rooms))
        with patch.object(w.ai_runtime, 'plan_night', side_effect=plan) as planner, patch.object(
                w, 'install_night_schedule') as install:
            w.prepare_next_night_plans()
            w.run_action_phase()
            self.assertTrue(w.ai_busy)
            install.assert_not_called()
            gate.set()
            self.wait_until(lambda: not w.active_workers)
            install.assert_called_once()
            self.assertFalse(w.ai_busy)
            self.assertEqual(planner.call_count, 5)

    def test_failed_prefetch_only_retries_on_explicit_action(self):
        self.voting()
        w = self.window
        with patch.object(w.ai_runtime, 'plan_night', side_effect=AIRequestError('failed')) as planner:
            w.prepare_next_night_plans()
            self.wait_until(lambda: not w.active_workers)
            self.assertIsNone(w.retry_action)
            w.run_action_phase()
            self.assertIsNotNone(w.retry_action)
            self.assertEqual(planner.call_count, 5)
        with patch.object(w.ai_runtime, 'plan_night', side_effect=lambda context, rooms, booking=None, **kwargs:
                NightPlan(tuple(rooms))) as planner, patch.object(w, 'install_night_schedule') as install:
            w.retry_action()
            install.assert_called_once()
            self.assertEqual(planner.call_count, 5)

    def test_mismatched_pending_batch_drains_before_foreground(self):
        self.voting()
        w = self.window
        gate = Event()
        def plan(context, rooms, booking=None, **kwargs):
            gate.wait(3)
            return NightPlan(tuple(rooms))
        with patch.object(w.ai_runtime, 'plan_night', side_effect=plan) as planner, patch.object(
                w, 'install_night_schedule') as install:
            w.prepare_next_night_plans()
            w.characters['Dave']['experiences'].append(MemoryRecord(1, 'experience', 'Changed.', 'self'))
            w.run_action_phase()
            install.assert_not_called()
            self.assertTrue(w.ai_busy)
            gate.set()
            self.wait_until(lambda: not w.active_workers)
            install.assert_called_once()
            self.assertEqual(planner.call_count, 10)

    def test_runtime_change_discards_finished_batch(self):
        self.voting()
        w = self.window
        with patch.object(w.ai_runtime, 'plan_night', side_effect=lambda context, rooms, booking=None, **kwargs:
                NightPlan(tuple(rooms))):
            w.prepare_next_night_plans()
            self.wait_until(lambda: not w.active_workers)
        old_runtime = w.ai_runtime
        w.ai_runtime = game.AIRuntime(prompt_root=old_runtime.prompt_root, config=old_runtime.config)
        with patch.object(w.ai_runtime, 'plan_night', side_effect=lambda context, rooms, booking=None, **kwargs:
                NightPlan(tuple(rooms))) as planner, patch.object(w, 'install_night_schedule') as install:
            w.run_action_phase()
            install.assert_called_once()
            self.assertEqual(planner.call_count, 5)

    def test_old_foreground_drain_after_possession_reset_cannot_resolve_old_labels(self):
        self.conversation()
        w = self.window
        w.exchange_player_mind(w.body_id('Dave'))
        w.phase = 'voting'
        w.voting_resolved = True
        entry = {'batch': self.projected(), 'running': True, 'consumer': None,
                 'after_drain': None, 'done': False, 'plans': None, 'error': None}
        w._night_plan_prefetch = entry
        w.characters['Alex']['experiences'].append(MemoryRecord(1, 'experience', 'Changed.', 'self'))
        w.run_action_phase()
        old_drain = entry['after_drain']
        self.assertIsNotNone(old_drain)
        w.restart_game()
        w.player_name_input.setText('Bob')
        w.start_game()
        with patch.object(w, 'install_night_schedule') as install:
            w.select_weapon_and_start(self.weapon())
            self.assertEqual(w.phase, 'night_planning')
            self.assertNotIn('Alex', w.characters)
            before = w.run_id, w.round_number, w.identity_state, w.ai_busy
            old_drain()
            self.assertEqual((w.run_id, w.round_number, w.identity_state, w.ai_busy), before)
            install.assert_called_once()

    def test_reset_rejects_pending_worker_without_touching_new_run(self):
        self.voting()
        w = self.window
        release = Event()
        def plan(context, rooms, booking=None, **kwargs):
            release.wait(3)
            return NightPlan(tuple(rooms))
        with patch.object(w.ai_runtime, 'plan_night', side_effect=plan), patch.object(
                w, 'install_night_schedule') as install:
            w.prepare_next_night_plans()
            w.restart_game()
            new_run = w.run_id
            release.set()
            self.wait_until(lambda: not w.active_workers)
            install.assert_not_called()
            self.assertEqual(w.run_id, new_run)
            self.assertEqual(w.round_number, 0)
            self.assertIsNone(w.night_arrivals)
            self.assertIsNone(w._night_plan_prefetch)
