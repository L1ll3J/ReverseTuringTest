"""Actual attacks reveal only local evidence and eligible audible kills."""
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_night_arrivals_integration as arrivals
import test_tactical_weapon_contracts as weapons
from night_perceptions import SoundKind


class NightEvidenceGameplayTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    give = fixtures.ItemIntegrationTests.give
    conversation = fixtures.ItemIntegrationTests.conversation
    open_night = arrivals.NightArrivalIntegrationTests.open_night
    protect = weapons.TacticalWeaponContracts.protect

    def night(self, weapon='knife'):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        w.selected_weapon = self.weapon(weapon)
        w.refresh_night_actions()
        return w

    def move(self, room):
        arrivals.dismiss_unlocks(self)
        self.window.room_buttons[room].click()

    def attack(self, name):
        w = self.window
        index = w.night_target.findData(w.body_id(name))
        self.assertGreaterEqual(index, 0)
        w.night_target.setCurrentIndex(index)
        self.assertTrue(w.night_action_buttons['attack'].isEnabled())
        w.night_action_buttons['attack'].click()

    def memories(self, name):
        return [record.text for record in self.window.characters[name]['experiences']]

    def test_knife_has_direct_scream_account_and_distant_unnamed_sound(self):
        w = self.night()
        self.move('Kitchen')
        self.attack('Hank')
        history = [record.text for record in w.history_records]
        self.assertTrue(any('Hank screamed as you stabbed them in the Kitchen.' in text for text in history))
        self.assertFalse(any('you heard a cry of distress' in text for text in history))
        self.assertTrue(any('Hank screamed as Alex stabbed them' in text for text in self.memories('Dave')))
        self.assertFalse(any('you heard a cry of distress' in text for text in self.memories('Dave')))
        cries = [text for text in self.memories('Jerry') if 'cry of distress' in text]
        self.assertEqual(len(cries), 1)
        self.assertNotIn('Alex', cries[0])
        self.assertNotIn('Hank', cries[0])
        w.flush_progress()
        self.assertIn('thunder_bottle', w.profile.unlocked)
        self.assertIn('thunder_bottle', w.run_item_pool)

    def test_arriving_with_blood_is_seen_before_cleanup_and_memory_remains(self):
        w = self.night()
        self.move('Kitchen')
        self.attack('Hank')
        self.move('Library')
        before = [text for text in self.memories('Debra') if "blood on Alex's clothes" in text]
        self.assertEqual(len(before), 1)
        self.assertTrue(w.body_has_night_blood(w.body_id('Alex')))
        w.night_action_buttons['cleanup'].click()
        self.assertFalse(w.body_has_night_blood(w.body_id('Alex')))
        self.assertEqual([text for text in self.memories('Debra') if "blood on Alex's clothes" in text], before)

    def silent_attack(self, weapon):
        w = self.night(weapon)
        self.move('Kitchen')
        start = {name: len(data['experiences']) for name, data in w.characters.items()}
        with patch.object(w.item_rules, 'consume_sound_cover', wraps=w.item_rules.consume_sound_cover) as cover:
            self.attack('Hank')
        cover.assert_not_called()
        for name in ('Jerry', 'Debra', 'Owen'):
            self.assertFalse(any(record.source == 'hearing'
                for record in w.characters[name]['experiences'][start[name]:]))
        w.flush_progress()
        self.assertNotIn('heard_player_kill', w.profile.counters)

    def test_stopwatch_is_silent_without_spending_sound_cover(self):
        self.silent_attack('stopwatch')

    def test_voodoo_is_silent_without_spending_sound_cover(self):
        self.silent_attack('voodoo')

    def test_prevented_attack_does_not_unlock_thunder_or_stain_attacker(self):
        self.protect('Hank')
        w = self.night()
        self.move('Kitchen')
        self.attack('Hank')
        w.flush_progress()
        self.assertTrue(w.characters['Hank']['alive'])
        self.assertNotIn('heard_player_kill', w.profile.counters)
        self.assertFalse(w.body_has_night_blood(w.body_id(w.player_name)))

    def test_bare_struggle_is_only_heard_in_direct_acoustic_neighbours(self):
        w = self.night('bare')
        self.move('Cellar')
        self.attack('Owen')
        self.assertTrue(any('physical struggle' in text for text in self.memories('Debra')))
        for name in ('Jerry', 'Dave', 'Hank'):
            self.assertFalse(any('physical struggle' in text for text in self.memories(name)))

    def test_masked_kill_does_not_unlock_thunder_from_weather_alone(self):
        w = self.night()
        self.move('Cellar')
        self.give('thunder_bottle')
        self.attack('Owen')
        w.flush_progress()
        self.assertTrue(any('thunder outside' in text for text in self.memories('Jerry')))
        self.assertFalse(any('cry of distress' in text for text in self.memories('Jerry')))
        self.assertNotIn('heard_player_kill', w.profile.counters)

    def test_replayed_sound_does_not_acquire_new_hearers_after_movement(self):
        w = self.night()
        first = w.emit_night_sound('frozen-sound', 'Attic', 1185, SoundKind.STRUGGLE)
        self.assertNotIn(w.body_id('Owen'), first)
        old = len(self.memories('Owen'))
        w.room_assignments['Cellar'].remove('Owen')
        w.room_assignments['Library'].append('Owen')
        self.assertEqual(w.emit_night_sound('frozen-sound', 'Attic', 1185, SoundKind.STRUGGLE), first)
        self.assertEqual(len(self.memories('Owen')), old)
        with self.assertRaises(ValueError):
            w.emit_night_sound('frozen-sound', 'Cellar', 1185, SoundKind.STRUGGLE)

    def test_attack_sound_retry_keeps_its_original_local_witnesses(self):
        w = self.night()
        attacker, victim = w.body_id('Alex'), w.body_id('Hank')
        first = w.night_attack_sound('attack-retry', 'Kitchen', 1185, SoundKind.CRY,
            attacker_body=attacker, target_body=victim)
        before = tuple(self.memories('Owen'))
        w.room_assignments['Cellar'].remove('Owen')
        w.room_assignments['Kitchen'].append('Owen')
        self.assertEqual(w.night_attack_sound('attack-retry', 'Kitchen', 1185, SoundKind.CRY,
            attacker_body=attacker, target_body=victim), first)
        self.assertEqual(tuple(self.memories('Owen')), before)
        with self.assertRaises(ValueError):
            w.night_attack_sound('attack-retry', 'Library', 1185, SoundKind.CRY,
                attacker_body=attacker, target_body=victim)

    def test_house_wide_cry_reaches_indoor_traveller_but_masking_does_not(self):
        w = self.night()
        body = w.body_id('Owen')
        w.room_assignments['Cellar'].remove('Owen')
        w.register_route_journey('indoor-hearer', body, 'Kitchen', 'Attic', 1184, 1186)
        heard = w.emit_night_sound('travelling-cry', 'Cellar', 1185, SoundKind.CRY)
        self.assertIn(body, heard)
        record = next(text for text in self.memories('Owen') if 'cry of distress' in text)
        self.assertIn('while in the passage between the Upstairs landing and Attic stairs', record)
        self.assertNotIn('Cellar', record)
        self.assertNotIn(body, w.emit_night_sound('covered-cry', 'Cellar', 1185,
            SoundKind.CRY, local_only=True))
        w.record_heard_player_kill('audible-traveller-kill', heard)
        w.flush_progress()
        self.assertIn('thunder_bottle', w.run_item_pool)
        w.night_journeys.cancel('indoor-hearer', 1185)
        self.assertNotIn(body, w.emit_night_sound('cancelled-traveller-cry', 'Cellar', 1185, SoundKind.CRY))
        self.assertIn(body, w.emit_night_sound('travelling-cry', 'Cellar', 1185, SoundKind.CRY))

    def test_blood_stays_with_old_body_after_soul_exchange(self):
        w = self.night()
        self.move('Kitchen')
        self.attack('Hank')
        arrivals.dismiss_unlocks(self)
        old = w.body_id(w.player_name)
        new = w.body_id('Debra')
        w.phase = 'conversation'
        w.exchange_player_mind(new)
        self.assertTrue(w.body_has_night_blood(old))
        self.assertFalse(w.body_has_night_blood(new))
        self.assertFalse(w.knife_used_bloodlust)


if __name__ == '__main__':
    unittest.main()
