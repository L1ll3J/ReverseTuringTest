"""Offline physical-item and conversation adapter regression checks."""
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main as game
import test_item_integration as item_fixtures
from night_arrivals import NightArrivals
import test_love_potion_integration as love_fixtures
import test_night_behavior as night_fixtures
import test_runtime_regressions as runtime_fixtures
from ai_context import FeelingKind, SpeechProposal
from house_view import RoomObservation, observation_text
from game_rules import ItemEvent
from identity_state import IdentityState
from item_playstyles_gameplay import ItemPlaystylesGameplay
from night_perceptions import SoundEvent, SoundKind, SoundObserver, project_sound


class PerceptionContractTests(unittest.TestCase):
    def test_chime_never_identifies_an_entrant_and_thunder_is_outside(self):
        people = (SoundObserver('top', 'top-mind', 'Attic', True),
                  SoundObserver('middle', 'mid-mind', 'Kitchen', True),
                  SoundObserver('bottom', 'bottom-mind', 'Cellar', True))
        chime = project_sound(SoundEvent('chime', 1, 'Cellar', 1200, SoundKind.CHIME), people)
        self.assertEqual({record.recipient_body_id for record in chime}, {'middle', 'bottom'})
        self.assertTrue(all('tin-can chime' in record.memory.text for record in chime))
        thunder = project_sound(SoundEvent('thunder', 1, 'Cellar', 1200, SoundKind.THUNDER), people)
        self.assertEqual(len(thunder), 3)
        self.assertTrue(all('outside' in record.memory.text and 'below' not in record.memory.text for record in thunder))

    def test_anonymous_occupancy_is_distinct_from_empty_or_unknown(self):
        record = RoomObservation('attic', occupied_unknown=True, observed_at='20:00')
        text = observation_text(record)
        self.assertIn('Someone', text)
        self.assertNotIn('No one', text)
        self.assertFalse(record.known_names)
        with self.assertRaises(TypeError):
            replace(record, occupied_unknown='yes')

    def test_restore_appearance_does_not_restore_occupants_after_exchange(self):
        original = IdentityState.from_bodies('player', 'alex', ('dave',),
                                             appearance_names={'alex': 'Alex', 'dave': 'Dave'})
        changed = original.clone_appearance('alex', 'dave').exchange('dave')
        restored = changed.restore_appearances({'alex': 'Alex'})
        self.assertEqual(restored.player_body_id, 'dave')
        self.assertEqual(restored.appearance_name('alex'), 'Alex')
        self.assertEqual(restored.appearance_name('dave'), 'Dave')

    def test_event_time_uses_recorded_current_clocks_without_fabricating_a_default(self):
        event = SimpleNamespace(minute=None)
        host = SimpleNamespace(round_number=2, night_activity=None, tactical_night=None,
                               night_arrivals=None, _night_world_minute=1150)
        self.assertIsNone(ItemPlaystylesGameplay.item_event_minute(host, event))
        host.tactical_night = SimpleNamespace(night=2, minute=1205)
        self.assertEqual(ItemPlaystylesGameplay.item_event_minute(host, event), 1205)
        event.minute = 1195
        self.assertEqual(ItemPlaystylesGameplay.item_event_minute(host, event), 1195)

    def test_night_visible_event_has_local_audience_only(self):
        host = SimpleNamespace(phase='action', round_number=1, _night_world_minute=1200,
            night_activity=SimpleNamespace(night=1),
            item_event_minute=lambda event: event.minute,
            night_arrivals=SimpleNamespace(committed_room='Kitchen'),
            night_people=lambda room: (('dave', 'mind-dave', 'Dave'),),
            format_night_time=lambda minute: '20:00', notice_night_event=Mock(),
            record_history=Mock(), add_public_event=Mock())
        event = SimpleNamespace(phase='action', actor_room='Kitchen', minute=1200,
            event_id='gift', public_text='Alex gave Dave a banana.', target_body_id=None)
        ItemPlaystylesGameplay.project_item_public_event(host, event)
        host.add_public_event.assert_not_called()
        self.assertEqual(host.notice_night_event.call_args.args[:3], ('dave', 'gift:visible', 1200))
        self.assertIn('banana', host.notice_night_event.call_args.args[3])


