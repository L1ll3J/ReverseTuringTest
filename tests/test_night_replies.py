"""Finite free reply receipts cannot be replenished by zero-cost activity."""
from dataclasses import FrozenInstanceError, replace
import unittest

from night_replies import NightReplyBudget, NightReplyOpportunity
from tactical_night import NightAction


def question(event='one'):
    return NightReplyOpportunity(event, 'run', 1, 'speaker-body', 'speaker-mind',
                                 'player-body', 'Kitchen', 1200)


class NightReplyBudgetTests(unittest.TestCase):
    def test_two_replies_are_shared_and_free_waiting_does_not_reset_them(self):
        budget = NightReplyBudget()
        actions = [NightAction('move', 'move', 'Kitchen', 1199, 1200, 1)]
        for event in ('one', 'two'):
            item = question(event)
            self.assertTrue(budget.offer(item, actions))
            self.assertTrue(budget.resolve(item, replied=True))
            actions.append(NightAction('wait-' + event, 'wait', 'Kitchen', 1200, 1201, 0))
        self.assertFalse(budget.offer(question('three'), actions))
        self.assertEqual(budget.used, 2)
        actions.append(NightAction('speak', 'room_speech', 'Kitchen', 1201, 1202, 0))
        self.assertFalse(budget.offer(question('four'), actions))
        self.assertEqual(budget.used, 2)
        actions.append(NightAction('move-again', 'move', 'Library', 1202, 1203, 1))
        self.assertTrue(budget.offer(question('five'), actions))
        self.assertEqual(budget.used, 0)

    def test_duplicate_or_stale_reply_cannot_spend_or_reopen(self):
        budget = NightReplyBudget()
        item = question()
        self.assertTrue(budget.offer(item, ()))
        self.assertFalse(budget.resolve(replace(item), replied=True))
        self.assertTrue(budget.resolve(item, replied=True))
        self.assertFalse(budget.resolve(item, replied=True))
        self.assertFalse(budget.offer(item, ()))
        self.assertEqual(budget.used, 1)

    def test_silence_does_not_create_speech_or_use_a_reply(self):
        budget = NightReplyBudget()
        item = question()
        budget.offer(item, ())
        self.assertTrue(budget.resolve(item, replied=False))
        self.assertEqual(budget.used, 0)
        self.assertIsNone(budget.pending)
        self.assertFalse(budget.offer(item, ()))
        with self.assertRaises(FrozenInstanceError):
            item.room = 'Attic'

    def test_spending_invalidates_an_older_opportunity(self):
        budget = NightReplyBudget()
        item = question()
        budget.offer(item, ())
        budget.sync_spending((NightAction('new', 'item', 'Kitchen', 1200, 1201, 1),))
        self.assertIsNone(budget.pending)
        self.assertFalse(budget.resolve(item, replied=True))


if __name__ == '__main__':
    unittest.main()
