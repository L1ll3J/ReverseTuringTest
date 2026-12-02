"""Private weapon observations stay factual while local speech may contain false claims."""
import unittest
from unittest.mock import patch

import test_tactical_weapon_contracts as fixtures
from night_decisions import NightReaction


class WeaponReportAccountsTests(unittest.TestCase):
    setUpClass = fixtures.TacticalWeaponContracts.__dict__['setUpClass']
    setUp = fixtures.TacticalWeaponContracts.setUp
    tearDown = fixtures.TacticalWeaponContracts.tearDown
    weapon = fixtures.TacticalWeaponContracts.weapon
    conversation = fixtures.TacticalWeaponContracts.conversation
    give = fixtures.TacticalWeaponContracts.give
    wait_for_workers = fixtures.TacticalWeaponContracts.wait_for_workers
    open_night = fixtures.TacticalWeaponContracts.open_night
    enter = fixtures.TacticalWeaponContracts.enter
    action = fixtures.TacticalWeaponContracts.action
    protect = fixtures.TacticalWeaponContracts.protect
    texts = fixtures.TacticalWeaponContracts.texts

    def wait_for_encounters(self):
        self.window.night_wait_choice.addItem('Five minutes for fixture', '5')
        self.window.night_wait_choice.setCurrentIndex(self.window.night_wait_choice.count() - 1)
        self.action('wait')

    def records(self, name, source=None):
        return [r.text for r in self.window.characters[name]['experiences'] if source is None or r.source == source]

    @staticmethod
    def silent(context, situation, *, trace_scope=None):
        return NightReaction('leave', situation.destinations, None) if situation.must_leave else NightReaction('stay', (), None)

    def test_c4_guardian_survivor_can_report_blast_outcomes_but_distant_listener_has_only_hearing(self):
        self.protect('Dave')
        self.open_night('c4')
        self.enter('Kitchen')
        self.action('plant')
        self.enter('Library')
        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and situation.must_leave:
                return NightReaction('leave', ('Library',), None)
            if context.character == 'Dave' and situation.room == 'Library':
                return NightReaction('stay', (), 'That was just a door slamming.')
            return self.silent(context, situation)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('detonate')
            self.wait_for_encounters()
        self.assertFalse(self.window.characters['Hank']['alive'])
        self.assertTrue(self.window.characters['Dave']['alive'])
        private = '\n'.join(self.records('Dave'))
        self.assertIn('an explosion struck the Kitchen. Hank died in the blast.', private)
        self.assertIn('an explosion struck the Kitchen. Dave survived the blast.', private)
        debra = self.records('Debra')
        self.assertTrue(any('explosion' in t for t in self.records('Debra', 'hearing')))
        self.assertFalse(any('Hank died in the blast' in t for t in self.records('Debra', 'eyewitness')))
        self.assertTrue(any('Dave said in the Library: "That was just a door slamming."' in t
                            for t in self.records('Debra', 'room_speech')))
        self.assertFalse(any('Hank died in the blast' in t for t in self.records('Debra', 'room_speech')))
        self.assertFalse(any('Alex planted' in t for t in self.records('Dave')))

    def voodoo_report(self, protected):
        if protected:
            self.protect('Hank')
        self.open_night('voodoo')
        self.enter('Kitchen')
        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and 'stab' in situation.trigger:
                return NightReaction('leave', ('Library',), None)
            if context.character == 'Dave' and situation.room == 'Library':
                return NightReaction('stay', (), 'Everyone in the Kitchen looked healthy to me.')
            return self.silent(context, situation, trace_scope=trace_scope)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Hank')
            self.wait_for_encounters()
        claims = self.records('Debra', 'room_speech')
        self.assertTrue(any('Everyone in the Kitchen looked healthy to me.' in text for text in claims))
        self.assertFalse(any('stab' in text for text in claims))
        return '\n'.join(self.records('Dave'))

    def test_voodoo_report_retains_corpse_and_target_after_exchange(self):
        text = self.voodoo_report(False)
        self.assertIn("you saw Alex stab Hank in the Kitchen. Afterwards, Alex's body was lying dead there, and Hank was alive.", text)
        self.assertNotIn('Hank killed Alex', text)

    def test_protected_voodoo_report_retains_visible_duplication(self):
        text = self.voodoo_report(True)
        self.assertIn('you saw Alex stab Hank in the Kitchen. Hank survived. Afterwards, Alex also looked exactly like Hank.', text)
        self.assertNotIn('body was lying dead', text)

    def test_protected_stopwatch_victim_has_clear_account_while_other_witness_stays_blurred(self):
        self.protect('Hank')
        self.open_night('stopwatch')
        self.enter('Kitchen')
        def react(context, situation, *, trace_scope=None):
            if context.character in ('Hank', 'Dave') and ('struggle involving' in situation.trigger or 'attack Hank' in situation.trigger):
                return NightReaction('leave', ('Library' if context.character == 'Hank' else 'Attic',), None)
            if context.character == 'Hank' and situation.room == 'Library':
                return NightReaction('stay', (), 'I tripped; nobody attacked anyone.')
            if context.character == 'Dave' and situation.room == 'Attic':
                return NightReaction('stay', (), 'I saw nothing at all.')
            return NightReaction('stay', (), None)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Hank')
            self.wait_for_encounters()
        self.assertTrue(self.window.characters['Hank']['alive'])
        self.assertIn('you saw Alex attack Hank in the Kitchen.', '\n'.join(self.records('Hank')))
        self.assertIn('details are blurred', '\n'.join(self.records('Dave')))
        debra = '\n'.join(self.records('Debra', 'room_speech'))
        jerry = '\n'.join(self.records('Jerry', 'room_speech'))
        self.assertIn('Hank said in the Library: "I tripped; nobody attacked anyone."', debra)
        self.assertNotIn('details are blurred', debra)
        self.assertIn('Dave said in the Attic: "I saw nothing at all."', jerry)
        self.assertNotIn('I saw Alex kill Hank', jerry)


if __name__ == '__main__':
    unittest.main()
