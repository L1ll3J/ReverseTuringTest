"""Drive actual wait controls while respecting perceptual interruptions."""
from time import monotonic

from PyQt5.QtTest import QTest


def set_wait_until(window, minute):
    """Select one absolute fictional clock time through the public widgets."""
    if type(minute) is not int:
        raise AssertionError("A fixture wait needs an integer minute")
    if not window.tactical_night.minute < minute <= window.night_arrivals.deadline_minute:
        raise AssertionError("A fixture cap must be later than now and within the night")
    picker = window.night_wait_picker
    picker.cancel_editing()
    picker.cap_button.click()
    choices = (picker.hour_buttons[minute // 60 % 24],
               picker.tens_buttons[minute % 60 // 10 * 10],
               picker.minute_buttons[minute % 10])
    for choice in choices:
        if not choice.isEnabled():
            raise AssertionError("The requested fixture time is not selectable")
        choice.click()
    if picker.requested_minute() != minute or picker.stage is not None:
        raise AssertionError("The real time controls did not commit the fixture cap")


def _settle(window):
    limit = monotonic() + 5
    while (getattr(window, '_tactical_busy', False)
           or getattr(window, '_night_work_busy', False) or window.ai_busy):
        if monotonic() >= limit:
            raise AssertionError("The wait did not return a settled decision boundary")
        QTest.qWait(5)


def wait_until(window, minute):
    """Deliberately continue waiting after each actual observed interruption."""
    if type(minute) is not int or minute < window.tactical_night.minute:
        raise AssertionError("A fixture must wait to a current or future minute")
    for _ in range(128):
        if window.tactical_night.minute == minute:
            return
        if window.game_over or window.phase != 'action' or window.tactical_night.closed:
            raise AssertionError("The night ended before the requested fixture time")
        before = window.tactical_night.minute, len(window.history_records)
        set_wait_until(window, minute)
        if not window.loiter_button.isEnabled():
            raise AssertionError("The requested custom-time wait is unavailable")
        window.loiter_button.click()
        _settle(window)
        after = window.tactical_night.minute, len(window.history_records)
        if window.tactical_night.minute > minute:
            raise AssertionError("Waiting passed the requested fixture time")
        if after == before:
            raise AssertionError("Waiting produced neither elapsed time nor an observation")
    raise AssertionError("Too many interruptions while reaching the fixture time")


def wait_minutes(window, minutes):
    """Continue for a fixture duration, bounded by the actual night deadline."""
    if type(minutes) is not int or minutes <= 0:
        raise AssertionError("A fixture duration must be positive minutes")
    target = min(window.tactical_night.minute + minutes, window.night_arrivals.deadline_minute)
    wait_until(window, target)


def wait_for_activity(window):
    set_wait_until(window, window.night_arrivals.deadline_minute)
    if not window.loiter_button.isEnabled():
        raise AssertionError("Waiting for activity is unavailable")
    window.loiter_button.click()
    _settle(window)


def end_night(window):
    """Choose End night and confirm through its actual player-facing page."""
    from unlock_ui import UnlockPage

    for _ in range(128):
        page = window.overlay_host.current_page
        if not isinstance(page, UnlockPage):
            break
        page.continue_button.click()
    else:
        raise AssertionError("Too many unlock notifications before ending the fixture night")
    button = window.night_action_buttons['end']
    if not button.isEnabled():
        raise AssertionError("Ending the fixture night is unavailable")
    button.click()
    page = getattr(window, 'end_night_confirmation_page', None)
    if page is not None and window.overlay_host.current_page is page:
        page.confirm_button.click()
    _settle(window)
