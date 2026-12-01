"""Pure state boundaries for night reactions, physical travel and sourced reports."""

from dataclasses import FrozenInstanceError, replace
import unittest

from night_activity import (NightActivity, NightDelivery, NightFact, NightTransit, NightTrigger,
                            ReactionTicket, allocate_plans)
from night_decisions import NightPlan


def trigger(event="blast", minute=1200, *, must_leave=False):
    return NightTrigger(event, minute, "You heard a blast below you.", must_leave)


def fact(event="blast", minute=1200):
    return NightFact(event, minute, "I heard a blast below me.")


class NightActivityTests(unittest.TestCase):
    def setUp(self):
        self.state = NightActivity(3)

    def observe(self, event="blast", minute=1200, *, must_leave=False, body="body:one", mind="mind:one", personal=True):
        self.state.observe(body, mind, trigger(event, minute, must_leave=must_leave),
                           fact=fact(event, minute) if personal else None)
        return next(ticket for ticket in self.state.pending_tickets() if ticket.mind_id == mind)

    def test_queue_joins_unprocessed_events_in_time_order_and_freezes_snapshot(self):
        first = self.observe("later", 1204)
        self.assertIs(self.state.pending_tickets()[0], first)
        joined = self.observe("earlier", 1200, must_leave=True)
        self.assertNotEqual(first.ticket_id, joined.ticket_id)
        self.assertEqual([entry.event_id for entry in first.triggers], ["later"])
        self.assertEqual([entry.event_id for entry in joined.triggers], ["earlier", "later"])
        self.assertEqual([entry.event_id for entry in joined.facts], ["earlier", "later"])
        self.assertTrue(joined.must_leave)
        with self.assertRaises(FrozenInstanceError):
            first.mind_id = "other"

    def test_acknowledge_old_snapshot_preserves_new_trigger_and_is_idempotent(self):
        first = self.observe("first")
        self.observe("second", 1201)
        self.state.acknowledge(first)
        remaining = self.state.pending_tickets()[0]
        self.assertEqual([entry.event_id for entry in remaining.triggers], ["second"])
        self.state.acknowledge(first)
        self.assertIs(self.state.pending_tickets()[0], remaining)
        self.state.acknowledge(remaining)
        self.assertEqual(self.state.pending_tickets(), ())

    def test_repeated_observation_after_ack_does_not_requeue_and_changed_payload_fails(self):
        ticket = self.observe()
        self.state.acknowledge(ticket)
        self.assertFalse(self.state.observe("body:one", "mind:one", trigger(), fact=fact()))
        self.assertEqual(self.state.pending_tickets(), ())
        for body, update, account in (("changed-body", trigger(), fact()),
                                      ("body:one", replace(trigger(), text="Different"), fact()),
                                      ("body:one", trigger(), None)):
            with self.assertRaises(ValueError):
                self.state.observe(body, "mind:one", update, fact=account)
        self.assertEqual(self.state.pending_tickets(), ())

    def test_same_event_can_be_observed_by_separate_minds_without_identity_leak(self):
        one = self.observe()
        two = self.observe(body="body:two", mind="mind:two")
        self.assertEqual([ticket.mind_id for ticket in self.state.pending_tickets()], ["mind:one", "mind:two"])
        self.assertEqual(one.facts, two.facts)
        self.assertNotIn("body:", one.facts[0].account)

    def test_new_body_observation_replaces_pending_body_but_old_snapshot_stays_frozen(self):
        old = self.observe()
        new = self.observe("new", 1202, body="body:new")
        self.assertEqual(old.body_id, "body:one")
        self.assertEqual(new.body_id, "body:new")
        with self.assertRaises(ValueError):
            self.state.queue_move(old, "Attic", "Kitchen", 1203)
        self.assertEqual(self.state.transits, ())

    def test_movement_is_physical_sorted_and_exact_retries_replay_after_arrival(self):
        one = self.observe()
        two = self.observe("second", 1200, body="body:two", mind="mind:two")
        later = self.state.queue_move(one, "Attic", "Outside", 1204)
        earlier = self.state.queue_move(two, "Kitchen", "Cellar", 1200)
        self.assertEqual(later.arrival_minute, 1206)
        self.assertEqual(earlier.arrival_minute, 1202)
        self.assertEqual(self.state.transits, (earlier, later))
        self.assertIs(self.state.queue_move(one, "Attic", "Outside", 1204), later)
        self.state.acknowledge(one)
        self.assertIs(self.state.arrive(later.event_id), later)
        self.assertIs(self.state.arrive(later.event_id), later)
        self.assertIs(self.state.queue_move(one, "Attic", "Outside", 1204), later)
        self.assertEqual(self.state.transits, (earlier,))
        self.assertIsNone(self.state.arrive("unknown"))
        for destination, minute, share in (("Kitchen", 1204, False), ("Outside", 1205, False),
                                           ("Outside", 1204, True)):
            with self.assertRaises(ValueError):
                self.state.queue_move(one, "Attic", destination, minute, share=share)

    def test_one_in_flight_per_mind_and_no_teleport_same_room_or_past_move(self):
        ticket = self.observe()
        for source, destination, minute in (("Attic", "Attic", 1200), (None, "Outside", 1200),
                                             ("Attic", "Kitchen", 1199), ("Roof", "Kitchen", 1200),
                                             ("Attic", "Roof", 1200), ("Attic", "Kitchen", 1439)):
            with self.assertRaises(ValueError):
                self.state.queue_move(ticket, source, destination, minute)
        self.assertEqual(self.state.transits, ())
        self.state.queue_move(ticket, "Attic", "Kitchen", 1200)
        self.state.acknowledge(ticket)
        second = self.observe("new", 1201)
        with self.assertRaises(ValueError):
            self.state.queue_move(second, "Kitchen", "Cellar", 1201)

    def test_budget_allows_only_one_extra_mandatory_outside_escape(self):
        for index, (source, destination) in enumerate((("Attic", "Kitchen"), ("Kitchen", "Library"))):
            ticket = self.observe(str(index), 1200 + index * 3)
            transit = self.state.queue_move(ticket, source, destination, 1200 + index * 3)
            self.state.acknowledge(ticket)
            self.state.arrive(transit.event_id)
        ordinary = self.observe("over-budget", 1206)
        with self.assertRaises(ValueError):
            self.state.queue_move(ordinary, "Library", "Outside", 1206)
        self.state.acknowledge(ordinary)
        emergency = self.observe("emergency", 1206, must_leave=True)
        with self.assertRaises(ValueError):
            self.state.queue_move(emergency, "Library", "Cellar", 1206)
        transit = self.state.queue_move(emergency, "Library", "Outside", 1206)
        self.state.acknowledge(emergency)
        self.state.arrive(transit.event_id)
        again = self.observe("again", 1209, must_leave=True)
        with self.assertRaises(ValueError):
            self.state.queue_move(again, "Kitchen", "Outside", 1209)
        self.assertEqual(self.state.transits, ())

    def test_invalid_move_does_not_consume_budget_or_create_share_intent(self):
        ticket = self.observe()
        with self.assertRaises(ValueError):
            self.state.queue_move(ticket, "Attic", "Attic", 1200, share=True)
        self.assertEqual(self.state.deliver("mind:one", "Alex", (("body:two", "mind:two"),), 1200), ())
        self.assertEqual(self.state.queue_move(ticket, "Attic", "Outside", 1200).destination, "Outside")

    def test_public_budget_queries_track_transits_normal_cap_and_emergency_escape(self):
        self.assertEqual(self.state.moves_used("mind:one"), 0)
        self.assertTrue(self.state.can_depart("mind:one"))
        for index, (source, destination) in enumerate((("Attic", "Kitchen"), ("Kitchen", "Library"))):
            ticket = self.observe(str(index), 1200 + index * 3)
            transit = self.state.queue_move(ticket, source, destination, 1200 + index * 3)
            self.assertEqual(self.state.moves_used(ticket.mind_id), index + 1)
            self.assertFalse(self.state.can_depart(ticket.mind_id))
            self.assertFalse(self.state.can_depart(ticket.mind_id, must_leave=True))
            self.state.acknowledge(ticket)
            self.state.arrive(transit.event_id)
        self.assertFalse(self.state.can_depart("mind:one"))
        self.assertTrue(self.state.can_depart("mind:one", must_leave=True))
        ticket = self.observe("emergency", 1206, must_leave=True)
        transit = self.state.queue_move(ticket, "Library", "Outside", 1206)
        self.assertEqual(self.state.moves_used(ticket.mind_id), 3)
        self.assertFalse(self.state.can_depart(ticket.mind_id, must_leave=True))
        self.state.arrive(transit.event_id)
        self.assertFalse(self.state.can_depart(ticket.mind_id, must_leave=True))
        self.assertIs(self.state.queue_move(ticket, "Library", "Outside", 1206), transit)
        self.assertEqual(self.state.moves_used(ticket.mind_id), 3)
        self.assertEqual(self.state.moves_used("other-mind"), 0)
        self.assertTrue(self.state.can_depart("other-mind"))

    def test_public_budget_queries_validate_inputs_and_allow_emergency_with_zero_normal_moves(self):
        for mind in (None, "", " ", 1):
            with self.assertRaises(ValueError):
                self.state.moves_used(mind)
            with self.assertRaises(ValueError):
                self.state.can_depart(mind)
        for value in (None, 1, "true"):
            with self.assertRaises(ValueError):
                self.state.can_depart("mind", must_leave=value)
        state = NightActivity(1, max_moves=0)
        self.assertFalse(state.can_depart("mind"))
        self.assertTrue(state.can_depart("mind", must_leave=True))
        self.assertEqual(state.moves_used("mind"), 0)

    def test_acknowledged_or_forged_ticket_cannot_create_a_new_move(self):
        ticket = self.observe()
        self.state.acknowledge(ticket)
        with self.assertRaises(ValueError):
            self.state.queue_move(ticket, "Attic", "Outside", 1200)
        with self.assertRaises(ValueError):
            self.state.acknowledge(replace(ticket, body_id="forged"))

    def test_cancel_removes_pending_travel_and_intent_without_erasing_receipts(self):
        ticket = self.observe()
        transit = self.state.queue_move(ticket, "Attic", "Kitchen", 1200, share=True)
        self.state.cancel("mind:one")
        self.state.cancel("mind:one")
        self.assertEqual(self.state.pending_tickets(), ())
        self.assertEqual(self.state.transits, ())
        self.assertIsNone(self.state.arrive(transit.event_id))
        self.assertEqual(self.state.deliver("mind:one", "Alex", (("two", "two"),), 1204), ())
        self.assertFalse(self.state.observe("body:one", "mind:one", trigger(), fact=fact()))
        self.assertIs(self.state.queue_move(ticket, "Attic", "Kitchen", 1200, share=True), transit)
        self.assertEqual(self.state.transits, ())

    def test_report_is_first_person_quoted_hearsay_and_excludes_self_and_direct_witnesses(self):
        ticket = self.observe()
        self.observe(body="body:witness", mind="mind:witness")
        self.state.intend_share(ticket.mind_id, ticket.facts)
        deliveries = self.state.deliver(ticket.mind_id, "Alex", (
            (ticket.body_id, ticket.mind_id), ("body:witness", "mind:witness"),
            ("body:listener", "mind:listener")), 1205)
        self.assertEqual(len(deliveries), 1)
        delivery = deliveries[0]
        self.assertEqual(delivery.mind_id, "mind:listener")
        self.assertEqual(delivery.source_mind_id, "mind:one")
        self.assertEqual(delivery.memory.text, 'At 20:05, Alex told you: "I heard a blast below me."')
        self.assertEqual(delivery.memory.source, "hearsay")
        self.assertEqual(delivery.memory.round_number, 3)
        self.assertEqual(delivery.memory.kind, "experience")
        self.assertNotIn("mind:", delivery.memory.text)
        self.assertNotIn("body:", delivery.memory.text)

    def test_reports_do_not_auto_become_personal_facts_or_create_new_witnesses(self):
        ticket = self.observe()
        self.state.intend_share(ticket.mind_id, ticket.facts)
        delivery, = self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1204)
        self.assertEqual(self.state.deliver("two", "Jerry", (("three", "three"),), 1205), ())
        with self.assertRaises(ValueError):
            self.state.intend_share("two", ticket.facts)
        self.state.observe("two", "two", NightTrigger(delivery.event_id, 1204, delivery.memory.text))
        listener_ticket = next(t for t in self.state.pending_tickets() if t.mind_id == "two")
        self.assertEqual(listener_ticket.facts, ())

    def test_share_intent_survives_move_and_reaches_new_people_once_per_event_and_mind(self):
        ticket = self.observe()
        transit = self.state.queue_move(ticket, "Attic", "Kitchen", 1200, share=True)
        self.state.acknowledge(ticket)
        self.state.arrive(transit.event_id)
        first = self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1202)
        self.assertEqual(len(first), 1)
        self.assertEqual(self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1203), ())
        second = self.state.deliver(ticket.mind_id, "Alex", (("three", "three"),), 1204)
        self.assertEqual(len(second), 1)
        # A body swap does not give the same mind a duplicate report.
        self.assertEqual(self.state.deliver(ticket.mind_id, "Other", (("other-body", "two"),), 1205), ())
        other = self.observe(body="other", mind="other")
        self.state.intend_share(other.mind_id, other.facts)
        self.assertEqual(self.state.deliver(other.mind_id, "Other", (("two", "two"),), 1206), ())

    def test_delivery_validates_all_recipients_before_emitting_anything(self):
        ticket = self.observe()
        self.state.intend_share(ticket.mind_id, ticket.facts)
        for recipients in ((("two", "two"), ("two", "three")), (("two", "two"), ("three", "two")),
                            (("two", "two"), ("bad",)), (("two", "two"), ("three", " "))):
            with self.assertRaises(ValueError):
                self.state.deliver(ticket.mind_id, "Alex", recipients, 1204)
        with self.assertRaises(ValueError):
            self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1199)
        self.assertEqual(len(self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1204)), 1)

    def test_share_only_accepts_exact_observed_facts_atomically(self):
        ticket = self.observe()
        with self.assertRaises(ValueError):
            self.state.intend_share(ticket.mind_id, (*ticket.facts, replace(fact(), account="Forged")))
        self.assertEqual(self.state.deliver(ticket.mind_id, "Alex", (("two", "two"),), 1204), ())
        with self.assertRaises(ValueError):
            self.state.observe("body", "mind", trigger(), fact=fact("different"))

    def test_counts_time_and_payload_types_are_strict(self):
        for kwargs in ({"night": True}, {"night": 0}, {"max_moves": -1}, {"max_moves": True},
                       {"travel_minutes": 0}, {"travel_minutes": 1.5}):
            with self.assertRaises(ValueError):
                NightActivity(**({"night": 1} | kwargs))
        for minute in (True, -1, 1440, "20:00"):
            with self.assertRaises(ValueError):
                trigger(minute=minute)
            with self.assertRaises(ValueError):
                fact(minute=minute)
        with self.assertRaises(ValueError):
            trigger(must_leave=1)
        ticket = self.observe()
        with self.assertRaises(ValueError):
            self.state.queue_move(ticket, "Attic", "Outside", 1200, share=1)
        with self.assertRaises(ValueError):
            ReactionTicket("id", "body", "mind", (), ())
        with self.assertRaises(ValueError):
            NightTransit("id", "body", "mind", "Attic", "Outside", 1200, 1200)


