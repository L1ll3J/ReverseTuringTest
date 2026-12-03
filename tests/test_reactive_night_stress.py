"""Bounded adversarial offline nights through real GameWindow controls."""
from collections import Counter
from threading import Lock
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_tactical_weapon_contracts as contracts
from night_decisions import NightReaction


class ReactiveStressTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    give = fixtures.ItemIntegrationTests.give
    wait_for_workers = fixtures.ItemIntegrationTests.wait_for_workers
    arm_optional = fixtures.ItemIntegrationTests.arm_optional
    open_night = contracts.TacticalWeaponContracts.open_night
    enter_control = contracts.TacticalWeaponContracts.enter
    action_control = contracts.TacticalWeaponContracts.action
    finish = contracts.TacticalWeaponContracts.finish
    protect = contracts.TacticalWeaponContracts.protect

    def setUp(self):
        contracts.TacticalWeaponContracts.setUp(self)
        self.calls = []
        self.lock = Lock()

    def invariant(self, *, morning=False):
        w = self.window
        bodies = {body.body_id: body for body in w.body_states()}
        locations = Counter()
        for room, names in w.room_assignments.items():
            living = [name for name in names if w.characters.get(name, {}).get('alive')]
            self.assertLessEqual(len(living), 2, (room, living))
            for name in living:
                locations[w.body_id(name)] += 1
        for body in w._night_outside:
            if bodies[body].alive:
                locations[body] += 1
        for transit in w.night_activity.transits:
            if bodies[transit.body_id].alive:
                locations[transit.body_id] += 1
        self.assertTrue(all(count <= 1 for count in locations.values()), locations)
        if not morning and w.phase == 'action' and w.tactical_available():
            expected = {w.body_id(name) for name in w.room_assignments.get(w.tactical_night.location, ())
                        if name != w.player_name and w.characters.get(name, {}).get('alive')}
            if w.tactical_night.location is None:
                expected = {body for body in w._night_outside
                            if bodies[body].alive and body != w.body_id(w.player_name)}
            actual = {w.night_target.itemData(index) for index in range(w.night_target.count())}
            self.assertEqual(actual, expected)
        if morning:
            self.assertEqual(w.phase, 'conversation')
            self.assertEqual(w.night_activity.transits, ())
            self.assertTrue(w.night_arrivals.complete)
            self.assertLess(w._night_world_minute, 22 * 60)
            for body in bodies.values():
                if body.alive and body.is_npc:
                    self.assertEqual(locations[body.body_id], 1, body)
            for mind, data in w.mind_data.items():
                for record in data['experiences'][w._night_experience_starts.get(mind, 0):]:
                    if record.source in ('eyewitness', 'hearing', 'hearsay', 'self'):
                        self.assertRegex(record.text, r'^At \d\d:\d\d,', record)

    def enter(self, room):
        self.assertTrue(self.window.room_buttons[room].isEnabled(), room)
        self.enter_control(room)
        self.invariant()

    def action(self, kind, target=None):
        self.action_control(kind, target)
        self.invariant()

    def install_policy(self, policy):
        def react(context, situation, *, trace_scope=None):
            with self.lock:
                self.calls.append((context.character, situation))
                index = len(self.calls)
            self.assertLess(index, 180, 'Night reaction chain must terminate')
            active = bool(self.window.night_attacks) or bool(self.window.tactical_night and self.window.tactical_night.planted_room)
            move = situation.must_leave or (policy == 'roam' and active and index % 3 != 0)
            if move and situation.destinations:
                destination = situation.destinations[(sum(map(ord, context.character)) + index) % len(situation.destinations)]
                return NightReaction('leave', (destination,), 'I need some air.' if index % 2 == 0 else None)
            return NightReaction('stay', (), 'I think it is safe here.' if policy == 'share' else None)
        self.stack.enter_context(patch.object(self.window.ai_runtime, 'react_night', side_effect=react))

    def run_weapon(self, weapon, policy='share', *, guardian=False, trap=False):
        if guardian:
            self.protect(guardian if isinstance(guardian, str) else 'Hank')
        if trap:
            self.conversation()
            self.arm_optional('booby_trap', room='Kitchen')
            self.window.phase = 'weapon_select'
        self.install_policy(policy)
        self.open_night(weapon)
        self.invariant()
        self.enter('Kitchen')
        if weapon == 'c4':
            self.action('plant')
            self.enter('Library')
            self.action('detonate')
            self.assertTrue(self.window.tactical_night.detonated)
        elif weapon == 'love':
            if self.window.night_action_buttons['socialize'].isEnabled():
                self.action('socialize')
        elif self.window.night_action_buttons['attack'].isEnabled():
            target = self.window.label_for_body(self.window.night_target.currentData())
            self.action('attack', target)
        if not trap and weapon not in ('love', 'c4'):
            self.assertEqual(len(self.window.night_attacks), 1)
            self.assertEqual(self.window.night_attacks[0]['weapon_id'], weapon)
        if self.window.phase == 'action' and not self.window.game_over:
            if self.window.loiter_button.isEnabled():
                self.action('wait')
            self.finish()
            self.invariant(morning=True)
        self.assertTrue(self.calls, 'Actual encounters should cause reactions')

    def test_bare_shared_witnesses(self):
        self.run_weapon('bare')

    def test_knife_roaming_witnesses(self):
        self.run_weapon('knife', 'roam')

    def test_stopwatch_roaming_witnesses(self):
        self.run_weapon('stopwatch', 'roam')

    def test_voodoo_shared_body_change(self):
        self.run_weapon('voodoo')

    def test_voodoo_target_guardian_mirror(self):
        self.run_weapon('voodoo', guardian=True)
        self.assertEqual(self.window.night_attacks[0]['voodoo_outcome'], 'mirrored')

    def test_voodoo_former_body_guardian_survives_and_settles(self):
        self.run_weapon('voodoo', guardian='Alex')
        self.assertEqual(self.window.player_name, 'Hank')
        self.assertTrue(self.window.characters['Alex']['alive'])

    def test_c4_roaming_witnesses(self):
        self.run_weapon('c4', 'roam')

    def test_c4_guardian_shared_witnesses(self):
        self.run_weapon('c4', guardian=True)

    def test_trap_roaming_discoverers(self):
        self.run_weapon('bare', 'roam', trap=True)

    def test_trap_guardian_then_real_attack(self):
        self.run_weapon('bare', 'share', guardian=True, trap=True)

    def test_love_roaming_company(self):
        self.run_weapon('love', 'roam')


if __name__ == '__main__':
    unittest.main()
