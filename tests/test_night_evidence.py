"""Body evidence keeps physical state separate from each mind's recollection."""
import unittest
from night_evidence import BloodEvidence


class BloodEvidenceTests(unittest.TestCase):
    def test_cleanup_keeps_past_observation_and_retry_cannot_revive_blood(self):
        state = BloodEvidence(1)
        mark = state.stain('attack', 'body')
        first = state.observe('mind', 'body', 'Dave')
        self.assertIsNotNone(first)
        self.assertIsNone(state.observe('mind', 'body', 'Dave'))
        state.clean('clean', 'body')
        self.assertEqual(state.body_ids, frozenset())
        self.assertIs(state.stain('attack', 'body'), mark)
        self.assertEqual(state.body_ids, frozenset())
        state.stain('second', 'body')
        state.clean('clean', 'body')
        self.assertIn('body', state.body_ids)
        self.assertNotEqual(state.observe('mind', 'body', 'Dave'), first)

    def test_wipe_does_not_clean_body_and_reobservation_is_once_for_that_mind(self):
        state = BloodEvidence(1)
        state.stain('attack', 'body')
        first = state.observe('mind', 'body', 'Dave')
        other = state.observe('other', 'body', 'Dave')
        state.forget(('mind',))
        self.assertIn('body', state.body_ids)
        self.assertNotEqual(state.observe('mind', 'body', 'Dave'), first)
        self.assertIsNone(state.observe('other', 'body', 'Dave'))
        self.assertIsNotNone(other)

    def test_changed_appearance_is_seen_without_renaming_old_receipt(self):
        state = BloodEvidence(1)
        state.stain('attack', 'body')
        first = state.observe('mind', 'body', 'Dave')
        second = state.observe('mind', 'body', 'Debra')
        self.assertNotEqual(first, second)
        self.assertEqual(state.body_ids, frozenset(('body',)))
        with self.assertRaises(ValueError):
            state.stain('attack', 'someone-else')
        state.clean('clean', 'body')
        with self.assertRaises(ValueError):
            state.clean('clean', 'someone-else')

    def test_actual_route_observer_sees_blood_under_captured_appearance(self):
        from test_night_route_perceptions import Perceptions
        host = Perceptions()
        host.night_evidence = BloodEvidence(1)
        host.night_evidence.stain('attack', 'a')
        host.register_pair()
        host.names['a'] = 'Changed face later'
        host.publish_route_observations(1141)
        blood = [call for call in host.remember_night_record.call_args_list if "blood on" in call.args[2]]
        self.assertEqual(len(blood), 1)
        self.assertEqual(blood[0].args[0], 'mind-b')
        self.assertEqual(blood[0].args[2], "At 19:00, you saw blood on Hank's clothes.")


if __name__ == '__main__':
    unittest.main()
