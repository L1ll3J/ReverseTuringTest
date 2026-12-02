"""Weapon reports preserve actual witnessed outcomes without spreading hidden causes."""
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

    def records(self, name, source=None):
        return [r.text for r in self.window.characters[name]['experiences'] if source is None or r.source == source]

    @staticmethod
    def share(context, situation, *, trace_scope=None):
        return NightReaction('leave', situation.destinations[0], True) if situation.must_leave else NightReaction('stay', None, True)

    def test_c4_guardian_survivor_can_report_blast_outcomes_but_distant_listener_has_only_hearing(self):
        self.protect('Dave')
        self.open_night('c4')
        self.enter('Kitchen')
        self.action('plant')
        self.enter('Library')
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=self.share):
            self.action('detonate')
        self.assertFalse(self.window.characters['Hank']['alive'])
        self.assertTrue(self.window.characters['Dave']['alive'])
        all_reports = '\n'.join(r.text for data in self.window.mind_data.values()
                                for r in data['experiences'] if r.source == 'hearsay')
        self.assertIn('an explosion struck the Kitchen. Hank died in the blast.', all_reports)
        self.assertIn('an explosion struck the Kitchen. Dave survived the blast.', all_reports)
        debra = self.records('Debra')
        self.assertTrue(any('heard an explosion' in t for t in debra))
        self.assertFalse(any('Hank died in the blast' in t for t in self.records('Debra', 'eyewitness')))
        self.assertFalse(any('Alex planted' in t for t in self.records('Dave')))

    def voodoo_report(self, protected):
        if protected:
            self.protect('Hank')
        self.open_night('voodoo')
        self.enter('Kitchen')
        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and 'stab' in situation.trigger:
                return NightReaction('leave', 'Library', True)
            return self.share(context, situation, trace_scope=trace_scope)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Hank')
        return '\n'.join(r.text for data in self.window.mind_data.values()
                         for r in data['experiences'] if r.source == 'hearsay')

    def test_voodoo_report_retains_corpse_and_target_after_exchange(self):
        text = self.voodoo_report(False)
        self.assertIn("I saw Alex stab Hank in the Kitchen. Afterwards, Alex's body was lying dead there, and Hank was alive.", text)
        self.assertNotIn('Hank killed Alex', text)

    def test_protected_voodoo_report_retains_visible_duplication(self):
        text = self.voodoo_report(True)
        self.assertIn('I saw Alex stab Hank in the Kitchen. Hank survived. Afterwards, Alex also looked exactly like Hank.', text)
        self.assertNotIn('body was lying dead', text)

    def test_protected_stopwatch_victim_has_clear_account_while_other_witness_stays_blurred(self):
        self.protect('Hank')
        self.open_night('stopwatch')
        self.enter('Kitchen')
        def react(context, situation, *, trace_scope=None):
            if context.character in ('Hank', 'Dave') and ('struggle involving' in situation.trigger or 'attack Hank' in situation.trigger):
                return NightReaction('leave', 'Library' if context.character == 'Hank' else 'Attic', True)
            return NightReaction('stay', None, False)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Hank')
        debra = '\n'.join(self.records('Debra', 'hearsay'))
        jerry = '\n'.join(self.records('Jerry', 'hearsay'))
        self.assertIn('Hank told you: "At 19:50, I saw Alex attack Hank in the Kitchen."', debra)
        self.assertNotIn('details are blurred', debra)
        self.assertIn('details are blurred', jerry)
        self.assertNotIn('I saw Alex kill Hank', jerry)


if __name__ == '__main__':
    unittest.main()
