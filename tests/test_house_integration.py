"""Offline production cutaway composition and public knowledge contracts."""
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

import test_runtime_regressions as runtime_fixtures
from test_runtime_regressions import RuntimeRegressionTests
from test_item_integration import ArrivalFixtureRng, keep_completed_night_weapon
from night_arrivals import NightArrivals
import main as game
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel
from PyQt5.QtGui import QFontInfo


class HouseIntegrationTests(unittest.TestCase):
    setUpClass = RuntimeRegressionTests.__dict__['setUpClass']
    def setUp(self):
        runtime_fixtures.RuntimeRegressionTests.setUp(self)
        self.patches.enter_context(patch.object(self.window, "finish_night", side_effect=
            keep_completed_night_weapon(self.window, self.window.finish_night)))
    tearDown = RuntimeRegressionTests.tearDown

    def start_night(self, normal=True, assignments=None, initial_count=1, *, keep_offer=False):
        self.window.show_room_allocations = normal
        self.window.player_name_input.setText("Alex")
        with patch.object(game.NPCItemState, "allocate", return_value=game.NPCItemState()):
            self.window.start_game()
        self.window.selected_weapon = next(w for w in self.window.weapons if w['id'] == 'bare')
        self.window.message_log.show()
        assignments = assignments or {
            "Attic": ["Jerry", "Dave"], "Kitchen": ["Hank", "Owen"],
            "Library": ["Debra"], "Basement": [], "Cellar": [],
        }
        placements = {self.window.body_id(name): room for room, names in assignments.items() for name in names}
        with patch.object(game, "assign_guest_rooms", return_value=placements), patch.object(
                game, "NightArrivals", side_effect=lambda night, planned: NightArrivals(
                    night, planned, rng=ArrivalFixtureRng(), initial_count=min(initial_count, len(planned)), start_minute=1170, gap_minutes=(2, 7), player_start_minute=1185, deadline_minute=1230)):
            self.window.select_weapon_and_start(self.window.selected_weapon)
        if not keep_offer and self.window.item_drafts.pending_offer is not None:
            self.window.skip_item_offer(self.window.item_drafts.pending_offer.offer_id)
        self.window.showNormal()
        self.window.activateWindow()
        self.app.processEvents()

    def test_actual_house_and_sidebar_are_disjoint_at_all_target_sizes(self):
        self.start_night()
        self.window.transcript_button.show()
        for width, height in ((800, 600), (1280, 800), (2560, 1440), (3440, 1440), (800, 600)):
            with self.subTest(size=(width, height)):
                self.window.resize(width, height)
                self.window.position_corner_controls()
                QTest.qWait(10)
                self.assertEqual((self.window.width(), self.window.height()), (width, height))
                view = self.window.house_view
                sidebar = self.window.house_sidebar
                art = view.image_rect.toAlignedRect().translated(view.mapTo(self.window, QPoint()))
                side = sidebar.rect().translated(sidebar.mapTo(self.window, QPoint()))
                control = self.window.transcript_button.geometry()
                timeline = self.window.house_timeline
                timeline_rect = timeline.rect().translated(timeline.mapTo(self.window, QPoint()))
                self.assertTrue(self.window.rect().contains(timeline_rect))
                self.assertLess(timeline_rect.right(), art.left())
                self.assertFalse(timeline_rect.intersects(side))
                self.assertFalse(art.intersects(side))
                self.assertGreaterEqual(side.left() - art.right(), 16)
                self.assertLessEqual(side.left() - art.right(), 28)
                row = self.window.house_row
                row_center = row.mapTo(self.window, row.rect().center()).x()
                self.assertLessEqual(abs(row_center - self.window.rect().center().x()), 1)
                self.assertFalse(control.intersects(side))
                transcript = self.window.transcript_button
                self.assertLessEqual(transcript.height(), 56)
                self.assertLessEqual(transcript.width(), 220)
                self.assertTrue(transcript.isVisible())
                self.assertEqual(transcript.font().pixelSize(), 12)
                self.assertGreaterEqual(transcript.width(), transcript.fontMetrics().horizontalAdvance(transcript.text()) + 20)
                self.assertGreaterEqual(transcript.height(), transcript.fontMetrics().height() + 20)
                self.assertTrue(self.window.rect().contains(art))
                self.assertTrue(self.window.rect().contains(side))
                self.assertIs(view.info_panel.parentWidget(), self.window.house_sidebar_content)
                self.assertIs(self.window.weapon_action_panel.parentWidget(), self.window.night_actions_group)
                self.assertTrue(self.window.night_decision_scroll.isAncestorOf(self.window.weapon_action_panel))
                self.assertIs(self.window.message_log.parentWidget(), self.window.house_timeline)
                view.buttons['library'].setFocus()
                self.app.processEvents()
                self.assertIn('LIBRARY', view.info_title.text())

    def test_short_timeline_fits_its_content_and_instructions_stay_outside_events(self):
        self.start_night()
        self.window.resize(2560, 1440)
        self.app.processEvents()
        self.window.loiter_button.click()
        self.window.loiter_button.click()
        self.app.processEvents()
        log = self.window.message_log
        self.assertIs(log.parentWidget(), self.window.house_timeline)
        self.assertGreater(log.height(), self.window.night_decision_scroll.height())
        self.assertFalse(self.window.house_timeline.isAncestorOf(self.window.night_decision_scroll))
        self.assertTrue(self.window.house_hud.isAncestorOf(self.window.night_decision_scroll))
        self.assertEqual(self.window.house_sidebar.verticalScrollBar().maximum(), 0)
        self.assertEqual(self.window.output_area.verticalScrollBar().maximum(), 0)
        self.assertNotIn("Choose a room in the house.", self.window.output_area.toPlainText())
        self.assertFalse(any("Choose a room in the house." in record.text
                             for record in self.window.history_records))
        self.assertEqual(QFontInfo(self.window.loiter_button.font()).family(),
                         QFontInfo(game.readable_body_font()).family())
        self.assertLess(self.window.arrival_controls.height(), 300)
        choice = self.window.night_wait_picker.cap_button
        self.assertGreaterEqual(choice.height(), choice.fontMetrics().height() + 10)
        bounds = choice.rect().translated(choice.mapTo(self.window.arrival_controls, QPoint()))
        self.assertTrue(self.window.arrival_controls.rect().contains(bounds))
        self.assertLess(self.window.house_view.info_panel.height(), 150)
        with patch.object(self.window, 'run_conversation_loop'):
            self.window.run_conversation_phase()
        self.assertIs(log.parentWidget(), self.window.centralWidget())
        self.assertTrue(self.window.house_timeline.isHidden())
        native_id, geometry = int(self.window.winId()), self.window.geometry()
        self.window.restart_game()
        self.app.processEvents()
        self.assertEqual(int(self.window.winId()), native_id)
        self.assertEqual(self.window.geometry(), geometry)
        self.assertTrue(self.window.menu_widget.isVisible())
        self.assertEqual(self.window.message_log.records, ())

    def test_action_open_initializes_native_room_masks_without_event_dispatch(self):
        self.window.player_name_input.setText("Alex")
        self.window.start_game()
        bare = next(w for w in self.window.weapons if w['id'] == 'bare')
        self.window.select_weapon_and_start(bare)
        view = self.window.house_view
        self.assertGreater(view.width(), 1)
        for room_id, point in (("attic", (530, 250)), ("kitchen", (250, 800)),
                               ("library", (990, 760)), ("basement", (285, 1060)),
                               ("cellar", (1012, 1030))):
            mapped = view.image_transform.map(QPointF(*point)).toPoint()
            button = view.buttons[room_id]
            self.assertTrue(button.hitButton(button.mapFrom(view, mapped)))
            self.assertIs(view.childAt(mapped), button)

    def test_native_masked_click_and_keyboard_use_existing_room_dispatch(self):
        self.start_night()
        view = self.window.house_view
        for room_id, point in (('attic', (530,250)), ('library',(990,760)), ('cellar',(1012,1030))):
            target = view.image_transform.map(QPointF(*point)).toPoint()
            button = view.childAt(target)
            self.assertIs(button, view.buttons[room_id])
            QTest.mouseClick(button, Qt.LeftButton, pos=button.mapFrom(view, target))
            self.assertEqual(self.window.tactical_night.location, view.buttons[room_id].text())
            self.assertIsNone(self.window.draft_page)
        button = view.buttons['kitchen']
        button.setFocus()
        QTest.keyClick(button, Qt.Key_Return)
        self.assertEqual(self.window.tactical_night.location, 'Kitchen')
        self.window.old_crime_scenes = ['Library']
        self.window.night_rooms = tuple(room for room in self.window.night_rooms if room != 'Library')
        self.window.apply_weapon_gating()
        before = (self.window.tactical_night.location, self.window.tactical_night.remaining)
        view.buttons['library'].click()
        self.window.choose_room('Library')
        self.assertEqual((self.window.tactical_night.location, self.window.tactical_night.remaining), before)

    def test_normal_projection_keeps_unobserved_interiors_private(self):
        self.start_night()
        self.assertNotIn('Initial room arrivals;', self.window.output_area.toPlainText())
        self.assertFalse(any('Initial room arrivals;' in r.text for r in self.window.history_records))
        for record in self.window.house_view.observations.values():
            self.assertEqual(record.known_names, ())
            self.assertTrue(record.unknown_remainder)
            self.assertIsNone(record.light_on)
            self.assertIsNone(record.observed_at)

    def test_hard_projection_accessibility_and_render_ignore_hidden_assignments(self):
        self.start_night(normal=False)
        view = self.window.house_view
        view.buttons['library'].setFocus()
        self.app.processEvents()
        before = view.grab().toImage()
        descriptions = [button.accessibleDescription() for button in view.buttons.values()]
        for room in self.window.rooms:
            self.window.room_assignments[room] = ['Private sentinel ' + room]
        self.window.update_room_button_states()
        self.assertEqual(view.grab().toImage(), before)
        self.assertEqual([button.accessibleDescription() for button in view.buttons.values()], descriptions)
        self.assertTrue(all(not r.known_names and r.unknown_remainder for r in view.observations.values()))
        self.assertNotIn('sentinel', view.info_body.text())

    def test_known_empty_resolution_is_public_but_hover_does_not_reveal(self):
        self.start_night(normal=False)
        self.window.house_view.buttons['cellar'].setFocus()
        self.assertTrue(self.window.house_view.observations['cellar'].unknown_remainder)
        self.window.choose_room('Cellar')
        self.assertIsNone(self.window.draft_page)
        self.assertFalse(self.window.house_view.observations['cellar'].unknown_remainder)
        self.assertFalse(self.window.room_buttons['Cellar'].isEnabled())
        self.assertEqual(self.window.house_view.observations['cellar'].known_names, ())
        self.assertNotIn('Cellar', self.window.new_crime_scenes)
        self.assertTrue(self.window.room_buttons_widget.isVisible())

    def test_occupied_target_choice_reveals_only_accepted_room_and_resets_next_night(self):
        self.start_night(normal=False, assignments={
            'Kitchen': ['Jerry', 'Dave'], 'Attic': ['Hank'], 'Library': ['Debra'],
            'Basement': ['Owen'], 'Cellar': [],
        }, initial_count=2)
        self.window.choose_room('Kitchen')
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(self.window.house_view.observations['kitchen'].known_names, ('Jerry', 'Dave'))
        self.assertFalse(self.window.house_view.observations['kitchen'].unknown_remainder)
        self.assertTrue(self.window.house_view.observations['library'].unknown_remainder)
        self.assertEqual(self.window.night_target.count(), 2)
        self.window.run_action_phase()
        self.assertIsNone(self.window.house_view.selected_room)
        self.assertIsNone(self.window.house_view.info_room)
        self.assertNotIn('Jerry', self.window.house_view.info_body.text())
        self.assertTrue(all(not r.known_names and r.unknown_remainder for r in self.window.house_view.observations.values()))
        with patch.object(self.window, 'run_conversation_loop'):
            self.window.run_conversation_phase()
        self.assertEqual(self.window.message_log.maximumHeight(), 16777215)

    def test_reward_continuation_and_stale_callback_preserve_house_boundary(self):
        self.start_night(normal=False, keep_offer=True)
        offer = self.window.item_drafts.pending_offer
        page = self.window.draft_page
        self.window.choose_room('Cellar')
        self.assertIsNone(self.window.night_arrivals.committed_room)
        self.assertEqual(self.window.tactical_night.remaining, 6)
        page.leave_button.click()
        self.assertIsNone(self.window.pending_room_action)
        self.assertTrue(self.window.room_buttons_widget.isVisible())
        self.window.choose_room('Cellar')
        self.assertEqual(self.window.night_arrivals.committed_room, 'Cellar')
        self.assertFalse(self.window.night_arrivals.complete)
        self.assertEqual(self.window.tactical_night.remaining, 5)
        self.assertIsNone(self.window.draft_page)
        self.assertFalse(self.window.house_view.observations['cellar'].unknown_remainder)
        self.assertFalse(self.window.room_buttons['Cellar'].isEnabled())
        self.assertTrue(self.window.room_buttons['Library'].isEnabled())
        before = tuple(self.window.rooms_visited)
        self.window.skip_item_offer(offer.offer_id)
        self.window.choose_item_offer(offer.offer_id, 0)
        self.assertEqual(tuple(self.window.rooms_visited), before)

    def test_action_weapon_description_uses_readable_body_font(self):
        import main
        self.start_night()
        for weapon_id in ("bare", "knife"):
            self.window.selected_weapon = next(w for w in self.window.weapons if w['id'] == weapon_id)
            self.window.build_weapon_action_panel()
            self.app.processEvents()
            description = self.window.weapon_action_panel.findChild(QLabel, "actionWeaponDescription")
            name = self.window.night_weapon_disclosure.toggle
            self.assertEqual(QFontInfo(description.font()).family(), QFontInfo(main.readable_body_font()).family())
            self.assertGreaterEqual(description.font().pixelSize(), 16)
            self.assertEqual(QFontInfo(name.font()).family(), self.window.pixel_font_family)

    def test_victory_directly_from_action_restores_expanded_visible_result(self):
        self.start_night()
        self.window.resize(800, 600)
        QTest.qWait(10)
        self.assertEqual(self.window.phase, "action")
        self.assertIs(self.window.message_log.parentWidget(), self.window.house_timeline)
        for name, character in self.window.characters.items():
            character['alive'] = name == 'Jerry'
        self.assertFalse(self.window.check_victory())
        self.assertTrue(self.window.check_victory(night_complete=True))
        QTest.qWait(10)
        self.assertEqual(self.window.phase, "game_over")
        self.assertTrue(self.window.game_over)
        self.assertEqual(self.window.message_log.maximumHeight(), 16777215)
        self.assertTrue(self.window.result_panel.isVisible())
        self.assertTrue(self.window.room_buttons_widget.isHidden())
        score = self.window.output_area.document().find("Final Score: 4/5")
        self.assertFalse(score.isNull())
        self.assertEqual(self.window.result_panel.stars.score, 4)

    def test_artwork_resource_is_exact_reviewed_asset(self):
        import main
        path = Path(main.resource_path('House_images/house-cutaway-v1.png'))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         '8fff5c8556870953d6e4c5d2934443a9491856339c14b9ef15c71606266610f0')


# Avoid collecting the imported fixture class a second time.
del RuntimeRegressionTests

if __name__ == '__main__':
    unittest.main()