class ConversationPlaystyleTests(unittest.TestCase):
    setUpClass = love_fixtures.LovePotionIntegrationTests.__dict__['setUpClass']
    setUp = love_fixtures.LovePotionIntegrationTests.setUp
    tearDown = love_fixtures.LovePotionIntegrationTests.tearDown

    def use(self, item_id, name=None, second=None):
        window = self.window
        entry = window.inventory.grant(item_id)
        with patch.object(window, 'run_single_response'):
            self.assertTrue(window.use_inventory_item(entry.instance_id,
                window.body_id(name) if name else None,
                secondary_body_id=window.body_id(second) if second else None))
        return entry

    def test_cold_shower_preserves_lived_love_without_future_hangover(self):
        self.use('love_potion', 'Dave')
        self.assertEqual(self.window.build_character_context('Dave').current_feelings[0].kind,
                         FeelingKind.INFATUATION)
        self.use('cold_shower', 'Dave')
        self.assertFalse(self.window.build_character_context('Dave').current_feelings)
        history = self.window.characters['Dave']['love_history']
        self.assertIsNone(history.pending)
        self.assertEqual(len(history.experiences.stages), 1)
        self.assertIsNotNone(history.experiences.stages[0].closed_round)
        self.assertIn('madly in love', history.experiences.stages[0].past_text)

    def test_proposal_records_impulse_and_actual_recipient_without_romance(self):
        self.use('proposal_ring', 'Dave', 'Jerry')
        actor = self.window.characters['Dave']['experiences']
        recipient = self.window.characters['Jerry']['experiences']
        self.assertTrue(any('impulse' in record.text and 'proposed to Jerry' in record.text for record in actor))
        self.assertTrue(any('Dave abruptly proposed to you' in record.text for record in recipient))
        self.assertFalse(self.window.build_character_context('Jerry').current_feelings)

    def test_laughter_discussion_is_public_and_requests_immediate_guarded_reply(self):
        window = self.window
        entry = window.inventory.grant('can_of_laughter')
        with patch.object(window, 'run_single_response') as response:
            self.assertTrue(window.use_inventory_item(entry.instance_id, window.body_id('Dave')))
        response.assert_called_once_with('Dave', item_reaction=True)
        self.assertTrue(any('Dave abruptly bursts into laughter' in record.text for record in window.public_events))
        self.assertTrue(any('You felt an overwhelming impulse and burst into laughter in front of the group.' == record.text
                            for record in window.characters['Dave']['experiences']))
        self.assertFalse(window.build_character_context('Dave').current_feelings)

    def test_repeated_moustache_keeps_first_underlying_appearance(self):
        self.use('false_moustache', 'Dave')
        self.use('false_moustache', 'Jerry')
        own_body = self.window.body_id(self.window.player_name)
        self.assertEqual(self.window.perceived_name(own_body), 'Jerry')
        self.window.expire_temporary_appearances()
        self.assertEqual(self.window.perceived_name(own_body), 'Alex')

    def test_moustache_preserves_body_anchored_required_reply(self):
        window = self.window
        window.append_speech('Detective', 'Alex, where were you?', 'Alex')
        anchor = window.required_reply_anchor
        body = window.body_id(window.player_name)
        self.assertTrue(window.player_reply_required())
        self.use('false_moustache', 'Dave')
        self.assertIs(window.required_reply_anchor, anchor)
        self.assertEqual(window.body_id(window.player_name), body)
        self.assertTrue(window.player_reply_required())
        self.assertFalse(window.pass_button.isEnabled())

    def test_round_robin_tracks_displaced_mind_after_soul_exchange(self):
        self.use('round_robin_bell')
        window = self.window
        mind = window.mind_id('Dave')
        window.handle_best_response(SpeechProposal(None, 'My open-floor turn.'), 'Dave')
        self.use('soul', 'Dave')
        self.assertEqual(window.player_name, 'Dave')
        self.assertEqual(window.mind_id('Alex'), mind)
        self.assertNotIn('Alex', {context.character for context in window.group_turn_snapshot().contexts})
        before = set(window._round_robin_spoken)
        window.handle_single_response('Alex', SpeechProposal(None, 'This body is unfamiliar.'), item_reaction=True)
        self.assertEqual(window._round_robin_spoken, before)
        remaining = tuple(context.character for context in window.group_turn_snapshot().contexts)
        for speaker in remaining:
            window.handle_best_response(SpeechProposal(None, 'My open-floor turn.'), speaker)
        self.assertIn('Alex', {context.character for context in window.group_turn_snapshot().contexts})
        window.handle_best_response(SpeechProposal(None, 'My next cycle.'), 'Alex')
        self.assertNotIn('Alex', {context.character for context in window.group_turn_snapshot().contexts})

    def test_hot_potato_releases_old_reply_but_new_direct_question_can_restore_it(self):
        window = self.window
        window.append_speech('Detective', 'Alex, where were you?', 'Alex')
        self.assertTrue(window.player_reply_required())
        self.use('hot_potato', 'Dave')
        self.assertFalse(window.player_reply_required())
        self.assertEqual(window.public_dialogue[-1].text, 'Alex, where were you?')
        self.assertTrue(any('asks Dave to answer' in event.text for event in window.public_events))
        window.append_speech('Dave', 'Alex, what do you say?', 'Alex', item_reaction=True)
        self.assertTrue(window.player_reply_required())

    def test_round_robin_enforces_two_complete_cycles_and_ignores_direct_or_item_speech(self):
        self.use('round_robin_bell')
        window = self.window
        eligible = tuple(context.character for context in window.group_turn_snapshot().contexts)
        self.assertNotIn(window.player_name, eligible)
        self.assertGreater(len(eligible), 1)
        for cycle in range(2):
            spoken = set()
            for speaker in eligible:
                current = {context.character for context in window.group_turn_snapshot().contexts}
                self.assertEqual(current, set(eligible) - spoken)
                before = set(window._round_robin_spoken)
                window.handle_single_response(speaker, SpeechProposal(None, 'A direct answer.'), direct_reply=True)
                window.handle_single_response(speaker, SpeechProposal(None, 'An item reaction.'), item_reaction=True)
                self.assertEqual(window._round_robin_spoken, before)
                self.assertEqual({context.character for context in window.group_turn_snapshot().contexts}, current)
                window.handle_best_response(SpeechProposal(None, f'Open-floor reply {cycle}.'), speaker)
                spoken.add(speaker)
                expected = set(eligible) - spoken or set(eligible)
                self.assertEqual({context.character for context in window.group_turn_snapshot().contexts}, expected)

    def test_round_robin_recomputes_eligibility_when_guests_die_or_become_muffled(self):
        self.use('round_robin_bell')
        window = self.window
        eligible = [context.character for context in window.group_turn_snapshot().contexts]
        first, dead, muffled, *remaining = eligible
        window.handle_best_response(SpeechProposal(None, 'My first turn.'), first)
        window.characters[dead]['alive'] = False
        self.use('muffle', muffled)
        self.assertEqual({context.character for context in window.group_turn_snapshot().contexts}, set(remaining))
        for speaker in remaining:
            window.handle_best_response(SpeechProposal(None, 'My turn.'), speaker)
        current = {context.character for context in window.group_turn_snapshot().contexts}
        self.assertEqual(current, {first, *remaining})
        window.handle_best_response(SpeechProposal(None, 'A new cycle.'), first)
        self.assertEqual({context.character for context in window.group_turn_snapshot().contexts}, set(remaining))

    def test_round_robin_only_committed_open_floor_replies_count(self):
        self.use('round_robin_bell')
        window = self.window
        with patch.object(window, 'start_ai_request'):
            window.run_single_response('Dave', item_reaction=True)
        self.assertFalse(window._round_robin_spoken)
        with patch.object(window, 'run_conversation_loop'):
            window.handle_best_response(SpeechProposal(None, 'I was alone.'), 'Dave')
        contexts = window.group_turn_snapshot().contexts
        self.assertNotIn('Dave', {context.character for context in contexts})
        self.assertEqual(window._round_robin_spoken, {window.body_id('Dave')})


