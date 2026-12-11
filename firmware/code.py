"""PyPortal Titano USB desk dashboard."""
import gc

import board
import supervisor
import usb_cdc

from app import config
from app.calendar_view import CalendarView
from app.dashboard import Dashboard
from app.feed import Feed, Receiver
from app.hardware import Brightness, Chime, Switches, touchscreen
from app.navigation import Navigation, TIMERS, ACTIONS
from app.timers import Timers, after, diff


def main():
    display = board.DISPLAY
    if config.ROTATION not in (90, 270):
        raise ValueError("Set ROTATION to 90 or 270 for portrait")
    display.rotation = config.ROTATION
    touch = touchscreen(display)
    brightness = Brightness(display)
    switches = Switches()
    chime = Chime()
    screen = Dashboard(display)
    now = supervisor.ticks_ms()
    timers = Timers()
    controls = Navigation(timers, 10957)
    feed = Feed(now)
    calendar = CalendarView()
    receiver = Receiver(usb_cdc.data, feed, calendar=calendar)
    next_render = next_touch = next_dim = now
    last_render = None
    touched = False
    last_loop = now
    next_measure = after(now, config.MEASURE_INTERVAL_MS)
    worst_gap = worst_expiry = 0
    last_alert = None
    gc.collect()
    print("USB dashboard portrait", display.width, display.height, "free bytes", gc.mem_free())
    while True:
        now = supervisor.ticks_ms()
        switches.poll(controls, now)
        controls.expire(now)
        alert = timers.alerts[0] if timers.alerts else None
        chime.update(alert, now)
        if config.MEASURE_RUNTIME:
            worst_gap = max(worst_gap, diff(now, last_loop))
            last_loop = now
            if alert is not None and last_alert is None:
                worst_expiry = max(worst_expiry, diff(supervisor.ticks_ms(), timers.slots[alert].deadline))
            last_alert = alert
            if diff(now, next_measure) >= 0:
                next_measure = after(now, config.MEASURE_INTERVAL_MS)
                gc.collect()
                print("free bytes", gc.mem_free(), "worst loop gap ms", worst_gap,
                      "worst expiry to DAC dispatch ms", worst_expiry)
                worst_gap = worst_expiry = 0
        if diff(now, next_touch) >= 0:
            next_touch = after(now, config.TOUCH_MS)
            point = touch.touch_point
            if point and not touched:
                screen.tap(point, controls, now)
            touched = point is not None
        receiver.poll(now)
        utc = feed.utc
        if utc is not None:
            controls.update_today((utc + feed.clock["offset"]) // 86400)
            receiver.browse(controls, now)
        if diff(now, next_dim) >= 0:
            next_dim = after(now, config.DIM_MS)
            brightness.update()
        if diff(now, next_render) >= 0:
            next_render = after(now, config.RENDER_MS)
            timer_tick = tuple((slot.state, (slot.remaining(now) + 999) // 1000) for slot in timers.slots) \
                if controls.view in (TIMERS, ACTIONS) else ()
            snapshot = (controls.revision, controls.focus, controls.action, controls.minutes, controls.clear,
                        timers.selected, alert, timer_tick, feed.revision, feed.offline, calendar.response,
                        utc // 60 if utc is not None else None)
            if snapshot != last_render:
                screen.render(controls, feed, calendar, now)
                last_render = snapshot


main()
