"""Run-local catalogue challenges derived from committed actions and resolved votes."""


class CatalogueProgress:
    def __init__(self):
        self._seen_events = set()
        self._seen_votes = set()
        self._awarded = set()
        self._banana_minds = set()
        self._used_types = set()
        self._throw_voice_days = set()
        self._punched_minds = {}
        self._survived_vote = False
        self._former_bodies = set()
        self._tea_nights = set()
        self._thunder_nights = set()
        self._camera_victim_days = set()

    def record_camera_victim(self, day):
        if type(day) is not int or day < 1:
            raise ValueError("A camera victim requires a positive night")
        self._camera_victim_days.add(day)

    def _award(self, event_type):
        if event_type in self._awarded:
            return ()
        self._awarded.add(event_type)
        return (event_type,)

    def record_items(self, events):
        rewards = []
        for event in events:
            if event.event_id in self._seen_events:
                continue
            self._seen_events.add(event.event_id)
            if event.event_type == "tea_started":
                self._tea_nights.add(event.day)
            if event.event_type == "sound_cover_armed":
                self._thunder_nights.add(event.due_day)
            if self._tea_nights & self._thunder_nights:
                rewards.extend(self._award("tea_and_thunder_same_night"))
            if event.event_type == "soul_exchange_requested":
                self._former_bodies.add(event.actor_body_id)
            if (event.event_type == "apparent_speech" and event.item_id == "throw_voice") and event.target_body_id in self._former_bodies:
                rewards.extend(self._award("former_body_voice_used"))
            if (event.event_type in {"entry_chime_triggered", "entrant_slipped", "room_trap_triggered"}
                    and event.origin is not None and event.origin == event.recipient_mind_id):
                rewards.extend(self._award("own_placed_hazard_triggered"))
            if event.event_type == "legendary_loan_accepted":
                rewards.extend(self._award("legendary_loan_accepted"))
            if event.event_type == "public_punch":
                self._punched_minds.setdefault(event.day, set()).add(event.subject_mind_id or event.subject_body_id)
            if event.event_type == "banana_given":
                if self._survived_vote:
                    rewards.extend(self._award("banana_after_survived_vote"))
                self._banana_minds.add(event.recipient_mind_id or event.target_body_id)
                if len(self._banana_minds) >= 2:
                    rewards.extend(self._award("two_banana_recipients"))
            if event.event_type == "item_used":
                self._used_types.add(event.item_id)
                if event.item_id == "cupids_dare":
                    rewards.extend(self._award("cupid_used"))
                if event.item_id == "throw_voice":
                    self._throw_voice_days.add(event.day)
                if len(self._used_types) >= 3:
                    rewards.extend(self._award("three_item_types_used"))
                if {"love_potion", "soul"} <= self._used_types:
                    rewards.extend(self._award("love_and_soul_used"))
        return tuple(rewards)

    def record_survived_vote(self, snapshot, result, ballots, *, owner_alive):
        """Call only after execution and all dependent deaths have resolved.

        Ballots are the actual final ballots used for the tally, with proxies
        available on the immutable snapshot. A skipped election is not a vote.
        """
        if snapshot.vote_id != result.vote_id:
            raise ValueError("Vote snapshot and result must match")
        if result.vote_id in self._seen_votes:
            return ()
        self._seen_votes.add(result.vote_id)
        if not owner_alive or snapshot.skipped:
            return ()
        self._survived_vote = True
        rewards = []
        if any(day <= snapshot.day for day in self._camera_victim_days):
            rewards.extend(self._award("survived_camera_victim_vote"))
        effective = snapshot.effective_ballots(ballots)
        other_voters = {body.body_id for body in snapshot.voter_bodies
                        if body.body_id != snapshot.owner_body_id and snapshot.weights[body.body_id] > 0}
        if len(other_voters) >= 2 and all(effective.get(voter) == snapshot.owner_body_id
                                          for voter in other_voters):
            rewards.extend(self._award("survived_unanimous_vote"))
        owner = next(body for body in snapshot.voter_bodies if body.body_id == snapshot.owner_body_id)
        if owner.mind_identity in self._punched_minds.get(snapshot.day, ()):
            rewards.extend(self._award("survived_punched_vote"))
        if snapshot.day in self._throw_voice_days:
            rewards.extend(self._award("survived_throw_voice_vote"))
        counted_proxy = any(event.event_type == "proxy_ballot_counted" for event in result.events)
        counted_paper = any(event.event_type == "weighted_vote" and event.target_body_id == snapshot.owner_body_id
                            for event in result.events)
        if counted_proxy and counted_paper:
            rewards.extend(self._award("survived_proxy_paper_vote"))
        if (snapshot.owner_body_id not in snapshot.blocked_voters
                and snapshot.coalition_subject_id is None
                and ballots.get(snapshot.owner_body_id) == "NONE"):
            rewards.extend(self._award("survived_voluntary_abstention"))
        if any(target == snapshot.owner_body_id and voter not in snapshot.blocked_voters
               for voter, target in snapshot.proxy_votes):
            rewards.extend(self._award("survived_stolen_self_vote"))
        return tuple(rewards)
