"""Explicit deterministic AI night choices for synchronous gameplay fixtures.

Domain operations and lifecycle callbacks still run. Async lifecycle tests must
restore the real GameWindow worker at the boundary they exercise.
"""

from contextlib import ExitStack, contextmanager
from unittest.mock import patch

import main as game
from ai_runtime import AIRequestError
from night_decisions import NightPlan, NightReaction

REAL_NIGHT_PLANNING_WORKER = game.GameWindow.start_night_planning_worker

@contextmanager
def offline_night_decisions():
    def plan_night(runtime, context, available_rooms, reserved_room=None, *, trace_scope=None):
        return NightPlan((reserved_room,) if reserved_room is not None else tuple(available_rooms))

    def react_night(runtime, context, situation, *, trace_scope=None):
        if situation.must_leave:
            return NightReaction("leave", situation.destinations, None)
        return NightReaction("stay", (), None)

    def immediate(window, operation, on_success, status, *, guard=None, trace_task="night_decision"):
        if guard is None or guard():
            on_success(operation(None))

    def immediate_prefetch(window, operation, ready, failed, finished):
        try:
            result = operation()
        except AIRequestError as error:
            failed(str(error))
        else:
            ready(result)
        finally:
            finished()

    with ExitStack() as stack:
        stack.enter_context(patch.object(game.AIRuntime, "plan_night", plan_night))
        stack.enter_context(patch.object(game.AIRuntime, "react_night", react_night))
        stack.enter_context(patch.object(game.GameWindow, "submit_night_decision", immediate, create=True))
        stack.enter_context(patch.object(game.GameWindow, "start_night_planning_worker", immediate_prefetch))
        yield
