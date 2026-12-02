"""Actual phase transitions around the final vote, final night and score panel."""
import unittest

from PyQt5.QtCore import QPoint
from PyQt5.QtWidgets import QLabel

import test_item_integration as items
import test_night_arrivals_integration as arrivals
import test_tactical_night_integration as tactical
from items import DraftState


class FinalOutcomeTests(unittest.TestCase):
    setUpClass = items.ItemIntegrationTests.__dict__['setUpClass']
    setUp = items.ItemIntegrationTests.setUp
    tearDown = items.ItemIntegrationTests.tearDown
    weapon = items.ItemIntegrationTests.weapon
    conversation = items.ItemIntegrationTests.conversation
    vote = items.ItemIntegrationTests.vote
    open_night = arrivals.NightArrivalIntegrationTests.open_night
    enter = tactical.TacticalIntegrationTests.enter
    press = tactical.TacticalIntegrationTests.press

    def retain(self, *names):
        for name, data in self.window.characters.items():
            data['alive'] = name in names

    def finish(self):
        self.press('end')
        if self.window.weapon_aftermath_panel is not None and not self.window.weapon_aftermath_panel.isHidden():
            self.window.keep_weapon_button.click()

    def test_penultimate_execution_earns_final_night_and_final_kill(self):
        self.retain('Jerry', 'Dave')
        self.conversation()
        self.vote({'Alex': 'Dave', 'Jerry': 'Dave', 'Dave': 'Jerry'})
        self.assertFalse(self.window.game_over)
        self.assertEqual(self.window.phase, 'voting')
        self.assertFalse(self.window.characters['Dave']['alive'])
        self.assertEqual(self.window.profile.counters['survived_vote'], 1)
        self.window.selected_weapon = self.weapon()
        self.window.item_drafts = DraftState(self.window.player_owner_id, ('banana', 'muffle', 'spare_paper'))
        self.window.start_next_phase()
        self.assertEqual(self.window.phase, 'action')
        offer = self.window.item_drafts.pending_offer
        self.assertIsNotNone(offer)
        self.window.skip_item_offer(offer.offer_id)
        self.enter('Attic')
        self.press('attack')
        self.assertFalse(self.window.characters['Jerry']['alive'])
        self.finish()
        self.assertTrue(self.window.game_over)
        self.assertEqual(self.window.result_panel.stars.score, 5)

    def test_discussion_revolver_leaves_final_night_available(self):
        self.retain('Jerry', 'Dave')
        self.conversation()
        entry = self.window.inventory.grant('revolver')
        self.assertTrue(self.window.use_inventory_item(entry.instance_id, self.window.body_id('Dave')))
        self.assertFalse(self.window.game_over)
        self.assertEqual(self.window.phase, 'conversation')
        self.vote({'Alex': 'NONE', 'Jerry': 'NONE'})
        self.assertFalse(self.window.game_over)
        self.window.start_next_phase()
        self.assertEqual(self.window.phase, 'action')

    def test_single_survivor_escapes_only_when_night_completes(self):
        self.retain('Jerry', 'Dave')
        self.open_night(plan={'Jerry': 'Kitchen', 'Dave': 'Library'})
        self.enter('Kitchen')
        self.press('attack')
        self.assertFalse(self.window.game_over)
        self.assertTrue(self.window.characters['Dave']['alive'])
        self.window.run_conversation_loop.reset_mock()
        self.finish()
        self.assertTrue(self.window.game_over)
        self.window.run_conversation_loop.assert_not_called()
        self.assertEqual(self.window.result_panel.stars.score, 4)
        self.assertIn('Dave', self.window.result_panel.narrative.text())
        self.assertIn('run', self.window.result_panel.narrative.text())

    def test_knife_can_kill_both_final_people_before_escape(self):
        self.retain('Jerry', 'Dave')
        self.open_night(plan={'Jerry': 'Kitchen', 'Dave': 'Library'})
        self.window.selected_weapon = self.weapon('knife')
        self.enter('Kitchen')
        self.press('attack')
        self.assertFalse(self.window.game_over)
        self.enter('Library')
        self.press('attack')
        self.window.run_conversation_loop.reset_mock()
        self.finish()
        self.assertTrue(self.window.game_over)
        self.window.run_conversation_loop.assert_not_called()
        self.assertEqual(self.window.result_panel.stars.score, 5)

    def test_c4_can_kill_both_final_people_at_once(self):
        self.retain('Hank', 'Dave')
        self.open_night(plan={'Hank': 'Kitchen', 'Dave': 'Kitchen'})
        self.window.selected_weapon = self.weapon('c4')
        self.enter('Kitchen')
        self.press('plant')
        self.enter('Attic')
        self.press('detonate')
        self.finish()
        self.assertTrue(self.window.game_over)
        self.assertEqual(self.window.result_panel.stars.score, 5)

    def test_guardian_saved_player_execution_is_not_terminal(self):
        self.retain('Jerry', 'Dave')
        self.conversation()
        entry = self.window.inventory.grant('guardian_angel')
        self.assertTrue(self.window.use_inventory_item(entry.instance_id))
        self.vote({'Alex': 'NONE', 'Jerry': 'Alex', 'Dave': 'Alex'})
        self.assertTrue(self.window.player_alive)
        self.assertFalse(self.window.game_over)

    def test_player_execution_still_ends_run_and_result_restarts_same_window(self):
        self.retain('Jerry', 'Dave')
        self.conversation()
        self.vote({'Alex': 'NONE', 'Jerry': 'Alex', 'Dave': 'Alex'})
        self.assertTrue(self.window.game_over)
        self.assertFalse(self.window.player_alive)
        self.assertEqual(self.window.result_panel.heading.text(), 'Game over')
        native_window = int(self.window.winId())
        self.window.result_panel.play_again.click()
        self.assertEqual(int(self.window.winId()), native_window)
        self.assertEqual(self.window.phase, 'start')
        self.assertTrue(self.window.result_panel.isHidden())

    def test_result_panel_score_and_controls_fit_supported_resolutions(self):
        self.retain()
        self.window.end_game_screen(5)
        self.window.showNormal()
        self.window.setMinimumSize(1, 1)
        self.window.setMaximumSize(16777215, 16777215)
        for width, height in ((1280, 720), (1920, 1080), (2560, 1440)):
            with self.subTest(size=(width, height)):
                self.window.resize(width, height)
                self.app.processEvents()
                panel = self.window.result_panel
                self.assertTrue(panel.isVisible())
                self.assertTrue(self.window.transcript_button.isVisible())
                for child in (panel.heading, panel.narrative, panel.stars, panel.score_label, panel.play_again):
                    rect = child.rect().translated(child.mapTo(self.window, QPoint()))
                    self.assertTrue(self.window.rect().contains(rect))
                self.assertEqual(panel.stars.accessibleName(), 'Final score: 5 out of 5 stars')
                for label in panel.findChildren(QLabel):
                    if label.wordWrap():
                        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
