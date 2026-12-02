"""Night decisions respond to new provenance, without erasing spoken memories."""
import unittest

import test_item_integration as fixtures
import test_outdoor_night_world as outdoors
from night_reaction_origins import NightReactionOrigins


class ReactionOriginsTests(unittest.TestCase):
    def test_independent_witnesses_remain_novel_but_relays_do_not(self):
        state = NightReactionOrigins()
        state.observe('hank', 'attack', cause='crime')
        hank = state.for_events('hank', ('attack',))
        state.observe('debra', 'same-attack', cause='crime')
        debra = state.for_events('debra', ('same-attack',))
        self.assertTrue(state.observe('jerry', 'hank-report', origins=hank))
        self.assertFalse(state.observe('jerry', 'relayed-hank-report', origins=hank))
        self.assertTrue(state.observe('jerry', 'debra-report', origins=debra))
        self.assertNotEqual(hank, debra)
        self.assertTrue(state.observe('jerry', 'own-discovery', cause='crime'))
        self.assertEqual(state.for_events('jerry', ('relayed-hank-report',)), hank)

    def test_warning_opportunity_requires_a_new_actual_recipient(self):
        state = NightReactionOrigins()
        state.observe('hank', 'crime')
        roots = state.for_events('hank', ('crime',))
        self.assertEqual(state.encounter('hank', ('Debra',), ('hank', 'debra')), roots)
        self.assertFalse(state.encounter('hank', ('Debra',), ('hank', 'debra')))
        self.assertEqual(state.encounter('hank', ('Jerry',), ('hank', 'jerry')), roots)
        state.observe('owen', 'report', origins=roots)
        self.assertFalse(state.encounter('hank', ('Owen',), ('hank', 'owen')))
        self.assertFalse(state.encounter('quiet', ('Hank',), ('quiet', 'hank')))

    def test_reencountering_an_observed_threat_remains_meaningful_until_wipe(self):
        state = NightReactionOrigins()
        state.observe('hank', 'attack')
        state.mark_threat('hank', 'Alex', 'attack')
        state.begin_night()
        roots = state.encounter('hank', ('Alex',), ())
        self.assertTrue(roots)
        self.assertFalse(state.encounter('hank', ('Dave',), ()))
        self.assertTrue(state.observe('hank', 'meeting-one', origins=roots, reconsider=True))
        self.assertTrue(state.observe('hank', 'meeting-two', origins=roots, reconsider=True))
        self.assertFalse(state.observe('hank', 'meeting-two', origins=roots, reconsider=True))
        state.forget(('hank',))
        self.assertFalse(state.encounter('hank', ('Alex',), ()))

    def test_retries_reject_changed_observation_and_do_not_create_new_opportunities(self):
        state = NightReactionOrigins()
        self.assertTrue(state.observe('hank', 'one', payload=('body', 1200, 'scene')))
        self.assertFalse(state.observe('hank', 'one', payload=('body', 1200, 'scene')))
        with self.assertRaises(ValueError):
            state.observe('hank', 'one', payload=('body', 1201, 'different scene'))
        with self.assertRaises(ValueError):
            state.observe('hank', 'one', origins=(('other', 'scene'),))


class ReactionPacingGameplayTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = outdoors.OutdoorNightWorldTests.opening

    def acknowledge(self):
        for ticket in self.window.night_activity.pending_tickets():
            self.window.night_activity.acknowledge(ticket)

    def seed_report(self, name, event):
        w = self.window
        w.notice_night_event(w.body_id(name), event, 1140, 'You witnessed an attack.')
        roots = w.night_reaction_origins.for_events(w.mind_id(name), (event,))
        self.acknowledge()
        return roots

    def test_repeated_relay_is_remembered_without_restarting_the_room(self):
        w = self.opening()
        roots = self.seed_report('Hank', 'crime')
        w._night_speech_origins['hank-report'] = roots
        self.assertTrue(w.commit_room_speech(w.body_id('Hank'), 'I saw an attack.', 'hank-report', 1140))
        self.assertTrue(w.night_activity.pending_tickets())
        self.acknowledge()
        w._night_speech_origins['debra-relay'] = roots
        self.assertTrue(w.commit_room_speech(w.body_id('Debra'), 'Hank said he saw an attack.', 'debra-relay', 1140))
        self.assertEqual(w.night_activity.pending_tickets(), ())
        memories = [record.text for record in w.characters['Jerry']['experiences']]
        self.assertTrue(any('Hank said outside' in text and 'I saw an attack.' in text for text in memories))
        self.assertTrue(any('Debra said outside' in text and 'Hank said he saw an attack.' in text for text in memories))
        other = self.seed_report('Dave', 'same-crime-different-witness')
        w._night_speech_origins['dave-report'] = other
        w.commit_room_speech(w.body_id('Dave'), 'I saw it too.', 'dave-report', 1140)
        self.assertIn(w.mind_id('Jerry'), {ticket.mind_id for ticket in w.night_activity.pending_tickets()})

    def test_human_speech_stays_fresh_but_routine_encounters_do_not(self):
        w = self.opening()
        for index in range(2):
            w.commit_room_speech(w.body_id('Alex'), 'Nothing happened.', f'player-{index}', 1140)
            self.assertEqual(len(w.night_activity.pending_tickets()), 5)
            self.acknowledge()
        w.notice_outdoor_encounters('routine-meeting', w.body_id('Alex'), 1140)
        self.assertEqual(w.night_activity.pending_tickets(), ())
        w.night_reaction_origins.mark_threat(w.mind_id('Hank'), 'Alex', 'observed-attack')
        w.notice_outdoor_encounters('known-threat-meeting', w.body_id('Alex'), 1140)
        self.assertEqual({ticket.mind_id for ticket in w.night_activity.pending_tickets()}, {w.mind_id('Hank')})

    def test_repeated_scene_is_stored_without_redecision_but_real_reentry_can_escape(self):
        w = self.opening()
        body = w.body_id('Hank')
        w.notice_night_event(body, 'first-discovery', 1140, 'A body is here.', cause='corpse:test')
        self.acknowledge()
        w.notice_night_event(body, 'same-scene', 1141, 'The body is still here.', cause='corpse:test')
        self.assertEqual(w.night_activity.pending_tickets(), ())
        w.notice_night_event(body, 'actual-reentry', 1142, 'You entered and found the body.',
                             cause='corpse:test', must_leave=True, reconsider=True)
        self.assertTrue(w.night_activity.pending_tickets()[0].must_leave)
        texts = [record.text for record in w.characters['Hank']['experiences']]
        self.assertIn('The body is still here.', texts)


if __name__ == '__main__':
    unittest.main()
