"""Decision novelty follows observed provenance, independently of remembered prose.

Origins identify the original perceiver and observation. They are scheduling
metadata, never evidence supplied to a character or verification of a claim.
"""


class NightReactionOrigins:
    def __init__(self):
        self._threats = {}
        self.begin_night()

    def begin_night(self):
        self._observations = {}
        self._considered = {}
        self._warning_opportunities = set()

    @staticmethod
    def _origins(origins):
        result = frozenset(tuple(origin) for origin in origins)
        if any(len(origin) != 2 or any(not isinstance(value, str) or not value.strip()
               for value in origin) for origin in result):
            raise ValueError('Reaction origins require an observer and observation')
        return result

    def observe(self, mind, event, *, origins=None, cause=None, reconsider=False, payload=None):
        origins = self._origins(origins if origins is not None else ((mind, cause or event),))
        key = mind, event
        previous = self._observations.get(key)
        receipt = origins, payload
        if previous is not None:
            if previous != receipt:
                raise ValueError('This reaction observation already has different origins')
            return False
        self._observations[key] = receipt
        considered = self._considered.setdefault(mind, set())
        novel = bool(origins - considered)
        considered.update(origins)
        return novel or bool(origins and reconsider)

    def for_events(self, mind, events):
        return frozenset(origin for event in events
                         for origin in self._observations.get((mind, event), (((mind, event),), None))[0])

    def mark_threat(self, mind, appearance, event):
        if not isinstance(appearance, str) or not appearance.strip():
            raise ValueError('A remembered threat requires a perceived appearance')
        self._threats.setdefault(mind, {}).setdefault(appearance, set()).add((mind, event))

    def encounter(self, mind, encountered, audience):
        """Offer warnings once per new actual recipient, or reconsider an actual threat.

        Encountered names are only newly encountered people, not every person who
        remained in the scene while an unrelated person arrived.
        """
        origins = set()
        for appearance in encountered:
            origins.update(self._threats.get(mind, {}).get(appearance, ()))
        considered = self._considered.get(mind, ())
        for recipient in audience:
            if recipient == mind:
                continue
            for origin in considered:
                key = mind, recipient, origin
                if origin not in self._considered.get(recipient, ()) and key not in self._warning_opportunities:
                    self._warning_opportunities.add(key)
                    origins.add(origin)
        return frozenset(origins)

    def forget(self, minds):
        minds = set(minds)
        self._observations = {key: origins for key, origins in self._observations.items() if key[0] not in minds}
        for mind in minds:
            self._considered.pop(mind, None)
            self._threats.pop(mind, None)
        self._warning_opportunities = {key for key in self._warning_opportunities
                                       if key[0] not in minds and key[1] not in minds}
