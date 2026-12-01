"""Run-local catalogue challenges derived from committed actions and resolved votes."""


class CatalogueProgress:
    def __init__(self):
        self._seen_events = set()
        self._seen_votes = set()
        self._awarded = set()
        self._banana_minds = set()
        self._used_types = set()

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
            if event.event_type == "banana_given":
                self._banana_minds.add(event.recipient_mind_id or event.target_body_id)
                if len(self._banana_minds) >= 2:
                    rewards.extend(self._award("two_banana_recipients"))
            if event.event_type == "item_used":
                self._used_types.add(event.item_id)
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
        rewards = []
        if (snapshot.owner_body_id not in snapshot.blocked_voters
                and snapshot.coalition_subject_id is None
                and ballots.get(snapshot.owner_body_id) == "NONE"):
            rewards.extend(self._award("survived_voluntary_abstention"))
        if any(target == snapshot.owner_body_id and voter not in snapshot.blocked_voters
               for voter, target in snapshot.proxy_votes):
            rewards.extend(self._award("survived_stolen_self_vote"))
        return tuple(rewards)
