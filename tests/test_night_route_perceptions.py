"""Only real route encounters enter the perceiving mind's permanent history."""
from fractions import Fraction
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from night_route_perceptions import NightRoutePerceptions


class Perceptions(NightRoutePerceptions):
    def __init__(self):
        self.round_number = 1
        self.player_owner_id = 'player'
        self.mind_data = {'player': {}, 'mind-a': {}, 'mind-b': {}}
        self.owners = {'a': 'mind-a', 'b': 'mind-b'}
        self.names = {'a': 'Hank', 'b': 'Dave'}
        self.alive = {'a': True, 'b': True}
        self.identity_state = SimpleNamespace(mind_for_body=lambda body: self.owners[body],
            body_for_mind=lambda mind: next(body for body, owner in self.owners.items() if owner == mind))
        self._night_world_minute = 1140
        self._night_known_names = {}
        self.trace = SimpleNamespace(record=Mock())
        self.remember_night_record = Mock()
        self.notice_night_event = Mock()
        self.encounter_has_relevant_context = Mock(return_value=False)
        self.night_people = Mock(return_value=())
        self.initialize_route_journal()

    def perceived_name(self, body):
        return self.names[body]

    def body_states(self):
        return [SimpleNamespace(body_id=body, alive=alive) for body, alive in self.alive.items()]

    def register_pair(self):
        self.register_route_journey('outgoing', 'a', 'Kitchen', None, 1140, 1141)
        self.register_route_journey('incoming', 'b', None, 'Attic', 1140, 1141)


