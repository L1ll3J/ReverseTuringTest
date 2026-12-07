"""A frozen, actually heard direct address during the night."""
from dataclasses import dataclass


@dataclass(frozen=True)
class NightReplyOpportunity:
    event_id: str
    run_id: str
    night: int
    speaker_body_id: str
    speaker_mind_id: str
    player_body_id: str
    room: str | None
    minute: int
