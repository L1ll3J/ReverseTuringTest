"""Actual night-ending controls protect remaining choices without nested overlays."""
from unittest.mock import patch
import unittest

import test_item_integration as fixtures
import test_outdoor_night_world as outdoor
from tests.night_wait_helpers import wait_until


class EndNightConfirmationTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = outdoor.OutdoorNightWorldTests.opening

    def exhaust_steps(self, window):
        for room in ('Kitchen', 'Outside', 'Kitchen', 'Outside', 'Library', 'Kitchen'):
            window.tactical_move(room)
        self.assertEqual(window.tactical_night.remaining, 0)
        window.refresh_night_actions()

    def test_end_with_steps_opens_compact_confirmation_and_cancel_spends_nothing(self):
        window = self.opening()
        clock = window.tactical_night
        before = (clock.minute, clock.remaining, tuple(clock.actions))
        window.night_action_buttons['end'].click()
        page = window.end_night_confirmation_page
        self.assertIs(window.overlay_host.current_page, page)
        self.assertIn('6 steps remain', page.remaining_label.text())
        self.app.processEvents()
        self.assertLessEqual(window.overlay_host.width(), 600)
        self.assertLessEqual(window.overlay_host.height(), 350)
        for button in (page.cancel_button, page.confirm_button):
            self.assertLessEqual(button.fontMetrics().horizontalAdvance(button.text()), button.width() - 24)
        page.cancel_button.click()
        self.assertIsNone(window.overlay_host.current_page)
        self.assertIsNone(window.end_night_confirmation_page)
        self.assertEqual((clock.minute, clock.remaining, tuple(clock.actions)), before)
        self.assertFalse(clock.closed)

    def test_confirmation_ends_once_using_the_existing_world_path(self):
        window = self.opening()
        clock = window.tactical_night
        window.night_action_buttons['end'].click()
        page = window.end_night_confirmation_page
        with patch.object(window, 'run_conversation_phase') as morning:
            page.confirm_button.click()
            page.confirmed.emit()
        self.assertTrue(clock.closed)
        morning.assert_called_once()
        self.assertIsNone(window.overlay_host.current_page)

    def test_stale_run_confirmation_cannot_end_a_different_run(self):
        window = self.opening()
        clock = window.tactical_night
        window.night_action_buttons['end'].click()
        page = window.end_night_confirmation_page
        run = window.run_id
        window.run_id = 'a-different-run'
        page.confirm_button.click()
        self.assertFalse(clock.closed)
        self.assertIsNone(window.overlay_host.current_page)
        window.run_id = run

    def test_returning_to_main_menu_retires_the_confirmation(self):
        window = self.opening()
        window.night_action_buttons['end'].click()
        self.assertIsNotNone(window.end_night_confirmation_page)
        window.restart_game()
        self.assertEqual(window.phase, 'start')
        self.assertIsNone(window.overlay_host.current_page)
        self.assertIsNone(window.end_night_confirmation_page)

    def test_no_prompt_when_steps_are_spent_and_no_attack_is_usable(self):
        window = self.opening()
        self.exhaust_steps(window)
        clock = window.tactical_night
        with patch.object(window, 'run_conversation_phase') as morning:
            window.night_action_buttons['end'].click()
        self.assertTrue(clock.closed)
        self.assertIsNone(window.overlay_host.current_page)
        morning.assert_called_once()

    def test_usable_zero_step_knife_attack_still_gets_confirmation(self):
        window = self.opening()
        wait_until(window, max(event.minute for event in window.night_arrivals.events) + 1)
        window.selected_weapon = self.weapon('knife')
        self.exhaust_steps(window)
        self.assertTrue(window.night_action_buttons['attack'].isEnabled())
        window.night_action_buttons['end'].click()
        page = window.end_night_confirmation_page
        self.assertIs(window.overlay_host.current_page, page)
        self.assertEqual(page.remaining_label.text(), 'An attack is still available.')
        page.cancel_button.click()
        self.assertFalse(window.tactical_night.closed)
        self.assertTrue(window.tactical_night.can_perform('attack', weapon_id='knife'))

    def test_usable_item_bonus_attack_at_zero_steps_still_gets_confirmation(self):
        window = self.opening()
        wait_until(window, max(event.minute for event in window.night_arrivals.events) + 1)
        self.exhaust_steps(window)
        window.item_rules._bonus_actions = 1
        window.item_rules._bonus_action_day = window.round_number
        window.refresh_night_actions()
        self.assertFalse(window.night_action_buttons['attack'].isEnabled())
        self.assertTrue(window.night_action_buttons['bonus_attack'].isEnabled())
        window.night_action_buttons['end'].click()
        page = window.end_night_confirmation_page
        self.assertIsNotNone(page)
        self.assertIs(window.overlay_host.current_page, page)
        self.assertEqual(page.remaining_label.text(), 'An attack is still available.')
        page.cancel_button.click()
        self.assertFalse(window.tactical_night.closed)
        self.assertEqual(window.item_rules.bonus_actions, 1)
        self.assertTrue(window.night_action_buttons['bonus_attack'].isEnabled())

    def test_existing_overlay_is_not_replaced_by_an_underlying_end_request(self):
        window = self.opening()
        window.open_inventory()
        page = window.overlay_host.current_page
        clock = window.tactical_night
        window.request_end_night((window.run_id, window.round_number, clock.remaining, clock.location))
        self.assertIs(window.overlay_host.current_page, page)
        self.assertFalse(clock.closed)


if __name__ == '__main__':
    unittest.main()
