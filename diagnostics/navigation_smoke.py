"""Exercise the released navigation, renderer and live Calendar feed on a Titano."""
import gc

import board
import supervisor
import usb_cdc

from app import config
from app.calendar_view import CalendarView
from app.dashboard import Dashboard
from app.feed import Feed, time_label
from app.hardware import Switches
from app.navigation import ACTIONS, DAY, EDIT, HOME, MONTH, TIMERS, WEEK, Navigation
from app.timers import EMPTY, RUNNING, Timers, diff

board.DISPLAY.rotation = config.ROTATION
display = Dashboard(board.DISPLAY)
timers = Timers()
navigation = Navigation(timers, 20800)
keys = Switches()
start = supervisor.ticks_ms()
feed = Feed(start)
calendar = CalendarView()
from app.feed import Receiver
receiver = Receiver(usb_cdc.data, feed, calendar=calendar)
print("Navigator GPIO scanner initialized", " ".join(config.KEY_PINS))
tick = 1000


def gesture(first, chord=False, duration=40, settle=True):
    global tick
    navigation.edge(first, True, tick)
    if chord:
        navigation.edge(1 - first, True, tick + 16)
    navigation.edge(first, False, tick + duration)
    if chord:
        navigation.edge(1 - first, False, tick + duration + 16)
    tick += duration + 100
    if settle:
        tick += config.DOUBLE_MS
        navigation.expire(tick)
    display.render(navigation, feed, calendar, tick)


def require_calendar(view):
    assert navigation.view == view, "Incorrect calendar screen"
    began = supervisor.ticks_ms()
    while diff(supervisor.ticks_ms(), began) < 18000:
        now = supervisor.ticks_ms()
        receiver.poll(now)
        receiver.browse(navigation, now)
        response = calendar.response
        if response and response["status"] == "ok":
            display.render(navigation, feed, calendar, now)
            if view == MONTH:
                assert len(response["counts"]) == 42 and not response["rows"]
            elif view == WEEK:
                assert len(response["counts"]) == 7
            else:
                assert len(response["counts"]) == 1
            gc.collect()
            print("Live calendar rendered", view, "free bytes", gc.mem_free())
            return
    print("Could not verify live calendar response", view, calendar.response["status"] if calendar.response else "no response")
    raise RuntimeError("Calendar smoke test timed out")


while diff(supervisor.ticks_ms(), start) < 10000 and not (feed.clock and feed.agenda):
    receiver.poll(supervisor.ticks_ms())
assert feed.clock and feed.agenda, "Live Home feed did not arrive"
navigation.update_today((feed.utc + feed.clock["offset"]) // 86400)
display.render(navigation, feed, calendar, supervisor.ticks_ms())
assert time_label(18, 45) == "18:45"
gesture(0, True)
require_calendar(WEEK)
gesture(1)
gesture(1, duration=700)
require_calendar(MONTH)
gesture(0, duration=700)
gesture(1, True)
require_calendar(DAY)
gesture(0, True, settle=False)
gesture(1, True, settle=False)
assert navigation.view == MONTH
gesture(0, True, settle=False)
gesture(1, True, settle=False)
assert navigation.view == HOME
gesture(0)
gesture(0, True)
assert navigation.view == TIMERS
gesture(1)
gesture(1)
assert timers.selected == 2
gesture(0, True)
assert navigation.view == ACTIONS
gesture(0, True)
assert navigation.view == EDIT
gesture(1, settle=False)
gesture(1, settle=False)
assert navigation.minutes == 5
gesture(0, True, settle=False)
gesture(1, True, settle=False)
assert timers.slots[2].state == EMPTY and navigation.view == ACTIONS
gesture(0, True)
gesture(1)
gesture(0, True)
assert timers.slots[2].state == RUNNING and navigation.view == TIMERS
print("NAVIGATION SMOKE PASSED")