class NightAllocationTests(unittest.TestCase):
    def test_reservations_win_before_rankings_and_capacity_is_two(self):
        bodies = ("one", "two", "three", "four", "five")
        plans = {body: NightPlan(("Attic", "Library")) for body in bodies}
        result = allocate_plans(bodies, ("Attic", "Library", "Cellar"),
                                {"four": "Attic", "five": "Attic"}, plans)
        self.assertEqual(result, {"one": "Library", "two": "Library", "three": "Cellar",
                                  "four": "Attic", "five": "Attic"})

    def test_rank_order_then_stable_room_fallback_and_explicit_allocation_order(self):
        result = allocate_plans(("one", "two", "three"), ("Attic", "Library"), {},
                                {body: NightPlan(("Library",)) for body in ("one", "two", "three")},
                                order=("three", "two", "one"))
        self.assertEqual(result, {"one": "Attic", "two": "Library", "three": "Library"})
        self.assertEqual(allocate_plans(("one", "two", "three"), ("Attic", "Library"), {}, {}),
                         {"one": "Attic", "two": "Attic", "three": "Library"})

    def test_invalid_capacity_reservations_plans_and_order_fail(self):
        cases = ((("one", "one"), ("Attic",), {}, {}, None),
                 (("one", "two", "three"), ("Attic",), {}, {}, None),
                 (("one", "two", "three"), ("Attic", "Library"),
                  {"one": "Attic", "two": "Attic", "three": "Attic"}, {}, None),
                 (("one",), ("Attic",), {"unknown": "Attic"}, {}, None),
                 (("one",), ("Attic",), {"one": "Library"}, {}, None),
                 (("one",), ("Attic",), {}, {"one": NightPlan(("Library",))}, None),
                 (("one",), ("Attic",), {}, {"one": ("Attic",)}, None),
                 (("one",), ("Attic",), {}, {"unknown": NightPlan(("Attic",))}, None),
                 (("one",), ("Attic",), {}, {}, ("other",)))
        for bodies, rooms, reservations, plans, order in cases:
            with self.subTest(bodies=bodies, reservations=reservations), self.assertRaises(ValueError):
                allocate_plans(bodies, rooms, reservations, plans, order=order)


if __name__ == "__main__":
    unittest.main()
