"""Real Qt night replies preserve local knowledge, causal time and normal action choices."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_outdoor_night_world as outdoors
import test_night_arrivals_integration as arrivals
from night_decisions import NightReaction
from room_speech_ui import RoomSpeechPage
from tests.night_wait_helpers import wait_minutes, set_wait_until, end_night


class NightReplyGameplayTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = outdoors.OutdoorNightWorldTests.opening
    say = outdoors.OutdoorNightWorldTests.say
    open_night = arrivals.NightArrivalIntegrationTests.open_night

    def questioning(self, *, target='Alex'):
        self.calls = 0
        def react(context, situation, **kwargs):
            if context.character == 'Hank' and target in situation.people_here:
                self.calls += 1
                return NightReaction('stay', (), 'Where were you?', target)
            return NightReaction('stay', (), None)
        return self.stack.enter_context(patch.object(self.window.ai_runtime, 'react_night', side_effect=react))

    def ask_after_room_speech(self):
        w = self.opening()
        self.questioning()
        self.say('I have something to tell you.')
        self.assertTrue(w._night_reply_paused)
        self.assertTrue(w.night_reply_panel.isVisible())
        return w

    def reply(self, words='I was outside.'):
        w = self.window
        w.night_action_buttons['room_speech'].click()
        page = w.overlay_host.current_page
        self.assertIsInstance(page, RoomSpeechPage)
        self.assertNotIn('step', page.send_button.text())
        page.editor.setPlainText(words)
        page.send_button.click()
        return page

    def test_repeated_normal_speech_stays_available_after_multiple_addressed_replies(self):
        w = self.ask_after_room_speech()
        self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (6, 1141))
        for index in range(3):
            self.reply(f'This is answer {index}.')
            self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (6, 1142 + index))
            self.assertTrue(w._night_reply_paused)
            self.assertTrue(w.tactical_available())
        self.assertEqual(self.calls, 4)
        for name in ('Hank', 'Dave', 'Jerry', 'Debra', 'Owen'):
            texts = [record.text for record in w.characters[name]['experiences']]
            for index in range(3):
                self.assertIn(f'At 19:0{index + 1}, Alex said outside the house: "This is answer {index}."', texts)

    def test_waiting_instead_of_replying_creates_no_player_speech(self):
        w = self.ask_after_room_speech()
        before = (w.tactical_night.minute, w.tactical_night.remaining)
        spoken = tuple(line for line in w._night_local_dialogue[w.player_owner_id] if line.speaker_mind_id == w.mind_id('Alex'))
        wait_minutes(w, 1)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (before[0] + 1, before[1]))
        self.assertEqual(tuple(line for line in w._night_local_dialogue[w.player_owner_id] if line.speaker_mind_id == w.mind_id('Alex')), spoken)
        self.assertIsNone(w.night_reply_opportunity)
        self.assertTrue(w.tactical_available())

    def test_group_speech_or_addressing_someone_else_does_not_offer_a_reply(self):
        for addressee in (None, 'Dave'):
            with self.subTest(addressee=addressee):
                w = self.opening()
                target = w.body_id(addressee) if addressee else None
                w.commit_room_speech(w.body_id('Hank'), 'Where were you?', 'question-' + str(addressee),
                                     w._night_world_minute, addressee_body=target)
                self.assertFalse(w.pause_for_night_reply(active_settled=True))
                self.assertIsNone(w.night_reply_opportunity)

    def test_name_in_words_does_not_replace_explicit_recipient(self):
        w = self.opening()
        w.commit_room_speech(w.body_id('Hank'), 'Alex, where were you?', 'ambiguous', 1140)
        self.assertIsNone(w.night_reply_opportunity)

    def test_waiting_does_not_prevent_a_later_addressed_response_opportunity(self):
        w = self.ask_after_room_speech()
        self.reply()
        self.reply()
        wait_minutes(w, 1)
        self.assertEqual(w.tactical_night.remaining, 6)
        w.commit_room_speech(w.body_id('Hank'), 'What about you?', 'later-question',
            w._night_world_minute, addressee_body=w.body_id('Alex'))
        self.assertIsNotNone(w.night_reply_opportunity)
        self.assertTrue(w.pause_for_night_reply(active_settled=True))
        self.assertTrue(w.night_action_buttons['room_speech'].isEnabled())

    def test_end_night_is_cancelled_at_a_question_and_requires_a_new_explicit_end(self):
        w = self.opening()
        self.questioning()
        w.notice_night_event(w.body_id('Hank'), 'opening-question', 1140, 'You heard a voice nearby.')
        end_night(w)
        self.assertTrue(w._night_reply_paused)
        self.assertFalse(w._night_finalizing)
        self.assertFalse(w.tactical_night.closed)
        self.assertIsNone(w._night_until)
        self.assertTrue(w.tactical_available())
        self.reply()
        self.assertFalse(w._night_reply_paused)
        self.assertFalse(w.tactical_night.closed)
        self.assertEqual((w.tactical_night.minute, w._night_world_minute), (1141, 1141))
        heard = w._night_local_dialogue[w.mind_id('Hank')]
        self.assertTrue(any(line.text == 'I was outside.' and line.speaker == 'Alex' for line in heard))
        self.assertTrue(w.night_activity.pending_tickets())
        with patch.object(w.ai_runtime, 'react_night', return_value=NightReaction('stay', (), None)):
            end_night(w)
        self.assertTrue(w.tactical_night.closed)
        self.assertEqual((w.tactical_night.minute, w._night_world_minute), (1500, 1500))
        self.assertEqual(w.phase, 'conversation')

    def test_passive_wait_interrupts_at_the_question_without_rewriting_its_receipt(self):
        w = self.opening()
        self.questioning()
        w.notice_night_event(w.body_id('Hank'), 'opening-question', 1140, 'You heard a voice nearby.')
        set_wait_until(w, 1440)
        w.loiter_button.click()
        self.assertTrue(w._night_reply_paused)
        wait = w.tactical_night.actions[-1]
        self.assertEqual((wait.kind, wait.ended_minute, w.tactical_night.minute), ('wait', 1440, 1140))
        self.reply()
        self.assertEqual(w._night_world_minute, 1141)
        self.assertEqual(w.tactical_night.minute, 1141)
        self.assertIn(wait, w.tactical_night.actions)
        self.assertEqual(wait.ended_minute, 1440)
        self.assertEqual(w.tactical_night.actions[-1].kind, 'room_speech')
        self.assertEqual(w.tactical_night._wait_interruptions[wait.receipt_id].minute, 1140)
        wait_minutes(w, 1)
        self.assertEqual((w._night_world_minute, w.tactical_night.minute), (1142, 1142))
        self.assertEqual(w.tactical_night.remaining, 6)
        self.assertTrue(w.tactical_available())

    def test_no_reply_after_bedtime_or_without_actual_presence(self):
        w = self.opening()
        w._night_world_minute = 1500
        w.commit_room_speech(w.body_id('Hank'), 'Are you there?', 'too-late', 1500,
                             addressee_body=w.body_id('Alex'))
        self.assertIsNone(w.night_reply_opportunity)
        w._night_world_minute = 1140
        w._night_outside.remove(w.body_id('Hank'))
        self.assertFalse(w.commit_room_speech(w.body_id('Hank'), 'Are you there?', 'absent', 1140,
                                             addressee_body=w.body_id('Alex')))
        self.assertIsNone(w.night_reply_opportunity)

    def test_reply_needs_no_remaining_steps_and_duplicate_submit_is_ignored(self):
        w = self.ask_after_room_speech()
        w.tactical_night._remaining = 0
        w.refresh_night_actions()
        page = self.reply()
        before = len(w.history_records), w.tactical_night.minute
        page.submitted.emit('A duplicate delivery.')
        self.assertEqual((len(w.history_records), w.tactical_night.minute), before)
        self.assertEqual(w.tactical_night.remaining, 0)

    def test_question_allows_moving_immediately_instead_of_replying(self):
        w = self.ask_after_room_speech()
        self.assertTrue(w.tactical_available())
        w.tactical_move('Kitchen')
        self.assertIsNone(w.night_movement_intents.pending)
        self.assertEqual(w.night_arrivals.committed_room, 'Kitchen')
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertFalse(w._night_reply_paused)
        self.assertIsNone(w.night_reply_opportunity)

    def fleeing_question(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        w.selected_weapon = self.weapon('knife')
        w.tactical_move('Kitchen')
        def react(context, situation, **kwargs):
            if context.character == 'Hank':
                return NightReaction('leave', ('Library',), 'What happened?', 'Alex')
            if context.character == 'Dave':
                return NightReaction('leave', ('Attic',), None)
            return NightReaction('stay', (), None)
        self.stack.enter_context(patch.object(w.ai_runtime, 'react_night', side_effect=react))
        minute = w._night_world_minute
        for name in ('Hank', 'Dave'):
            w.notice_night_event(w.body_id(name), 'question-scene', minute, 'You heard something nearby.')
        set_wait_until(w, minute + 5)
        w.loiter_button.click()
        self.assertTrue(w._night_reply_paused)
        self.assertTrue(w.tactical_available())
        return w, minute

    def test_attack_can_replace_reply_before_scheduled_departure(self):
        w, minute = self.fleeing_question()
        self.assertTrue(w.can_use_items())
        self.assertTrue(w.night_inventory_button.isEnabled())
        self.assertTrue(w.night_action_buttons['attack'].isEnabled())
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Hank')))
        w.night_action_buttons['attack'].click()
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertFalse(w._night_reply_paused)
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(w._night_world_minute, minute + 2)

    def test_answering_takes_a_minute_and_allows_the_scheduled_departure(self):
        w, minute = self.fleeing_question()
        self.reply('I heard nothing.')
        self.assertTrue(w.characters['Hank']['alive'])
        self.assertNotEqual(w.night_location(w.body_id('Hank')), 'Kitchen')
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(w._night_world_minute, minute + 1)

    def test_physical_events_precede_reactions_at_the_same_end_of_speech_minute(self):
        w = self.ask_after_room_speech()
        events = []
        original = w.ai_runtime.react_night
        def record_reaction(context, situation, **kwargs):
            events.append(('reaction', w._night_world_minute))
            return original(context, situation, **kwargs)
        w._night_impacts['physical-effect'] = (1142, 0, lambda: events.append(('physical', w._night_world_minute)))
        with patch.object(w.ai_runtime, 'react_night', side_effect=record_reaction):
            self.reply()
        self.assertEqual(events.count(('physical', 1142)), 1)
        self.assertTrue(any(kind == 'reaction' for kind, _ in events))
        physical = events.index(('physical', 1142))
        self.assertTrue(all(index > physical for index, (kind, minute) in enumerate(events)
                            if kind == 'reaction' and minute >= 1142))
        self.assertTrue(all(minute in (1141, 1142) for _, minute in events))
        self.assertEqual(w._night_world_minute, 1142)

    def assert_duplicate_appearance_recipient(self, *, human):
        w = self.opening()
        player, copy = w.body_id('Alex'), w.body_id('Dave')
        w.identity_state = w.identity_state.clone_appearance(player, copy)
        references = dict(w.night_local_references(None))
        target = references[player if human else copy]
        captured = []
        def react(context, situation, **kwargs):
            if context.character == 'Hank':
                captured.append(situation)
                return NightReaction('stay', (), 'Where were you?', target)
            return NightReaction('stay', (), None)
        with patch.object(w.ai_runtime, 'react_night', side_effect=react):
            self.say('Please tell us what happened.')
        self.assertNotEqual(references[player], references[copy])
        self.assertTrue(captured)
        self.assertEqual(len(captured[0].people_here), len(set(captured[0].people_here)))
        self.assertIn(references[player], captured[0].people_here)
        self.assertIn(references[copy], captured[0].people_here)
        line = next(line for line in w._night_local_dialogue[w.player_owner_id]
                    if line.speaker_mind_id == w.mind_id('Hank'))
        self.assertEqual(line.addressee, target)
        self.assertEqual(w._night_reply_paused, human)
        self.assertEqual(w.night_reply_opportunity is not None, human)
        if human:
            self.assertEqual(w.night_reply_opportunity.player_body_id, player)
        else:
            self.assertTrue(w.tactical_available())

    def test_duplicate_appearance_npc_question_does_not_offer_human_reply(self):
        self.assert_duplicate_appearance_recipient(human=False)

    def test_duplicate_appearance_human_question_routes_to_actual_human(self):
        self.assert_duplicate_appearance_recipient(human=True)

    def assert_stale_composer(self, change):
        w = self.ask_after_room_speech()
        w.night_action_buttons['room_speech'].click()
        page = w.overlay_host.current_page
        before = len(w.history_records), w.tactical_night.remaining
        if change == 'run':
            w.run_id += '-changed'
        elif change == 'identity':
            hank, dave = w.body_id('Hank'), w.body_id('Dave')
            w.identity_state = replace(w.identity_state, occupants=tuple(
                (body, dave if body == hank else hank if body == dave else mind)
                for body, mind in w.identity_state.occupants))
        else:
            w._night_outside.remove(w.body_id('Dave'))
        page.submitted.emit('Must not be committed.')
        self.assertEqual((len(w.history_records), w.tactical_night.remaining), before)

    def test_stale_composer_after_run_change_cannot_commit(self):
        self.assert_stale_composer('run')

    def test_stale_composer_after_speaker_mind_change_cannot_commit(self):
        self.assert_stale_composer('identity')

    def test_stale_composer_after_audience_change_cannot_commit(self):
        self.assert_stale_composer('audience')


if __name__ == '__main__':
    unittest.main()
