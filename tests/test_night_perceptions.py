"""Audible evidence stays bounded by event time, topology and recipient identity."""

from dataclasses import FrozenInstanceError, replace
import unittest

from night_perceptions import SoundDirection, SoundEvent, SoundKind, SoundObserver, project_sound, weapon_sound_kind


ROOMS = ("Attic", "Kitchen", "Library", "Basement", "Cellar")


def observer(room, *, alive=True):
    return SoundObserver("body:" + room, "mind:" + room, room, alive)


def event(room="Basement", kind=SoundKind.EXPLOSION):
    return SoundEvent("private:detonation:17", 3, room, 20 * 60 + 7, kind)


class NightPerceptionsTests(unittest.TestCase):
    def test_explosion_reaches_every_occupied_floor_and_attic_hears_below(self):
        observations = project_sound(event(), map(observer, ROOMS))
        self.assertEqual(len(observations), 5)
        self.assertEqual([entry.direction for entry in observations],
                         [SoundDirection.BELOW, SoundDirection.BELOW, SoundDirection.BELOW,
                          SoundDirection.NEARBY, SoundDirection.SAME_FLOOR])
        self.assertIn("At 20:07", observations[0].memory.text)
        self.assertIn("below you", observations[0].memory.text)
        self.assertEqual(observations[0].memory.source, "hearing")
        self.assertEqual(observations[0].memory.kind, "experience")
        self.assertEqual(observations[0].memory.round_number, 3)

    def test_remote_origin_is_ambiguous_between_rooms_on_same_floor(self):
        attic = observer("Attic")
        basement = project_sound(event("Basement"), (attic,))[0]
        cellar = project_sound(event("Cellar"), (attic,))[0]
        self.assertEqual(basement.memory, cellar.memory)
        self.assertNotIn("Basement", basement.memory.text)
        self.assertNotIn("Cellar", cellar.memory.text)
        kitchen = project_sound(event("Library"), (observer("Kitchen"),))[0]
        self.assertEqual(kitchen.direction, SoundDirection.SAME_FLOOR)
        self.assertNotIn("Library", kitchen.memory.text)

    def test_directions_cover_above_below_nearby_and_same_floor(self):
        for source in ROOMS:
            observations = project_sound(event(source), map(observer, ROOMS))
            for room, observation in zip(ROOMS, observations):
                if room == source:
                    self.assertEqual(observation.direction, SoundDirection.NEARBY)
        self.assertEqual(project_sound(event("Attic"), (observer("Cellar"),))[0].direction,
                         SoundDirection.ABOVE)

    def test_struggle_reaches_only_rooms_sharing_a_wall_or_ceiling(self):
        neighbours = {
            "Attic": ("Kitchen", "Library"),
            "Kitchen": ("Attic", "Library", "Basement"),
            "Library": ("Attic", "Kitchen", "Cellar"),
            "Basement": ("Kitchen", "Cellar"),
            "Cellar": ("Library", "Basement"),
        }
        for source, adjacent in neighbours.items():
            heard = project_sound(event(source, SoundKind.STRUGGLE), map(observer, ROOMS))
            self.assertEqual([entry.recipient_body_id for entry in heard],
                             ["body:" + room for room in ROOMS if room == source or room in adjacent])
        below = project_sound(event("Basement", SoundKind.STRUGGLE), (observer("Kitchen"),))[0]
        self.assertEqual(below.direction, SoundDirection.BELOW)
        self.assertNotIn("Basement", below.memory.text)
        self.assertEqual(project_sound(event("Basement", SoundKind.STRUGGLE), (observer("Attic"),)), ())

    def test_cry_reaches_the_whole_house_without_identifying_the_source_room(self):
        for source in ROOMS:
            heard = project_sound(event(source, SoundKind.CRY), map(observer, ROOMS))
            self.assertEqual([entry.recipient_body_id for entry in heard],
                             ["body:" + room for room in ROOMS])
            for observation in heard:
                if observation.recipient_body_id != "body:" + source:
                    self.assertNotIn(source, observation.memory.text)

    def test_weapon_profiles_are_deterministic_and_silent_weapons_do_not_emit_sound(self):
        for weapon in ("bare", "pen", "blackmagic"):
            self.assertEqual(weapon_sound_kind(weapon), SoundKind.STRUGGLE)
        self.assertEqual(weapon_sound_kind("knife"), SoundKind.CRY)
        self.assertEqual(weapon_sound_kind("knife", muffled=True), SoundKind.STRUGGLE)
        for weapon in ("voodoo", "stopwatch", "love", "c4"):
            self.assertIsNone(weapon_sound_kind(weapon))
        for invalid in ("unknown", None):
            with self.assertRaises(ValueError):
                weapon_sound_kind(invalid)
        with self.assertRaises(ValueError):
            weapon_sound_kind("knife", muffled=1)

    def test_no_occupant_or_dead_body_receives_a_memory(self):
        self.assertEqual(project_sound(event(), ()), ())
        self.assertEqual(project_sound(event(), (observer("Attic", alive=False),)), ())

    def test_order_and_frozen_identity_survive_a_later_swap_or_movement(self):
        original = observer("Attic")
        second = observer("Library")
        snapshots = [original, second]
        observations = project_sound(event(), snapshots)
        snapshots[0] = replace(original, mind_id="new:mind", room="Cellar")
        self.assertEqual([entry.recipient_mind_id for entry in observations],
                         [original.mind_id, second.mind_id])
        self.assertEqual(observations, project_sound(event(), (original, second)))
        self.assertEqual(observations[0].receipt_key,
                         (3, event().event_id, original.body_id, original.mind_id))
        with self.assertRaises(FrozenInstanceError):
            observations[0].recipient_mind_id = "changed"

    def test_private_identifiers_never_appear_in_memory(self):
        recipient = SoundObserver("secret-body", "secret-mind", "Attic", True)
        observation = project_sound(event(), (recipient,))[0]
        for identifier in (event().event_id, recipient.body_id, recipient.mind_id):
            self.assertNotIn(identifier, observation.memory.text)
            self.assertNotIn(identifier, observation.memory.source)
        self.assertNotIn("killed", observation.memory.text)
        self.assertNotIn("scream", observation.memory.text)

    def test_only_explicit_sound_kind_is_narrated(self):
        for kind, expected in ((SoundKind.EXPLOSION, "explosion"),
                               (SoundKind.STRUGGLE, "physical struggle"),
                               (SoundKind.CRY, "cry of distress")):
            heard = project_sound(event(kind=kind), (observer("Basement"),))[0]
            self.assertIn(expected, heard.memory.text)
            self.assertNotIn("murder", heard.memory.text)

    def test_invalid_input_fails_instead_of_guessing_a_room_or_time(self):
        for room in ("Roof", "", None):
            with self.assertRaises(ValueError):
                event(room)
            with self.assertRaises(ValueError):
                SoundObserver("body", "mind", room, True)
        for minute in (-1, 2880, True, "20:07"):
            with self.assertRaises(ValueError):
                replace(event(), minute=minute)
        for night in (0, True, "3"):
            with self.assertRaises(ValueError):
                replace(event(), night=night)
        with self.assertRaises(ValueError):
            event(kind="explosion")
        with self.assertRaises(ValueError):
            replace(observer("Attic"), alive=1)
        with self.assertRaises(ValueError):
            replace(event(), event_id=" ")
        with self.assertRaises(ValueError):
            replace(observer("Attic"), mind_id=" ")

    def test_duplicate_recipients_and_untyped_inputs_fail(self):
        first = observer("Attic")
        for supplied in ((first, first), (first, replace(observer("Kitchen"), mind_id=first.mind_id)),
                         ("Attic",)):
            with self.assertRaises(ValueError):
                project_sound(event(), supplied)
        with self.assertRaises(ValueError):
            project_sound("explosion", ())
