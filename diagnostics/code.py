"""Temporary diagnostic entry point. Install at the board root in place of dashboard code.py."""
import gc
import os

import board
import supervisor
import usb_cdc

from app import config
from app.feed import Feed, Receiver
from app.hardware import Brightness, Chime, Switches, touchscreen
from app.screen import Screen
from app.timers import Controls, Timers, after, diff

display = board.DISPLAY
display.rotation = config.ROTATION
brightness = Brightness(display)
touch = touchscreen(display)
chime = Chime()
switches = Switches()
timers = Timers()
controls = Controls(timers)
screen = Screen(display)
now = supervisor.ticks_ms()
feed = Feed(now)
receiver = Receiver(usb_cdc.data, feed, diagnostic=True)
screen.draw_timers(timers, now)
screen.set("primary", "Touch corners and timer tiles")
screen.set("focus", "HARDWARE CHECK")
gc.collect()
print("CircuitPython", os.uname(), "portrait", display.width, display.height)
print("Keys", config.KEY_PINS, "DAC", bool(chime.output), "CDC data", usb_cdc.data is not None,
      "free bytes", gc.mem_free())

def report_edge(event):
    print("Left" if event.key_number == 0 else "Right", "down" if event.pressed else "up", event.timestamp)


# A short startup chime and 5-second synthetic countdown exercise the DAC.
chime_until = after(now, 900)
timers.adjust(0, 5000)
timers.start(0, now)
last = now
worst = 0
next_probe = after(now, 2000)
touching = False
clock_seen = False
last_unix = None
alert = None
while True:
    now = supervisor.ticks_ms()
    worst = max(worst, diff(now, last))
    last = now
    switches.poll(controls, now, report_edge)
    controls.expire(now)
    ringing = timers.alerts[0] if timers.alerts else None
    chime.update(ringing if ringing is not None else (0 if diff(chime_until, now) >= 0 else None), now)
    if ringing is not None and alert is None:
        print("Expiry to DAC dispatch (ms):", diff(supervisor.ticks_ms(), timers.slots[ringing].deadline))
    alert = ringing
    value = touch.touch_point
    if value and not touching:
        print("Touch", value)
        screen.tap(value, controls, now)
    touching = value is not None
    receiver.poll(now)
    if feed.utc is not None and not clock_seen:
        print("Valid sample clock frame received")
        clock_seen = True
    if feed.utc != last_unix:
        last_unix = feed.utc
        screen.draw_clock(feed)
    screen.draw_timers(timers, now)
    if diff(now, next_probe) >= 0:
        next_probe = after(now, 10000)
        brightness.update()
        gc.collect()
        light = brightness.sensor.value if brightness.sensor else "unavailable"
        print("light", light, "free bytes", gc.mem_free(), "worst loop gap (ms)", worst)
