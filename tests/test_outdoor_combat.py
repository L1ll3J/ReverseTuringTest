"""Outside attacks use actual presence, physical identity and outdoor observations."""
from dataclasses import replace
import unittest

import test_item_integration as fixtures
import test_outdoor_night_world as outdoors
import test_tactical_weapon_contracts as weapons


class OutdoorCombatTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    give = fixtures.ItemIntegrationTests.give
    conversation = fixtures.ItemIntegrationTests.conversation
    opening = outdoors.OutdoorNightWorldTests.opening
    protect = weapons.TacticalWeaponContracts.protect

    def outside(self, weapon='bare'):
        w = self.opening()
        w.night_arrivals.events = tuple(replace(event, minute=event.minute + 60)
                                       for event in w.night_arrivals.events)
        w.selected_weapon = self.weapon(weapon)
        w.refresh_night_actions()
        return w

    def attack(self, target='Hank'):
        w = self.window
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id(target)))
        self.assertEqual(w.night_target.currentData(), w.body_id(target))
        self.assertTrue(w.night_action_buttons['attack'].isEnabled())
        w.night_action_buttons['attack'].click()

    def texts(self, name):
        w = self.window
        return [record.text for record in w.mind_data[w.mind_id(name)]['experiences']]

    def test_bare_attack_outside_uses_actual_eyewitnesses_and_leaves_lawn_open(self):
        w = self.outside()
        self.attack()
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(w.night_attacks[-1]['room'], 'Outside')
        self.assertNotIn('Outside', w.new_crime_scenes)
        self.assertIn(w.body_id('Hank'), w.night_corpses(None))
        self.assertTrue(any('you saw Alex kill Hank in the area outside the house' in text
                            for text in self.texts('Jerry')))
        w.publish_tactical_night()
        self.assertTrue(any("Hank's body was found in the area outside the house" in event.text
                            for event in w.public_events))
        self.assertFalse(any('in the None' in text or 'in the Outside' in text
                             for text in self.texts('Jerry')))

    def check_outdoor_weapon_perspective(self, weapon, cost):
        w = self.outside(weapon)
        self.attack()
        self.assertEqual(w.tactical_night.remaining, 6 - cost)
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertTrue(any('area outside the house' in text for text in self.texts('Jerry')))
        if weapon == 'stopwatch':
            self.assertTrue(any('details are blurred' in text for text in self.texts('Jerry')))
            self.assertFalse(any(record.source == 'hearing' for record in w.characters['Jerry']['experiences']))
        else:
            self.assertTrue(any('you saw Alex kill Hank' in text for text in self.texts('Jerry')))

    def test_pen_keeps_cost_and_outdoor_memory_perspective(self):
        self.check_outdoor_weapon_perspective('pen', 2)

    def test_stopwatch_keeps_cost_and_outdoor_memory_perspective(self):
        self.check_outdoor_weapon_perspective('stopwatch', 2)

    def test_knife_has_direct_outdoor_scream_and_blood_without_indoor_sound_event(self):
        w = self.outside('knife')
        self.attack()
        self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (6, 1142))
        self.assertTrue(w.body_has_night_blood(w.body_id('Alex')))
        self.assertTrue(any('Hank screamed as Alex stabbed them in the area outside the house' in text
                            for text in self.texts('Jerry')))
        self.assertEqual(w._night_sound_receipts, {})
        w.flush_progress()
        self.assertIn('thunder_bottle', w.run_item_pool)

    def test_direct_outdoor_attack_cannot_reach_a_person_inside_the_house(self):
        w = self.outside()
        w._night_outside.remove(w.body_id('Hank'))
        w.room_assignments['Kitchen'].append('Hank')
        self.assertFalse(w.commit_attack('Hank', 'Outside'))
        self.assertTrue(w.characters['Hank']['alive'])
        self.assertEqual(w.night_attacks, [])

    def test_outdoor_target_leaving_before_impact_cannot_be_hit_as_if_still_outside(self):
        w = self.outside('pen')
        body = w.body_id('Hank')
        w.notice_night_event(body, 'depart-before-attack', w._night_world_minute,
                             'Existing observation', must_leave=True, persist=False)
        ticket = next(ticket for ticket in w.night_activity.pending_tickets() if ticket.body_id == body)
        w.night_activity.queue_move(ticket, None, 'Kitchen', w._night_world_minute)
        w.night_activity.acknowledge(ticket)
        self.attack()
        self.assertTrue(w.characters['Hank']['alive'])
        self.assertEqual(w.night_attacks, [])
        self.assertNotIn(body, {body for body, _, _ in w.night_people(None)})

    def test_voodoo_leaves_old_body_outside_without_duplicate_player_presence(self):
        w = self.outside('voodoo')
        old, new = w.body_id('Alex'), w.body_id('Hank')
        self.attack()
        self.assertEqual(w.player_name, 'Hank')
        self.assertEqual(w.tactical_night.remaining, 3)
        self.assertFalse(w.characters['Alex']['alive'])
        people = tuple(body for body, _, _ in w.night_people(None))
        self.assertEqual(people.count(new), 1)
        self.assertNotIn(old, people)
        self.assertNotIn(new, w._night_outside)
        self.assertIn(old, w.night_corpses(None))
        self.assertNotIn('Outside', w.new_crime_scenes)

    def test_guardian_survives_outdoor_voodoo_without_changing_physical_membership(self):
        self.protect('Hank')
        w = self.outside('voodoo')
        old, target = w.body_id('Alex'), w.body_id('Hank')
        self.attack()
        self.assertTrue(w.player_alive)
        self.assertTrue(w.characters['Hank']['alive'])
        self.assertEqual(w.player_name, 'Alex')
        people = tuple(body for body, _, _ in w.night_people(None))
        self.assertEqual(people.count(old), 1)
        self.assertEqual(people.count(target), 1)
        self.assertEqual(w.night_corpses(None), {})
        self.assertTrue(any('A blinding light flashes for a second.' in text for text in self.texts('Jerry')))

    def test_old_body_guardian_keeps_the_exchanged_npc_physically_outside(self):
        self.protect('Alex')
        w = self.outside('voodoo')
        old, new = w.body_id('Alex'), w.body_id('Hank')
        self.attack()
        self.assertEqual(w.player_name, 'Hank')
        self.assertTrue(w.player_alive)
        self.assertTrue(w.characters['Alex']['alive'])
        people = tuple(body for body, _, _ in w.night_people(None))
        self.assertEqual(people.count(old), 1)
        self.assertEqual(people.count(new), 1)
        self.assertIn(old, w._night_outside)
        self.assertNotIn(new, w._night_outside)
        self.assertEqual(w.night_corpses(None), {})

    def test_later_outdoor_arrival_discovers_the_body_without_closing_the_lawn(self):
        w = self.outside()
        body = w.body_id('Jerry')
        w._night_outside.remove(body)
        w.room_assignments['Attic'].append('Jerry')
        w.cancel_planned_arrival(body)
        self.attack()
        self.assertFalse(any("Hank's body lying dead" in text for text in self.texts('Jerry')))
        w.notice_night_event(body, 'return-outside', w._night_world_minute,
                             'Existing observation', persist=False)
        ticket = next(ticket for ticket in w.night_activity.pending_tickets() if ticket.body_id == body)
        transit = w.night_activity.queue_move(ticket, 'Attic', 'Outside', w._night_world_minute)
        w.night_activity.acknowledge(ticket)
        w.advance_reactive_world(transit.arrival_minute, w.finish_tactical_action)
        self.assertIn(body, {body for body, _, _ in w.night_people(None)})
        self.assertTrue(any("Hank's body lying dead in the area outside the house" in text
                            for text in self.texts('Jerry')))
        self.assertNotIn('Outside', w.new_crime_scenes)
        self.assertNotIn(None, w._night_bad_rooms.get(w.mind_id('Jerry'), set()))

    def test_lawn_click_replaces_go_outside_control_and_spends_one_move(self):
        w = self.outside()
        w.room_buttons['Kitchen'].click()
        self.assertEqual(w.tactical_night.location, 'Kitchen')
        self.assertFalse(w.night_action_buttons['go_outside'].isVisible())
        self.assertTrue(w.house_view.outside_button.isEnabled())
        before = w.tactical_night.remaining
        w.house_view.outside_button.click()
        self.assertIsNone(w.tactical_night.location)
        self.assertEqual(w.tactical_night.remaining, before - 1)


if __name__ == '__main__':
    unittest.main()
