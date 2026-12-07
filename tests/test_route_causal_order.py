"""Later decisions cannot create encounters at an already presented position."""
from dataclasses import replace
from fractions import Fraction
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_outdoor_night_world as outdoors
from night_decisions import NightReaction
from night_journeys import FrozenJourney, JourneyJournal
from tests.night_wait_helpers import wait_for_activity


def trip(name, origin='outside', destination='attic', start=1290, end=1291):
    return FrozenJourney(name, 1, name, name, name, origin, destination, start, end)


class CausalJourneyTests(unittest.TestCase):
    def test_observed_departure_cannot_see_later_decision_on_other_branch(self):
        journal = JourneyJournal()
        jerry = journal.register(trip('Jerry'))
        journal.seal_decision_boundary(1290)
        player = journal.register(trip('Player', destination='cellar'))
        self.assertEqual(journal.project(1291), ())
        self.assertEqual((jerry.depart_minute, player.depart_minute), (1290, 1290))
        self.assertEqual(player.arrival_minute, 1291)

    def test_genuine_simultaneous_departures_in_one_batch_remain_visible(self):
        journal = JourneyJournal()
        journal.seal_decision_boundary(1290)
        journal.register(trip('Jerry'))
        journal.register(trip('Player', destination='cellar'))
        events = journal.project(1291)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.place_node_id == 'outside' for event in events))

    def test_separate_decisions_with_same_displayed_minute_are_ordered(self):
        journal = JourneyJournal()
        journal.seal_decision_boundary(1290)
        journal.register(trip('Jerry'))
        journal.seal_decision_boundary(1290)
        journal.register(trip('Player', destination='cellar'))
        self.assertEqual(journal.project(1291), ())

    def test_future_junction_contact_survives_the_boundary(self):
        journal = JourneyJournal()
        journal.register(trip('Jerry', 'kitchen', 'library'))
        journal.seal_decision_boundary(1290)
        journal.register(trip('Player', 'attic', 'outside'))
        events = journal.project(1291)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.minute == Fraction(2581, 2)
                            and event.place_node_id == 'upstairs_landing' for event in events))

    def test_future_opposing_passage_contact_survives_the_boundary(self):
        journal = JourneyJournal()
        journal.register(trip('Jerry', 'kitchen', 'outside'))
        journal.seal_decision_boundary(1290)
        journal.register(trip('Player'))
        events = journal.project(1291)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.minute == Fraction(3871, 3)
                            and event.place_edge == ('entrance_hall', 'upstairs_landing')
                            for event in events))

    def test_continuing_passage_visibility_is_not_a_past_point_contact(self):
        journal = JourneyJournal()
        journal.register(trip('Jerry', 'kitchen', 'outside', 1290, 1293))
        journal.seal_decision_boundary(1291)
        journal.register(trip('Player', 'outside', 'attic', 1290, 1294))
        events = journal.project(1294)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.place_edge == ('entrance_hall', 'upstairs_landing')
                            and event.minute >= 1291 for event in events))

    def test_same_minute_following_on_a_shared_passage_remains_visible(self):
        journal = JourneyJournal()
        journal.register(trip('Jerry'))
        journal.seal_decision_boundary(1290)
        journal.register(trip('Player', destination='kitchen'))
        events = journal.project(1291)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.place_node_id is None
                            and event.place_edge == ('entrance_hall', 'outside') for event in events))

    def test_registration_retry_does_not_reassign_causal_epoch(self):
        journal = JourneyJournal()
        first = journal.register(trip('Jerry'))
        journal.register(trip('Player', destination='cellar'))
        journal.seal_decision_boundary(1290)
        self.assertIs(journal.register(replace(first)), first)
        self.assertEqual(len(journal.project(1291)), 2)
        self.assertEqual(journal.project(1291), ())

    def test_cancellation_still_removes_future_causal_contacts(self):
        journal = JourneyJournal()
        journal.register(trip('Jerry', 'kitchen', 'outside'))
        journal.seal_decision_boundary(1290)
        journal.register(trip('Player'))
        journal.cancel('Jerry', Fraction(3871, 3))
        self.assertEqual(journal.project(1291), ())

    def test_a_new_night_journal_does_not_inherit_the_old_boundary(self):
        old = JourneyJournal()
        old.seal_decision_boundary(1500)
        new = JourneyJournal()
        new.register(trip('Jerry'))
        new.register(trip('Player', destination='cellar'))
        self.assertEqual(len(new.project(1291)), 2)

    def test_boundary_validation_preserves_exact_fractional_time(self):
        journal = JourneyJournal()
        journal.seal_decision_boundary(Fraction(3871, 3))
        for invalid in (True, 1290.5, 1289):
            with self.assertRaises(ValueError):
                journal.seal_decision_boundary(invalid)


class CausalRouteGameplayTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = outdoors.OutdoorNightWorldTests.opening
    say = outdoors.OutdoorNightWorldTests.say

    def assert_no_cellar_sighting(self, person):
        w = self.window
        texts = [record.text for record in w.mind_data[w.mind_id(person)]['experiences']]
        self.assertFalse(any('moving from Outside towards Cellar' in text for text in texts))

    def test_wait_then_different_branch_does_not_retroactively_reveal_destination(self):
        w = self.opening()
        first = w.night_arrivals.events[0]
        wait_for_activity(w)
        departure = w.tactical_night.minute
        self.assertEqual(departure, first.minute - 1)
        self.assertTrue(any('Hank enter the house through the front door' in record.text
                            for record in w.history_records))
        w.tactical_move('Cellar')
        self.assert_no_cellar_sighting('Hank')
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (departure + 1, 5))
        self.assertEqual(w.tactical_night.actions[-1].started_minute, departure)

    def test_trace_sequence_speech_then_departure_then_player_move_is_causal(self):
        w = self.opening()

        def react(context, situation, **kwargs):
            if context.character == 'Jerry' and situation.room is None:
                return NightReaction('leave', ('Attic',), "I'll go upstairs.", 'Alex')
            return NightReaction('stay', (), None)

        with patch.object(w.ai_runtime, 'react_night', side_effect=react):
            self.say('I will come upstairs later.')
            departure = w.tactical_night.minute
            self.assertTrue(any('Jerry enter the house through the front door' in record.text
                                for record in w.history_records))
            w.tactical_move('Cellar')
        self.assert_no_cellar_sighting('Jerry')
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (departure + 1, 5))
        self.assertIn('Jerry', w.room_assignments['Attic'])


if __name__ == '__main__':
    unittest.main()