class RoutePerceptionTests(unittest.TestCase):
    def test_travelling_sound_positions_follow_indoor_segments_and_cancellations(self):
        host = Perceptions()
        host.register_route_journey('trip', 'a', None, 'Attic', 1140, 1144)
        self.assertEqual(host.travelling_sound_observers(Fraction(2281, 2)), ())
        hall = host.travelling_sound_observers(1141)[0]
        self.assertEqual((hall.room, hall.place_level), ('Entrance hall', 0))
        stairs = host.travelling_sound_observers(Fraction(2283, 2))[0]
        self.assertIn('Entrance hall and Upstairs landing', stairs.room)
        self.assertEqual(stairs.place_level, Fraction(1, 2))
        host.night_journeys.cancel('trip', 1142)
        self.assertEqual(host.travelling_sound_observers(1142), ())

    def test_waiting_outdoors_sees_only_actual_threshold_once(self):
        host = Perceptions()
        host.night_people.return_value = (('a', 'mind-a', 'Hank'), ('b', 'mind-b', 'Dave'))
        args = ('depart-a', 'a', None, 'Attic', 1140, 1141)
        host.register_route_journey(*args)
        host.register_route_journey(*args)
        self.assertEqual(host.remember_night_record.call_count, 2)
        record = host.remember_night_record.call_args_list[0]
        self.assertEqual(record.args[0], 'mind-b')
        self.assertEqual(record.args[2],
            'At 19:00, you saw Hank enter the house through the front door.')
        self.assertNotIn('Attic', record.args[2])
        self.assertEqual(host.remember_night_record.call_args.args[2],
            'At 19:00, you saw Dave outside the house.')
        host.register_route_journey('depart-cellar', 'a', None, 'Cellar', 1142, 1143)
        self.assertEqual(host.remember_night_record.call_args_list[-2].args[2],
            'At 19:02, you saw Hank go down the outside steps into the Cellar.')
        host.register_route_journey('return', 'a', 'Cellar', None, 1144, 1145)
        self.assertEqual(host.remember_night_record.call_count, 4)

    def test_one_observers_recall_boundary_does_not_erase_the_other_view(self):
        host = Perceptions()
        host.night_people.return_value = (('b', 'mind-b', 'Dave'),)
        host._route_recall_boundaries['mind-b'] = 1141
        host.register_route_journey('one', 'a', None, 'Kitchen', 1140, 1141)
        host.remember_night_record.assert_called_once()
        self.assertEqual(host.remember_night_record.call_args.args[0], 'mind-a')
        self.assertEqual(host.remember_night_record.call_args.args[2],
            'At 19:00, you saw Dave outside the house.')

    def test_retry_keeps_departure_identity_after_appearance_and_mind_change(self):
        host = Perceptions()
        args = ('one', 'a', None, 'Kitchen', 1140, 1141)
        original = host.register_route_journey(*args)
        host.names['a'] = 'Different face'
        host.owners['a'] = 'different-mind'
        self.assertIs(host.register_route_journey(*args), original)
        with self.assertRaises(ValueError):
            host.register_route_journey('one', 'a', None, 'Attic', 1140, 1141)

    def test_cellar_to_interior_crossing_is_seen_only_when_it_reaches_outside(self):
        host = Perceptions()
        host.night_people.return_value = (('b', 'mind-b', 'Dave'),)
        host.register_route_journey('crossing', 'a', 'Cellar', 'Kitchen', 1140, 1141)
        host.remember_night_record.assert_not_called()
        host.publish_route_observations(Fraction(4561, 4), inclusive=False)
        host.remember_night_record.assert_not_called()
        host.publish_route_observations(Fraction(4561, 4))
        self.assertEqual(host.remember_night_record.call_count, 2)
        self.assertEqual(host.remember_night_record.call_args_list[0].args[2],
            'At 19:00, you saw Hank enter the house through the front door.')
        host.publish_route_observations(1141)
        self.assertEqual(host.remember_night_record.call_count, 2)

    def test_reciprocal_local_encounter_is_permanent_frozen_and_replay_safe(self):
        host = Perceptions()
        host.register_pair()
        host.names['a'] = 'Changed after departure'
        host.publish_route_observations(1141)
        records = {call.args[0]: call for call in host.remember_night_record.call_args_list}
        self.assertEqual(set(records), {'mind-a', 'mind-b'})
        self.assertEqual(records['mind-b'].args[2],
            'At 19:00, in the stairs between the Entrance hall and Upstairs landing, '
            'you saw Hank moving from Upstairs landing towards Entrance hall.')
        self.assertNotIn('Kitchen', records['mind-b'].args[2])
        self.assertEqual(records['mind-a'].kwargs,
                         {'body_id': 'a', 'display_detail': True, 'minute': Fraction(3421, 3)})
        self.assertEqual(host._night_known_names['mind-b']['a'], 'Hank')
        host.publish_route_observations(1142)
        self.assertEqual(host.remember_night_record.call_count, 2)
        self.assertEqual(host.notice_night_event.call_count, 2)

    def test_death_or_exchange_before_contact_cancels_future_encounter(self):
        for changed in ('death', 'exchange'):
            with self.subTest(changed=changed):
                host = Perceptions()
                host.register_pair()
                if changed == 'death':
                    host.alive['a'] = False
                else:
                    host.owners['a'], host.owners['b'] = host.owners['b'], host.owners['a']
                host.publish_route_observations(1141)
                host.remember_night_record.assert_not_called()

    def test_death_after_contact_does_not_erase_actual_past(self):
        host = Perceptions()
        host.register_pair()
        host._night_world_minute = 1141
        host.alive['a'] = False
        host.publish_route_observations(1141)
        self.assertEqual(host.remember_night_record.call_count, 2)

    def test_memory_wipe_keeps_physics_but_does_not_reintroduce_old_encounters(self):
        host = Perceptions()
        host.register_pair()
        host._night_world_minute = 1141
        host.mark_route_recall_boundary()
        host.publish_route_observations(1141)
        host.remember_night_record.assert_not_called()
        self.assertEqual(len(host.night_journeys.journeys), 2)
        host.register_route_journey('later-a', 'a', None, 'Cellar', 1142, 1143)
        host.register_route_journey('later-b', 'b', 'Cellar', None, 1142, 1143)
        host.publish_route_observations(1143)
        self.assertEqual(host.remember_night_record.call_count, 2)

    def test_strict_boundary_defers_equal_time_contact_until_impacts_settle(self):
        host = Perceptions()
        host.register_route_journey('one', 'a', None, 'Cellar', 1140, 1141)
        host.register_route_journey('two', 'b', None, 'Kitchen', 1140, 1141)
        host.publish_route_observations(1140, inclusive=False)
        host.remember_night_record.assert_not_called()
        host.alive['b'] = False
        host.publish_route_observations(1140)
        host.remember_night_record.assert_not_called()


if __name__ == '__main__':
    unittest.main()
