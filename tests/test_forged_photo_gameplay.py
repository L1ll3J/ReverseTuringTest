"""Offline compilation delivery and genuine Camera challenge regressions."""
from dataclasses import replace
from threading import Event
from time import monotonic
import unittest
from unittest.mock import patch

from PyQt5.QtTest import QTest
from ai_context import render_character_context
from ai_runtime import AIRequestError
from forged_photo import CompiledPhotograph, scene_digest
from npc_items import NPCItemState
from night_arrivals import NightArrivals
import main as game
import test_item_integration as item_fixtures
import test_love_potion_integration as love
import test_night_behavior as night
import test_catalogue_gameplay as catalogue


class PhotographGameplayTests(unittest.TestCase):
    setUpClass = love.LovePotionIntegrationTests.__dict__['setUpClass']
    setUp = love.LovePotionIntegrationTests.setUp
    tearDown = love.LovePotionIntegrationTests.tearDown

    def compiled(self, scene):
        return CompiledPhotograph('Dave stands beside a table in the Kitchen.', ('Dave',), ('Kitchen',), scene_digest(scene))

    def wait_until(self, condition):
        deadline = monotonic() + 4
        while not condition() and monotonic() < deadline:
            QTest.qWait(5)
        self.assertTrue(condition())

    def test_compiler_failure_preserves_inventory_then_real_worker_retry_consumes_once(self):
        window = self.window
        entry = window.inventory.grant('deepfake_photo')
        scene = 'source-private-sentinel: Dave at a table.'
        with patch.object(window.ai_runtime, 'compile_photograph', side_effect=[AIRequestError('Retry compilation'), self.compiled(scene)]) as compiler:
            self.assertTrue(window.use_inventory_item(entry.instance_id, message=scene, activation_id='photo'))
            self.wait_until(lambda: window.retry_action is not None and not window.ai_busy)
            self.assertIn(entry, window.inventory.entries)
            self.assertFalse(getattr(window, '_prepared_photographs', {}))
            window.retry_action()
            self.wait_until(lambda: entry not in window.inventory.entries)
            self.assertEqual(compiler.call_count, 2)
        self.assertEqual(len(window._prepared_photographs), 1)
        self.assertFalse(any('source-private-sentinel' in record.text for record in window.public_events))
        self.assertNotIn('source-private-sentinel', render_character_context(window.build_character_context('Dave')))

    def test_lost_delivery_reuses_typed_result_and_morning_artifact_publishes_once(self):
        window = self.window
        entry = window.inventory.grant('deepfake_photo')
        scene = 'UNTRUSTED-SOURCE-SENTINEL; Dave at a table.'
        with patch.object(window, 'start_ai_request') as request, patch.object(window.ai_runtime, 'compile_photograph', return_value=self.compiled(scene)) as compiler:
            self.assertTrue(window.use_inventory_item(entry.instance_id, message=scene, activation_id='photo'))
            operation, ready = request.call_args.args[:2]
            first = operation()
            self.assertIs(operation(), first)
            compiler.assert_called_once()
            self.assertIn(entry, window.inventory.entries)
            cast, rooms = compiler.call_args.args[1:]
            self.assertIsInstance(cast, tuple)
            self.assertEqual(set(rooms), set(window.night_rooms))
            self.assertNotIn('experiences', repr(compiler.call_args))
            ready(first)
            ready(first)
            self.assertNotIn(entry, window.inventory.entries)
            self.assertEqual(window.items_used, 1)
        original = tuple(window.characters['Dave']['experiences'])
        window.publish_prepared_photographs()
        self.assertFalse(any('found this morning' in record.text for record in window.public_events))
        window.round_number = 2
        window.run_conversation_phase()
        window.run_conversation_phase()
        photos = [record.text for record in window.public_events if 'found this morning' in record.text]
        self.assertEqual(len(photos), 1)
        self.assertIn('Dave stands beside a table', photos[0])
        self.assertNotIn('genuine', photos[0])
        self.assertNotIn('forged', photos[0])
        self.assertNotIn('UNTRUSTED', photos[0])
        self.assertEqual(tuple(window.characters['Dave']['experiences']), original)
        self.assertIn(photos[0], render_character_context(window.build_character_context('Dave')))

    def test_stale_compiler_delivery_cannot_consume_item(self):
        window = self.window
        entry = window.inventory.grant('deepfake_photo')
        scene = 'Dave at a table.'
        with patch.object(window, 'start_ai_request') as request, patch.object(window.ai_runtime, 'compile_photograph', return_value=self.compiled(scene)):
            window.use_inventory_item(entry.instance_id, message=scene, activation_id='photo')
            operation, ready = request.call_args.args[:2]
            compiled = operation()
            window.round_number += 1
            ready(compiled)
            self.assertIn(entry, window.inventory.entries)
            self.assertFalse(getattr(window, '_prepared_photographs', {}))

    def test_actual_worker_ignores_result_after_phase_changes(self):
        window = self.window
        entry = window.inventory.grant('deepfake_photo')
        scene = 'Dave at a table.'
        entered, release = Event(), Event()

        def compile_scene(*args, **kwargs):
            entered.set()
            release.wait(3)
            return self.compiled(scene)

        with patch.object(window.ai_runtime, 'compile_photograph', side_effect=compile_scene):
            window.use_inventory_item(entry.instance_id, message=scene, activation_id='photo')
            self.wait_until(entered.is_set)
            window.phase = 'weapon_select'
            release.set()
            self.wait_until(lambda: not window.active_workers)
        self.assertIn(entry, window.inventory.entries)
        self.assertFalse(getattr(window, '_prepared_photographs', {}))
        self.assertIsInstance(window._compiled_photographs['photo']['compiled'], CompiledPhotograph)

    def test_invalid_source_or_wrong_phase_never_submits_compilation(self):
        window = self.window
        entry = window.inventory.grant('deepfake_photo')
        with patch.object(window, 'start_ai_request') as request:
            for scene in ('', 'x' * 2001):
                self.assertFalse(window.use_inventory_item(entry.instance_id, message=scene))
            request.assert_not_called()
        self.assertIn(entry, window.inventory.entries)


