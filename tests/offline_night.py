"""Explicit deterministic AI night choices for synchronous gameplay fixtures.

Domain operations and success callbacks still run. Async lifecycle tests should
use the real GameWindow worker instead of entering this context.
"""

from contextlib import ExitStack, contextmanager
from unittest.mock import patch

import main as game
from night_decisions import NightPlan, NightReaction


@contextmanager
def offline_night_decisions():
    def plan_night(runtime, context, available_rooms, reserved_room=None, *, trace_scope=None):
        return NightPlan((reserved_room,) if reserved_room is not None else tuple(available_rooms))

    def react_night(runtime, context, situation, *, trace_scope=None):
        if situation.must_leave:
            return NightReaction("leave", situation.destinations[0], True)
        return NightReaction("stay", None, False)

    def immediate(window, operation, on_success, status, *, guard=None, trace_task="night_decision"):
        if guard is None or guard():
            on_success(operation(None))

    with ExitStack() as stack:
        stack.enter_context(patch.object(game.AIRuntime, "plan_night", plan_night))
        stack.enter_context(patch.object(game.AIRuntime, "react_night", react_night))
        stack.enter_context(patch.object(game.GameWindow, "submit_night_decision", immediate, create=True))
        yield