class NightPlaystyleTests(unittest.TestCase):
    setUpClass = night_fixtures.NightBehaviorTests.__dict__['setUpClass']
    setUp = night_fixtures.NightBehaviorTests.setUp
    tearDown = night_fixtures.NightBehaviorTests.tearDown
    weapon = night_fixtures.NightBehaviorTests.weapon
    conversation = night_fixtures.NightBehaviorTests.conversation
    action = night_fixtures.NightBehaviorTests.action
    def open_night(self, placements=None):
        # Local item contracts begin with every participant physically in their room.
        def schedule(day, assignments):
            state = NightArrivals(day, assignments, rng=item_fixtures.ArrivalFixtureRng(),
                                  initial_count=1, start_minute=1170, gap_minutes=(2, 7),
                                  player_start_minute=1185, deadline_minute=1230)
            state.events = tuple(replace(event, minute=1170 + 2 * index)
                                 for index, event in enumerate(state.events))
            return state
        with patch.object(game, 'NightArrivals', side_effect=schedule):
            return night_fixtures.NightBehaviorTests.open_night(self, placements)

    enter = night_fixtures.NightBehaviorTests.enter
    memories = night_fixtures.NightBehaviorTests.memories

    def test_night_banana_costs_step_and_only_real_room_witnesses_remember(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        local = [name for name in window.room_assignments['Kitchen'] if window.characters[name]['alive']]
        self.assertTrue(local)
        target = local[0]
        entry = window.inventory.grant('banana')
        before = window.tactical_night.remaining
        public_before = tuple(window.public_events)
        self.assertTrue(window.use_inventory_item(entry.instance_id, window.body_id(target)))
        self.assertEqual(window.tactical_night.remaining, before - 1)
        self.assertEqual(tuple(window.public_events), public_before)
        self.assertTrue(any('banana' in record.text for record in self.memories(target)))
        self.assertFalse(any('banana' in record.text for record in self.memories('Debra')))
        self.assertTrue(window.tactical_available())
        gifts = [record for record in window.history_records if "gave" in record.text and "banana" in record.text]
        self.assertEqual(len(gifts), 1)

    def test_remote_physical_use_is_rejected_without_consumption_or_step(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        entry = window.inventory.grant('red_glove')
        before = window.tactical_night.remaining
        self.assertFalse(window.use_inventory_item(entry.instance_id, window.body_id('Dave'),
                                                   secondary_body_id=window.body_id('Debra')))
        self.assertIn(entry, window.inventory.entries)
        self.assertEqual(window.tactical_night.remaining, before)

    def prepare(self, item_id, room=None):
        window = self.window
        window.phase = 'conversation'
        window.round_number = 0
        entry = window.inventory.grant(item_id)
        # Discussion day one prepares night two; use the normal fixture's day-one start.
        window.round_number = 1
        self.assertTrue(window.use_inventory_item(entry.instance_id, room_id=room))
        return entry

    def test_player_peel_entry_really_retreats_without_reward(self):
        self.open_night()
        self.enter('Basement')
        peel = self.window.inventory.grant('banana_peel')
        self.assertTrue(self.window.use_inventory_item(peel.instance_id))
        self.enter('Cellar')
        window = self.window
        before = window.tactical_night.remaining
        window.choose_room('Basement')
        self.assertTrue(window.player_alive)
        self.assertIsNone(window.tactical_night.location)
        self.assertIsNone(window.night_arrivals.committed_room)
        self.assertIsNone(window.item_drafts.pending_offer)
        self.assertEqual(window.tactical_night.remaining, before - 1)
        self.assertTrue(window.tactical_available())
        history = '\n'.join(record.text for record in window.history_records)
        self.assertIn('retreated outside', history)
        self.assertTrue(any('bruise' in record.text for record in window.visible_playstyle_conditions()))

    def test_long_stick_disarms_at_real_entry_before_trap_death(self):
        self.prepare('booby_trap', 'Basement')
        self.prepare('long_stick')
        self.open_night()
        window = self.window
        window.choose_room('Basement')
        self.assertTrue(window.player_alive)
        self.assertEqual(window.tactical_night.location, 'Basement')
        self.assertIsNone(window.item_drafts.pending_offer)
        self.assertEqual(window.item_drafts.seen_nights, {window.round_number})
        self.assertFalse(window.item_deaths)

    def test_tea_records_only_invited_shared_interval(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        target = window.room_assignments['Kitchen'][0]
        entry = window.inventory.grant('tea_service')
        start = window.tactical_night.time
        steps = window.tactical_night.remaining
        hostname = window.perceived_actor(window.player_name)
        self.assertTrue(window.use_inventory_item(entry.instance_id, window.body_id(target)))
        self.assertEqual(window.tactical_night.remaining, steps - 1)
        self.assertNotIn(entry, window.inventory.entries)
        memories = self.memories(target)
        tea = [record.text for record in memories if 'shared tea' in record.text]
        self.assertEqual(len(tea), 1)
        self.assertIn(start, tea[0])
        self.assertIn(window.tactical_night.time, tea[0])
        self.assertIn(f'{hostname} had offered you a hot cup', tea[0])
        self.assertIn('a thoroughly enjoyable moment of peaceful company.', tea[0])
        host_records = [record.text for record in window.history_records if 'shared tea' in record.text]
        self.assertEqual(len(host_records), 1)
        self.assertIn('You had offered them a hot cup', host_records[0])
        for onlooker in window.room_assignments['Kitchen']:
            if onlooker != target:
                self.assertFalse(any('shared tea' in record.text for record in self.memories(onlooker)))
        self.assertFalse(any('shared tea' in record.text for record in self.memories('Debra')))
        self.assertFalse(any('shared tea' in record.text for record in window.public_events))
        window.round_number += 1
        self.assertIn(tea[0], [record.text for record in window.build_character_context(target).experiences])

    def test_slip_event_has_local_witnesses_and_departure_is_recorded_only_when_it_occurs(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        body = window.body_id('Dave')
        self.assertIn('Dave', window.room_assignments['Kitchen'])
        minute = window.tactical_night.minute
        event = ItemEvent('visible-slip', 'entrant_slipped', window.round_number,
                          item_id='banana_peel', target_body_id=body, target_name='Dave',
                          recipient_mind_id=window.mind_id('Dave'), room_id='Kitchen',
                          phase='action', minute=minute)
        # Exercise projection of an engine result against real current occupants.
        window.apply_item_events((event,))
        witness = [record.text for record in self.memories('Hank')]
        self.assertTrue(any('saw Dave slip on a banana peel' in text for text in witness))
        self.assertFalse(any('Dave leave' in text for text in witness))
        self.assertFalse(any('slip on a banana peel' in record.text for record in self.memories('Debra')))
        self.assertIn('Dave', window.room_assignments['Kitchen'])
        window.advance_reactive_world(minute + 2)
        self.assertNotIn('Dave', window.room_assignments['Kitchen'])
        self.assertTrue(any('saw Dave leave the Kitchen' in record.text for record in self.memories('Hank')))
        self.assertFalse(any('slip on a banana peel' in record.text for record in window.public_events))

    def test_npc_peel_forces_actual_move_without_inventing_a_corpse(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        peel = window.inventory.grant('banana_peel')
        self.assertTrue(window.use_inventory_item(peel.instance_id))
        self.assertFalse(any('slipped on a banana peel' in record.text for record in self.memories('Dave')))
        body = window.body_id('Dave')
        window.resolve_room_entry_items('subsequent-peel-entry', 'Kitchen', {body})
        window.advance_reactive_world(window.tactical_night.minute + 2)
        self.assertTrue(any('slipped on a banana peel' in record.text for record in self.memories('Dave')))
        self.assertNotIn('Dave', window.room_assignments['Kitchen'])
        self.assertFalse(window.item_deaths)

    def test_thunder_masks_remote_attack_but_not_local_witness(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        # Let both assigned guests arrive through the real clock.
        self.action('wait')
        window.selected_weapon = self.weapon('knife')
        entry = window.inventory.grant('thunder_bottle')
        self.assertTrue(window.use_inventory_item(entry.instance_id))
        people = [name for name in window.room_assignments['Kitchen'] if window.characters[name]['alive']]
        self.assertEqual(len(people), 2)
        self.action('attack', people[0])
        local = '\n'.join(record.text for record in self.memories(people[1]))
        remote = '\n'.join(record.text for record in self.memories('Jerry', source='hearing'))
        self.assertIn('thunder outside', remote)
        self.assertNotIn('cry of distress', remote)
        self.assertIn(f'{people[0]} screamed as Alex stabbed them in the Kitchen.', local)
        self.assertNotIn('cry of distress', local)
        self.assertTrue(any('saw' in record.text and 'kill' in record.text for record in self.memories(people[1])))

    def test_dowsing_outside_locates_chosen_guest_at_event_time_in_both_difficulties(self):
        self.open_night()
        window = self.window
        for easy in (True, False):
            window.show_room_allocations = easy
            body, _mind, name = next(person for room in window.night_rooms for person in window.night_people(room)
                                    if person[0] != window.body_id(window.player_name))
            room = window.night_location(body)
            start = window.tactical_night.time
            before = window.tactical_night.remaining
            entry = window.inventory.grant('dowsing_rod')
            self.assertTrue(window.use_inventory_item(entry.instance_id, body))
            observation = window.house_view.observations[room.lower()]
            self.assertIn(name, observation.known_names)
            self.assertEqual(observation.observed_at, start)
            self.assertEqual(window.tactical_night.remaining, before - 1)
            self.assertTrue(any(f'At {start}, the rod located {name} in the {room}.' == record.text
                                for record in window.history_records))

    def test_dowsing_roster_keeps_hidden_dead_and_no_location_is_ambiguous(self):
        self.open_night()
        window = self.window
        target = window.body_id('Debra')
        window.characters['Debra']['alive'] = False
        rod = window.inventory.grant('dowsing_rod')
        window.open_inventory()
        self.assertGreaterEqual(window.inventory_page.target_boxes[rod.instance_id].findData(target), 0)
        before = window.tactical_night.remaining
        self.assertTrue(window.use_inventory_item(rod.instance_id, target))
        self.assertEqual(window.tactical_night.remaining, before - 1)
        messages = [record.text for record in window.history_records if 'rod could not locate' in record.text]
        self.assertEqual(len(messages), 1)
        self.assertIn('Debra', messages[0])
        self.assertNotIn('dead', messages[0])

    def test_chime_entrant_sees_rig_and_nearby_hear_direction_without_identity(self):
        self.open_night()
        self.enter('Basement')
        window = self.window
        chime = window.inventory.grant('tin_can_chime')
        self.assertTrue(window.use_inventory_item(chime.instance_id))
        self.assertFalse(any('rig of tin cans' in record.text for record in window.history_records))
        self.enter('Cellar')
        self.enter('Basement')
        self.assertTrue(any('rig of tin cans' in record.text for record in window.history_records))
        heard = [record.text for record in self.memories('Debra', source='hearing') if 'tin-can chime' in record.text]
        self.assertEqual(len(heard), 1)
        self.assertIn('below you', heard[0])
        self.assertNotIn('Alex', heard[0])

    def test_laughter_night_has_actual_local_act_and_impulse_without_forced_feeling(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        target = window.body_id('Dave')
        entry = window.inventory.grant('can_of_laughter')
        public = tuple(window.public_events)
        self.assertTrue(window.use_inventory_item(entry.instance_id, target))
        self.assertEqual(tuple(window.public_events), public)
        self.assertTrue(any('You felt an overwhelming impulse and burst into laughter' in record.text
                            for record in self.memories('Dave')))
        self.assertTrue(any('Dave abruptly bursts into laughter' in record.text for record in self.memories('Hank')))
        self.assertFalse(any('laughter' in record.text for record in self.memories('Debra')))
        self.assertFalse(window.build_night_context('Dave').current_feelings)

    def defer_attack(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        item = window.inventory.grant('borrowed_time')
        self.assertTrue(window.use_inventory_item(item.instance_id))
        self.action('attack', 'Dave')
        self.assertTrue(window.characters['Dave']['alive'])
        self.assertTrue(window.night_attacks[-1]['deferred'])
        return window

    def test_borrowed_victim_remembers_pleasant_encounter_others_remember_attack(self):
        window = self.defer_attack()
        victim = [record.text for record in self.memories('Dave')]
        self.assertTrue(any('pleasant encounter with Alex' in text and 'mildly warmer' in text for text in victim))
        self.assertFalse(any('saw Alex attack Dave' in text for text in victim))
        witness = [record.text for record in self.memories('Hank')]
        self.assertTrue(any('saw Alex attack Dave' in text for text in witness))
        self.assertFalse(window.item_deaths)
        self.assertFalse(window.victims_last_night)

    def test_borrowed_deadline_waits_following_night_and_uses_current_body_room_once(self):
        window = self.defer_attack()
        window.resolve_borrowed_night_deadlines()
        self.assertTrue(window.characters['Dave']['alive'])
        window.round_number += 1
        window.room_assignments['Kitchen'].remove('Dave')
        window.room_assignments['Library'].append('Dave')
        with patch.object(window, 'queue_progress') as progress:
            window.resolve_borrowed_night_deadlines()
            window.resolve_borrowed_night_deadlines()
        self.assertFalse(window.characters['Dave']['alive'])
        death = next(record for record in window.item_deaths.values() if record.body_id == window.body_id('Dave'))
        self.assertEqual(death.room_id, 'Library')
        self.assertEqual(progress.call_args_list.count(unittest.mock.call('player_kill')), 1)

    def test_borrowed_survives_morning_then_dies_before_following_morning(self):
        window = self.defer_attack()
        self.action('end')
        self.assertTrue(window.characters['Dave']['alive'])
        self.assertEqual(window.phase, 'conversation')
        window.round_number += 1
        self.open_night()
        self.action('end')
        self.assertFalse(window.characters['Dave']['alive'])
        self.assertEqual(window.phase, 'conversation')
        self.assertTrue(any("Dave's body was found" in record.text for record in window.public_events))

    def test_borrowed_earlier_death_cancels_deadline(self):
        window = self.defer_attack()
        decision = window.resolve_death('Dave', 'another-normal-attack', caused_by_player=True)
        self.assertTrue(decision.killed)
        window.round_number += 1
        with patch.object(window, 'queue_progress') as progress:
            window.resolve_borrowed_night_deadlines()
        self.assertFalse(progress.called)
        self.assertFalse(window.item_rules.deferred_deaths)

    def test_inventory_disables_discussion_items_and_has_no_remote_targets(self):
        self.open_night()
        self.enter('Kitchen')
        window = self.window
        revolver = window.inventory.grant('revolver')
        banana = window.inventory.grant('banana')
        window.open_inventory()
        self.assertFalse(window.inventory_page.use_buttons[revolver.instance_id].isEnabled())
        targets = window.inventory_page.target_boxes[banana.instance_id]
        self.assertEqual(targets.findData(window.body_id('Debra')), -1)
        self.assertGreaterEqual(targets.findData(window.body_id('Dave')), 0)


class LegacyItemProjectionTests(unittest.TestCase):
    setUpClass = runtime_fixtures.RuntimeRegressionTests.__dict__['setUpClass']
    setUp = runtime_fixtures.RuntimeRegressionTests.setUp
    tearDown = runtime_fixtures.RuntimeRegressionTests.tearDown

    def test_legacy_guardian_blast_uses_real_local_audience_without_inventing_time(self):
        window = self.window
        window.phase = 'conversation'
        window.round_number = 1
        window.ensure_identity_state()
        guardian = window.inventory.grant('guardian_angel')
        self.assertTrue(window.use_inventory_item(guardian.instance_id))
        window.exchange_player_mind(window.body_id('Dave'))
        window.phase = 'action'
        window.selected_weapon = next(weapon for weapon in window.weapons if weapon['id'] == 'c4')
        window.c4_target_room = 'Attic'
        window.room_assignments = {room: [] for room in window.rooms}
        window.room_assignments['Attic'] = ['Alex', 'Jerry']
        window.room_assignments['Kitchen'] = ['Hank']
        window.new_crime_scenes = []
        window.room_buttons_widget.show()
        with patch.object(window, 'prepare_room_entry', return_value=True), patch.object(window, 'finish_night'):
            window.finish_room_choice('Kitchen')
        self.assertTrue(window.characters['Alex']['alive'])
        local = [record.text for record in window.characters['Alex']['experiences'] if 'Against all expectation' in record.text]
        self.assertEqual(local, ['In the Attic, A blinding light flashes for a second. Against all expectation, Alex survives.'])
        self.assertFalse(any('Against all expectation' in record.text for record in window.characters['Hank']['experiences']))
        self.assertFalse(any('Against all expectation' in record.text for record in window.public_events))


if __name__ == '__main__':
    unittest.main()
