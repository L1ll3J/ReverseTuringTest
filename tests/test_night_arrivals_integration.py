"""Offline clock-driven arrivals, information boundaries and physical night controls."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from PyQt5.QtTest import QTest

import test_item_integration as fixtures
import main as game
from items import DraftState
from night_arrivals import NightArrivals
from night_decisions import NightReaction
from npc_items import NPCItemState
from night_time import format_night_time
from unlock_ui import UnlockPage
from tests.night_wait_helpers import wait_until, wait_minutes, end_night


def dismiss_unlocks(fixture):
    while isinstance(fixture.window.overlay_host.current_page, UnlockPage):
        fixture.window.overlay_host.current_page.continue_button.click()
        fixture.app.processEvents()


class ArrivalRng:
    def shuffle(self, values):
        pass

    def randint(self, low, high):
        return low


class NightArrivalIntegrationTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    arm_optional = fixtures.ItemIntegrationTests.arm_optional

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self)
        self.window.npc_items = NPCItemState()

    def open_night(self, *, initial_count=1, normal=True, plan=None, actual_assignment=False, keep_offer=False, settled=False):
        self.window.show_room_allocations = normal
        plan = plan or {'Hank':'Kitchen', 'Dave':'Kitchen', 'Jerry':'Attic', 'Debra':'Library', 'Owen':'Cellar'}
        placements = {self.window.body_id(name): room for name, room in plan.items()}
        self.window.selected_weapon = self.weapon()
        if self.window.item_drafts is None:
            self.window.item_drafts = DraftState(self.window.player_owner_id, ('banana', 'muffle', 'spare_paper'))
        assignment_patch = ({'wraps': game.assign_guest_rooms} if actual_assignment else {'return_value': placements})
        def schedule(night, assigned):
            state = NightArrivals(night, assigned, rng=ArrivalRng(), initial_count=initial_count,
                                  start_minute=1170, gap_minutes=(2, 7), player_start_minute=1185,
                                  deadline_minute=1230)
            if settled:
                # Target and allowance tests start after all physical guest arrivals.
                state.events = tuple(replace(event, minute=1170 + 2 * index)
                                     for index, event in enumerate(state.events))
            return state
        with patch.object(game, 'assign_guest_rooms', **assignment_patch), patch.object(
                game, 'NightArrivals', side_effect=schedule):
            if self.window.phase == 'weapon_select':
                self.window.select_weapon_and_start(self.weapon())
            else:
                self.window.weapon_scroll.hide()
                self.window.run_action_phase()
        if not keep_offer and self.window.item_drafts.pending_offer is not None:
            self.window.skip_item_offer(self.window.item_drafts.pending_offer.offer_id)
        self.window.show()
        self.app.processEvents()
        dismiss_unlocks(self)
        return self.window.night_arrivals

    def enter(self, room, *, settle=True):
        dismiss_unlocks(self)
        self.window.choose_room(room)
        if settle and self.window.item_drafts is not None and self.window.item_drafts.pending_offer is not None:
            self.window.draft_page.leave_button.click()

    def act(self, kind, target=None):
        dismiss_unlocks(self)
        if kind == "end":
            end_night(self.window)
            return
        if target is not None:
            index = self.window.night_target.findData(self.window.body_id(target))
            self.assertGreaterEqual(index, 0)
            self.window.night_target.setCurrentIndex(index)
        self.window.night_action_buttons[kind].click()

    def wait_until(self, minute):
        dismiss_unlocks(self)
        self.assertGreater(minute, self.window.tactical_night.minute)
        wait_until(self.window, minute)

    def equip(self, weapon):
        self.window.selected_weapon = self.weapon(weapon)
        self.window.refresh_night_actions()

    def texts(self, name):
        return [record.text for record in self.window.characters[name]['experiences']]

    def history(self):
        return [record.text for record in self.window.history_records
                if record.round_number == self.window.round_number]

    def test_both_modes_keep_initial_interiors_private_without_count_leak(self):
        state = self.open_night(initial_count=2)
        self.assertEqual(sum(map(len, self.window.room_assignments.values())), 2)
        self.assertTrue(all(not fact.known_names and fact.unknown_remainder
                            for fact in self.window.house_view.observations.values()))
        self.assertEqual(self.window.arrival_clock.text(), '19:45')
        self.assertEqual(self.window.night_step_meter.remaining, 6)
        self.assertEqual(self.window.night_step_meter.accessibleName(), '6 of 6 steps remaining')
        self.assertFalse(self.window.npc_items._photos_by_night)
        state = self.open_night(initial_count=1, normal=False)
        self.assertEqual(state.clock, '19:45')
        self.assertTrue(all(not fact.known_names and fact.unknown_remainder
                            for fact in self.window.house_view.observations.values()))
        self.assertNotIn('Hank', '\n'.join(self.history()))
        self.assertEqual({self.window.night_target.itemData(index)
                          for index in range(self.window.night_target.count())},
                         {event.body_id for event in state.events[state.cursor:]})
        self.assertTrue(self.window.night_target.isVisible())

    def test_wait_advances_five_minutes_and_each_observed_guest_remembers_the_encounter_once(self):
        state = self.open_night(normal=False)
        initial_cursor = state.cursor
        due = [event for event in state.events[initial_cursor:] if event.minute <= 19 * 60 + 50]
        wait_until(self.window, 19 * 60 + 50)
        self.assertEqual(state.cursor, initial_cursor + len(due))
        self.assertEqual(state.clock, '19:50')
        self.assertEqual(self.window.tactical_night.remaining, 6)
        self.assertFalse(self.window.house_view.observations['kitchen'].known_names)
        self.assertTrue(self.window.house_view.observations['kitchen'].unknown_remainder)
        for event in due:
            name = self.window.label_for_body(event.body_id)
            own = f'At {event.time}, you entered the {event.room}.'
            outside = f'At {format_night_time(event.minute - 1)}, you saw Alex outside the house.'
            threshold = (f'At {format_night_time(event.minute - 1)}, you saw {name} '
                         'enter the house through the front door.')
            self.assertEqual(self.history().count(threshold), 1)
            self.assertNotIn(f'At {event.time}, {name} entered the {event.room}.', self.history())
            self.assertEqual(self.texts(name).count(own), 1)
            self.assertEqual(self.texts(name).count(outside), 1)
            before = tuple(self.texts(name))
            self.window.apply_arrival(event)
            self.assertEqual(tuple(self.texts(name)), before)
        waits = [text for text in self.history() if text.startswith('You waited from ')]
        self.assertTrue(waits[0].startswith('You waited from 19:45 to '))
        self.assertTrue(waits[-1].endswith('to 19:50.'))

    def test_initial_guests_remember_their_actual_entry_in_both_modes(self):
        for normal in (True, False):
            with self.subTest(normal=normal):
                state = self.open_night(initial_count=2, normal=normal)
                for event in state.initial:
                    mind = self.window.identity_state.mind_for_body(event.body_id)
                    memories = [record for record in self.window.mind_data[mind]['experiences']
                                if record.round_number == state.night]
                    first, second = state.initial
                    expected = ([f'At {first.time}, you entered the Kitchen.',
                                 f'At {second.time}, you saw Dave enter the Kitchen.'] if event is first else
                                [f'At {second.time}, you entered the Kitchen.',
                                 f'At {second.time}, Hank was already in the Kitchen when you entered.'])
                    start, *entries = memories
                    self.assertEqual(start.source, 'self')
                    self.assertTrue(start.text.startswith('At 19:30, you were outside the house with '))
                    self.assertEqual([record.text for record in entries], expected)
                    self.assertTrue(all(record.source == 'eyewitness' for record in entries))
                    before = tuple(memories)
                    self.window.apply_arrival(event, observed=normal)
                    self.assertEqual(tuple(record for record in self.window.mind_data[mind]['experiences']
                                           if record.round_number == state.night), before)

    def test_room_entry_has_no_reward_and_does_not_attack_or_finish_all_arrivals(self):
        state = self.open_night(normal=False)
        self.enter('Kitchen', settle=False)
        self.assertEqual(state.committed_room, 'Kitchen')
        self.assertEqual(self.window.tactical_night.location, 'Kitchen')
        self.assertFalse(state.complete)
        self.assertIsNone(self.window.pending_room_action)
        self.assertEqual(self.window.night_attacks, [])
        self.assertTrue(self.window.characters['Hank']['alive'])
        self.assertTrue(self.window.characters['Dave']['alive'])
        self.assertTrue(self.window.house_view.observations['attic'].unknown_remainder)
        self.assertFalse(self.window.house_view.observations['attic'].known_names)
        self.assertNotIn('Jerry entered', '\n'.join(self.history()))
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(self.window.phase, 'action')
        self.assertEqual(self.window.night_attacks, [])

    def test_camera_on_clock_records_actual_human_room_and_photographer_experience(self):
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        state = self.open_night(normal=False)
        self.enter('Attic')
        self.assertNotIn(state.night, self.window.npc_items._photos_by_night)
        self.wait_until(19 * 60 + 54)
        photo, = self.window.npc_items._photos_by_night[state.night]
        self.assertEqual(set(photo.occupants), {'Alex','Jerry'})
        self.assertEqual(set(photo.occupant_body_ids), {self.window.body_id(name) for name in photo.occupants})
        self.assertEqual(photo.capture_stage, 'night_clock')
        self.assertEqual(photo.captured_at, '19:54')
        self.assertTrue(any('you took a photograph' in text for text in self.texts('Jerry')))
        self.assertTrue(any('you saw Jerry take a photograph' in text for text in self.history()))
        self.assertEqual(self.window.night_attacks, [])
        wait_minutes(self.window, 5)
        self.assertIs(self.window.npc_items._photos_by_night[state.night][0], photo)

    def test_human_possessing_camera_body_cannot_take_automatic_npc_photo(self):
        self.conversation()
        self.window.npc_items = NPCItemState({'Hank':'camera'})
        self.window.exchange_player_mind(self.window.body_id('Hank'))
        self.window.run_action_phase()
        self.enter('Kitchen')
        self.act('end')
        self.assertEqual(self.window.player_name, 'Hank')
        self.assertFalse(self.window.npc_items._photos_by_night.get(self.window.round_number, ()))
        self.assertEqual(dict(self.window.npc_items.equipment), {'Hank':'camera'})

    def test_midnight_voodoo_possession_cancels_the_targets_later_automatic_photo(self):
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        state = self.open_night(normal=False)
        self.equip('voodoo')
        self.wait_until(19 * 60 + 49)
        self.enter('Attic')
        self.act('attack', 'Jerry')
        self.assertEqual(self.window.player_name, 'Jerry')
        self.assertFalse(self.window.npc_items._photos_by_night.get(state.night, ()))
        self.assertEqual(self.window.tactical_night.location, 'Attic')
        self.assertEqual([attack['corpse_name'] for attack in self.window.night_attacks], ['Alex'])

    def test_solo_trap_then_flight_tells_actual_copresent_guests_and_photo_uses_new_room(self):
        self.conversation()
        self.arm_optional('booby_trap', room='Attic')
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        state = self.open_night(initial_count=2, normal=False, plan={
            'Dave':'Attic', 'Hank':'Kitchen', 'Jerry':'Attic', 'Debra':'Library', 'Owen':'Cellar'})
        self.assertFalse(self.window.characters['Dave']['alive'])
        self.assertNotIn('Dave', '\n'.join(self.history()))
        report = ('At 19:47, I found Dave\'s body torn apart in the Attic, '
                  'with blood and scattered remains across the floor.')
        spoken = set()
        def react(context, situation, **kwargs):
            if situation.must_leave:
                return NightReaction('leave', situation.destinations, None)
            if context.character == 'Jerry' and situation.room == 'Kitchen' and not spoken:
                spoken.add('Jerry')
                return NightReaction('stay', (), report)
            return NightReaction('stay', (), None)
        self.stack.enter_context(patch.object(self.window.ai_runtime, 'react_night', side_effect=react))
        self.enter('Kitchen')
        self.wait_until(19 * 60 + 50)
        self.assertEqual(self.window.room_assignments['Attic'], ['Dave'])
        self.assertEqual(self.window.room_assignments['Kitchen'], ['Hank','Jerry'])
        self.assertEqual(len(self.window.item_deaths), 1)
        discoverer = self.window.characters['Jerry']['experiences']
        recipient = self.window.characters['Hank']['experiences']
        self.assertTrue(any('you recognised Dave; their body had been torn apart.' in record.text for record in discoverer))
        departure = 'At 19:48, you left the Attic and headed towards Kitchen.'
        arrival = 'At 19:49, you entered the Kitchen.'
        self.assertEqual([record.text for record in discoverer].count(departure), 1)
        self.assertEqual([record.text for record in discoverer].count(arrival), 1)
        self.assertTrue(any('Hank was already in the Kitchen' in record.text for record in discoverer))
        self.assertTrue(any('Alex was already in the Kitchen' in record.text for record in discoverer))
        self.assertFalse(any('Dave was already' in record.text for record in discoverer))
        heard, = (record for record in recipient if record.source == 'room_speech' and 'Jerry said' in record.text)
        self.assertEqual(heard.text, f'At 19:49, Jerry said in the Kitchen: "{report}"')
        self.assertTrue(any(record.source == 'room_speech' and record.text ==
                            f'At 19:49, you said in the Kitchen: "{report}"' for record in discoverer))
        self.assertFalse(any(report in text or 'Jerry said in the Kitchen' in text
                             for name in ('Debra','Owen') for text in self.texts(name)))
        self.wait_until(19 * 60 + 54)
        photo, = self.window.npc_items._photos_by_night[state.night]
        self.assertEqual(set(photo.occupants), {'Alex','Hank','Jerry'})
        self.assertEqual(photo.room, 'Kitchen')
        self.assertEqual(photo.captured_at, '19:54')
        self.assertEqual(photo.corpses, ())
        self.assertNotIn('Dave', photo.occupants)
        self.assertFalse(self.window.house_view.observations['attic'].known_names)
        self.assertIn('Dave', self.window.night_weapon_targets())
        self.assertEqual(self.window.night_target.findData(self.window.body_id('Dave')), -1)
        self.assertEqual({self.window.night_target.itemData(index)
                          for index in range(self.window.night_target.count())},
                         {self.window.body_id('Hank'), self.window.body_id('Jerry')})
        before = (tuple(discoverer), tuple(recipient))
        self.window.apply_arrival(state.events[2])
        self.assertEqual((tuple(discoverer), tuple(recipient)), before)
        mind = self.window.mind_id('Hank')
        self.window.exchange_player_mind(self.window.body_id('Hank'))
        self.assertIs(self.window.characters['Alex']['experiences'], self.window.mind_data[mind]['experiences'])

    def test_capacity_pressure_reopens_oldest_minimum_before_reservations(self):
        self.window.old_crime_scenes = ['Kitchen','Attic','Basement','Library']
        state = self.open_night(actual_assignment=True)
        self.assertTrue(all(room in self.window.night_rooms for room in state.destinations.values()))
        self.assertTrue(all(sum(value == room for value in state.destinations.values()) <= 2
                            for room in self.window.night_rooms))
        self.assertEqual(self.window.old_crime_scenes, ['Basement','Library'])
        self.assertEqual(self.window.night_rooms, ('Attic','Kitchen','Cellar'))
        self.assertTrue(self.window.room_buttons['Kitchen'].isEnabled())
        self.assertFalse(self.window.room_buttons['Basement'].isEnabled())

    def test_reservation_follows_its_mind_after_a_body_exchange(self):
        self.conversation()
        old_player_body, old_dave_body = self.window.body_id('Alex'), self.window.body_id('Dave')
        entry = self.window.inventory.grant('room_reservation')
        self.assertTrue(self.window.use_inventory_item(entry.instance_id, old_dave_body, room_id='Attic'))
        self.window.exchange_player_mind(old_dave_body)
        with patch.object(game, 'NightArrivals', side_effect=lambda night, assigned: NightArrivals(
                night, assigned, rng=ArrivalRng(), initial_count=1, start_minute=1170, gap_minutes=(2, 7), player_start_minute=1185, deadline_minute=1230)):
            self.window.run_action_phase()
        state = self.window.night_arrivals
        self.assertEqual(state.destinations[old_player_body], 'Attic')
        self.assertNotIn(old_dave_body, state.destinations)
        event = next(event for event in state.events if event.body_id == old_player_body)
        self.act('end')
        mind = self.window.identity_state.mind_for_body(old_player_body)
        expected = f'At {event.time}, you entered the Attic.'
        self.assertEqual([record.text for record in self.window.mind_data[mind]['experiences']].count(expected), 1)
        self.assertNotEqual(mind, self.window.player_owner_id)
        self.assertNotIn(expected, self.history())

    def test_unseen_late_arrival_is_known_only_to_actual_copresent_guests(self):
        state = self.open_night(normal=False, plan={
            'Dave':'Kitchen', 'Jerry':'Kitchen', 'Hank':'Attic', 'Debra':'Library', 'Owen':'Cellar'})
        early, late = state.events[:2]
        self.enter('Basement')
        self.wait_until(late.minute)
        self.assertEqual([text for text in self.texts('Dave') if 'Kitchen' in text],
                         [f'At {early.time}, you entered the Kitchen.',
                          f'At {late.time}, you saw Jerry enter the Kitchen.'])
        self.assertEqual([text for text in self.texts('Jerry') if 'Kitchen' in text],
                         [f'At {late.time}, you entered the Kitchen.',
                          f'At {late.time}, Dave was already in the Kitchen when you entered.'])
        self.assertTrue(self.texts('Jerry')[0].startswith(f'At {early.time}, you were outside the house'))
        self.assertFalse(any(early.time in record.text and record.source == 'eyewitness'
                             for record in self.window.characters['Jerry']['experiences']))
        self.assertFalse(any('Kitchen' in text for text in self.texts('Hank')))
        self.assertFalse(any('Jerry entered' in text for text in self.history()))
        before = tuple(self.texts('Dave')), tuple(self.texts('Jerry'))
        self.window.apply_arrival(late)
        self.assertEqual((tuple(self.texts('Dave')), tuple(self.texts('Jerry'))), before)

    def test_player_entry_time_precedes_later_arrivals_and_is_recorded_once(self):
        state = self.open_night(normal=False)
        late = state.events[state.cursor]
        self.enter('Kitchen', settle=False)
        entered_at = state.clock
        self.assertEqual(state.clock, '19:46')
        self.wait_until(late.minute)
        self.assertIn(f'At {late.time}, Alex was already in the Kitchen when you entered.', self.texts('Dave'))
        self.assertIn(f'At {entered_at}, you saw Alex enter the Kitchen.', self.texts('Hank'))
        expected = f'At {entered_at}, you entered the Kitchen.'
        self.assertEqual(self.history().count(expected), 1)
        self.assertLess(self.history().index(expected), self.history().index(f'At {late.time}, Dave entered the Kitchen.'))
        self.window.choose_room('Kitchen')
        self.assertIsNone(self.window.draft_page)
        self.window.choose_room('Kitchen')
        self.assertEqual(self.history().count(expected), 1)
        self.assertEqual(self.window.tactical_night.remaining, 5)

    def test_wait_intervals_keep_start_and_end_times_and_stale_control_cannot_repeat(self):
        self.open_night(normal=False)
        clock = self.window.tactical_night
        old = (self.window.run_id, self.window.round_number, clock.remaining, clock.location)
        wait_until(self.window, 19 * 60 + 50)
        before = tuple(self.history())
        self.window.tactical_action('wait', old)
        self.assertEqual(tuple(self.history()), before)
        wait_until(self.window, 19 * 60 + 55)
        intervals = [text for text in self.history() if text.startswith('You waited from ')]
        self.assertTrue(intervals)
        self.assertEqual(len(intervals), len(set(intervals)))
        self.assertTrue(intervals[0].startswith('You waited from 19:45 to '))
        self.assertTrue(intervals[-1].endswith('to 19:55.'))
        for previous, following in zip(intervals, intervals[1:]):
            self.assertEqual(previous[-6:-1], following[16:21])
        self.assertEqual(clock.remaining, 6)
        self.assertFalse(any('Alex was already' in text for text in self.texts('Dave')))

    def test_entry_encounters_follow_experiencing_mind_and_keep_captured_appearance(self):
        state = self.open_night(normal=False)
        mind, body = self.window.mind_id('Hank'), self.window.body_id('Hank')
        self.window.identity_state = self.window.identity_state.clone_appearance(
            self.window.body_id('Dave'), self.window.body_id('Debra'))
        event = state.events[state.cursor]
        wait_until(self.window, event.minute)
        observation = next(record for record in self.window.mind_data[mind]['experiences']
                           if record.text == f'At {event.time}, you saw Debra enter the Kitchen.')
        self.window.exchange_player_mind(body)
        self.assertIn(observation, self.window.mind_data[mind]['experiences'])
        self.assertIs(self.window.characters['Alex'], self.window.mind_data[mind])
        self.assertNotIn(observation.text, self.history())

    def test_due_curse_resolves_before_any_arrival_is_scheduled(self):
        self.conversation()
        self.arm_optional('occult_ritual', target='Dave')
        target = self.window.body_id('Dave')
        self.window.round_number = 2
        state = self.open_night(actual_assignment=True)
        self.assertFalse(self.window.characters['Dave']['alive'])
        self.assertNotIn(target, state.destinations)
        self.assertFalse(any(event.body_id == target for event in state.events))
        self.assertEqual(self.window.night_attacks, [])

    def test_waiting_controls_remain_visible_in_decision_area_at_small_and_large_sizes(self):
        self.open_night(normal=False)
        for width, height in ((800,600), (1280,800), (2560,1440)):
            self.window.resize(width, height)
            self.window.position_corner_controls()
            self.app.processEvents()
            QTest.qWait(10)
            viewport, control = self.window.night_decision_scroll.viewport(), self.window.loiter_button
            point = control.mapTo(viewport, control.rect().topLeft())
            self.assertGreaterEqual(point.x(), 0)
            self.assertGreaterEqual(point.y(), 0)
            self.assertLessEqual(point.x() + control.width(), viewport.width())
            self.assertLessEqual(point.y() + control.height(), viewport.height())
            self.assertGreaterEqual(control.height(), control.fontMetrics().height() + 10)
            self.assertTrue(control.isEnabled())

    def hidden_dead_target_night(self, weapon='blackmagic'):
        self.conversation()
        self.arm_optional('booby_trap', room='Attic')
        self.open_night(initial_count=1, normal=False, settled=True, plan={
            'Dave':'Attic', 'Hank':'Kitchen', 'Jerry':'Library', 'Debra':'Basement', 'Owen':'Cellar'})
        self.assertFalse(self.window.characters['Dave']['alive'])
        self.assertIn('Dave', self.window.night_weapon_targets())
        self.equip(weapon)

    def test_hidden_dead_actor_is_not_disclosed_by_outside_tactical_target_control(self):
        self.hidden_dead_target_night()
        self.assertEqual(self.window.night_target.count(), 1)
        self.assertIsNone(self.window.night_target.currentData())
        self.assertFalse(self.window.night_target.isVisible())
        self.assertTrue(self.window.night_action_buttons['attack'].isHidden())
        self.assertNotIn('trap: Dave died.', '\n'.join(self.history()))

    def test_hidden_dead_actor_is_not_a_remote_target_when_entering_another_room(self):
        self.hidden_dead_target_night()
        self.enter('Kitchen')
        self.assertEqual(self.window.night_target.count(), 2)
        self.assertIsNone(self.window.night_target.currentData())
        self.assertGreaterEqual(self.window.night_target.findData(self.window.body_id('Hank')), 0)
        self.assertEqual(self.window.night_target.findData(self.window.body_id('Dave')), -1)
        self.assertEqual(self.window.night_attacks, [])
        self.assertTrue(self.window.night_action_buttons['attack'].isHidden())
        self.assertNotIn('Dave', '\n'.join(self.history()))

    def test_dark_magic_requires_two_actual_copresent_people_and_actor_then_flees(self):
        self.open_night(normal=False, settled=True)
        self.equip('blackmagic')
        self.enter('Kitchen')
        self.window.night_controlled.setCurrentIndex(
            self.window.night_controlled.findData(self.window.body_id('Dave')))
        self.act('attack', 'Hank')
        attack, = self.window.night_attacks
        self.assertEqual((attack['attacker_label'], attack['target_label']), ('Dave','Hank'))
        self.assertFalse(self.window.characters['Hank']['alive'])
        self.assertNotIn('Dave', self.window.room_assignments['Kitchen'])
        self.assertEqual(self.window.tactical_night.remaining, 3)
        self.wait_until(19 * 60 + 50)
        self.assertIn('Dave', self.window.room_assignments['Attic'])
        self.assertEqual(self.window.tactical_night.location, 'Kitchen')
        self.assertTrue(any('compelled by Alex' in text for text in self.texts('Dave')))
        self.assertIn('At 19:49, you left the Kitchen and headed towards Attic.', self.texts('Dave'))
        self.assertIn('At 19:50, you entered the Attic.', self.texts('Dave'))
        self.assertEqual(self.window.tactical_night.remaining, 3)

    def test_entering_a_room_with_hidden_trap_corpse_does_not_offer_a_dead_attack_target(self):
        self.hidden_dead_target_night('knife')
        self.enter('Kitchen')
        self.act('attack', 'Hank')
        self.enter('Attic')
        self.assertEqual([attack['target_label'] for attack in self.window.night_attacks], ['Hank'])
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.night_target.findData(self.window.body_id('Dave')), -1)
        self.assertEqual(self.window.night_target.count(), 0)
        self.assertFalse(self.window.night_action_buttons['attack'].isVisible())
        self.assertEqual(len(self.window.item_deaths), 1)
        self.assertTrue(any('found Dave' in text for text in self.history()))

    def test_knife_second_physical_room_has_no_reward_and_actual_blood(self):
        self.open_night(normal=False, settled=True)
        self.equip('knife')
        self.enter('Attic')
        self.act('attack', 'Jerry')
        self.enter('Kitchen', settle=False)
        self.assertIsNone(self.window.item_drafts.pending_offer)
        self.assertEqual(self.window.item_drafts.seen_nights, {self.window.round_number})
        self.act('attack', 'Hank')
        self.assertEqual([attack['target_label'] for attack in self.window.night_attacks], ['Jerry','Hank'])
        self.assertTrue(self.window.characters['Dave']['alive'])
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.remaining, 4)

    def test_both_modes_keep_unseen_deaths_in_the_players_known_roster(self):
        self.open_night(normal=True, settled=True)
        w = self.window
        dave = w.body_id('Dave')
        self.assertIn(dave, w._night_known_alive_bodies)
        w.characters['Dave']['alive'] = False
        for normal in (True, False):
            w.show_room_allocations = normal
            self.assertIn('Dave', w.night_weapon_targets())
        w.observe_night_death(dave)
        self.assertNotIn('Dave', w.night_weapon_targets())

    def test_remote_trap_death_stays_unknown_until_the_player_discovers_the_body(self):
        self.conversation()
        self.arm_optional('booby_trap', room='Attic')
        self.open_night(initial_count=1, normal=False, plan={
            'Hank':'Kitchen', 'Dave':'Attic', 'Jerry':'Library', 'Debra':'Basement', 'Owen':'Cellar'})
        self.assertIn('Dave', self.window.night_weapon_targets())
        wait_minutes(self.window, 5)
        self.assertFalse(self.window.characters['Dave']['alive'])
        self.assertIn('Dave', self.window.night_weapon_targets())
        self.enter('Attic')
        self.assertTrue(any('found Dave' in text for text in self.history()))
        self.assertNotIn('Dave', self.window.night_weapon_targets())

    def test_bonus_new_room_has_no_reward_or_restarted_arrivals_or_photos(self):
        self.conversation()
        self.arm_optional('watch_this_drive', target='Hank')
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        state = self.open_night(settled=True)
        self.enter('Kitchen')
        self.act('attack', 'Hank')
        self.assertEqual(self.window.item_rules.bonus_actions, 1)
        cursor, events = state.cursor, state.events
        photo, = self.window.npc_items._photos_by_night[state.night]
        self.enter('Attic', settle=False)
        self.assertIsNone(self.window.item_drafts.pending_offer)
        self.assertIsNone(self.window.draft_page)
        self.act('bonus_attack', 'Jerry')
        self.assertEqual(self.window.item_rules.bonus_actions, 0)
        self.assertEqual(self.window.night_attacks[-1]['weapon_id'], 'bare')
        self.enter('Kitchen')
        self.assertIsNone(self.window.item_drafts.pending_offer)
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(state.cursor, cursor)
        self.assertEqual(state.events, events)
        self.assertIs(self.window.npc_items._photos_by_night[state.night][0], photo)