class CameraChallengeTests(unittest.TestCase):
    setUpClass = night.NightBehaviorTests.__dict__['setUpClass']
    setUp = night.NightBehaviorTests.setUp
    tearDown = night.NightBehaviorTests.tearDown
    weapon = night.NightBehaviorTests.weapon
    action = night.NightBehaviorTests.action
    def open_night(self):
        # Hank arrives at 19:46 and takes his photo at 19:51, after player entry.
        with patch.object(game, 'NightArrivals', side_effect=lambda day, assignments: NightArrivals(
                day, assignments, rng=item_fixtures.ArrivalFixtureRng(), initial_count=1,
                start_minute=1183, gap_minutes=(1, 1), player_start_minute=1185,
                deadline_minute=1230)):
            return night.NightBehaviorTests.open_night(self)

    enter = night.NightBehaviorTests.enter
    vote = catalogue.CatalogueGameplayTests.vote

    def photograph_and_kill(self):
        window = self.window
        window.npc_items = NPCItemState({'Hank': 'camera'})
        self.open_night()
        self.enter('Kitchen')
        self.action('wait')
        photo, = window.npc_items.photos_for_night(window.round_number)
        self.assertEqual(photo.player_body_id, window.body_id(window.player_name))
        self.assertIn(window.body_id('Dave'), photo.occupant_body_ids)
        self.action('attack', 'Dave')
        return window, photo

    def test_actual_photo_before_kill_then_actual_survived_vote_awards_once(self):
        window, photo = self.photograph_and_kill()
        self.assertIn(window.round_number, window.catalogue_progress._camera_victim_days)
        self.action('end')
        if window.player_reply_required():
            window.interject_input.setText('I was in the Kitchen.')
            window.send_interjection()
        self.assertFalse(window.player_reply_required())
        with patch.object(window, 'queue_progress') as progress:
            self.vote()
        self.assertEqual([call.args for call in progress.call_args_list].count(('survived_camera_victim_vote',)), 1)

    def test_kill_before_capture_cannot_qualify_from_later_photo(self):
        window = self.window
        window.npc_items = NPCItemState({'Hank': 'camera'})
        self.open_night()
        self.enter('Kitchen')
        self.action('attack', 'Hank')
        self.assertFalse(window.catalogue_progress._camera_victim_days)
        self.assertFalse(window.npc_items.photos_for_night(window.round_number))

    def test_body_provenance_and_capture_time_are_required(self):
        window, photo = self.photograph_and_kill()
        for wrong in (replace(photo, player_body_id=None), replace(photo, occupant_body_ids=(window.body_id('Dave'),)),
                      replace(photo, captured_at='23:59')):
            window.catalogue_progress._camera_victim_days.clear()
            with patch.object(window.npc_items, 'photos_for_night', return_value=(wrong,)):
                window.record_camera_kill(window.body_id('Dave'))
            self.assertFalse(window.catalogue_progress._camera_victim_days)


if __name__ == '__main__':
    unittest.main()
