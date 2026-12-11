"""Titano-specific keypad, touch, audio and dimming adapters."""
import array
import math

import board
import digitalio
import keypad

from . import config
from .timers import after, diff

# Use one small DAC sample per pitch in the timer chime.
NOTES = ((554, 190), (0, 40), (466, 170), (0, 40), (415, 150),
         (0, 40), (349, 190), (0, 40), (311, 300), (0, 470))


class Switches:
    def __init__(self):
        self.pins = tuple(getattr(board, pin) for pin in config.KEY_PINS)
        self.event = keypad.Event(0, False)
        self.probes = None
        self.released_at = None
        self.scan = self.scanner()

    def scanner(self):
        return keypad.Keys(self.pins, value_when_pressed=config.KEY_PRESSED, pull=True,
                           interval=config.KEY_INTERVAL, debounce_threshold=config.KEY_DEBOUNCE,
                           max_events=16)

    def poll(self, controls, now, on_edge=None):
        if self.probes is not None:
            if any(pin.value == config.KEY_PRESSED for pin in self.probes):
                self.released_at = None
            elif self.released_at is None:
                self.released_at = now
            elif diff(now, self.released_at) >= int(1000 * config.KEY_INTERVAL * config.KEY_DEBOUNCE):
                for pin in self.probes:
                    pin.deinit()
                self.probes = None
                self.scan = self.scanner()
                controls.resync(0)
            return
        for _ in range(16):
            if self.scan.events.overflowed:
                self.scan.deinit()
                pull = digitalio.Pull.DOWN if config.KEY_PRESSED else digitalio.Pull.UP
                self.probes = [digitalio.DigitalInOut(pin) for pin in self.pins]
                for pin in self.probes:
                    pin.switch_to_input(pull=pull)
                self.released_at = None
                controls.resync(3)
                return
            if not self.scan.events.get_into(self.event):
                return
            controls.edge(self.event.key_number, self.event.pressed, self.event.timestamp)
            if on_edge:
                on_edge(self.event)


def touchscreen(display):
    from adafruit_touchscreen import Touchscreen
    if config.ROTATION == 270:
        pins = board.TOUCH_YD, board.TOUCH_YU, board.TOUCH_XR, board.TOUCH_XL
    else:
        pins = board.TOUCH_YU, board.TOUCH_YD, board.TOUCH_XL, board.TOUCH_XR
    return Touchscreen(*pins, calibration=config.TOUCH_CALIBRATION, size=(display.width, display.height))


class Chime:
    def __init__(self):
        self.output = None
        self.enable = None
        self.samples = {}
        self.slot = None
        self.step = 0
        self.when = 0
        try:
            import audiocore
            import audioio
            self.enable = digitalio.DigitalInOut(board.SPEAKER_ENABLE)
            self.enable.switch_to_output(value=True)
            self.output = audioio.AudioOut(board.AUDIO_OUT)
            for pitch, _ in NOTES:
                if pitch and pitch not in self.samples:
                    count = round(8000 / pitch)
                    waveform = array.array("H")
                    for point in range(count):
                        waveform.append(int(32768 + 16000 * math.sin(2 * math.pi * point / count)))
                    self.samples[pitch] = audiocore.RawSample(waveform, sample_rate=count * pitch)
        except (AttributeError, ImportError, RuntimeError, ValueError) as exc:
            print("DAC audio unavailable:", exc)
            if self.output:
                self.output.deinit()
            if self.enable:
                self.enable.deinit()
            self.output = None

    def update(self, slot, now):
        if not self.output:
            return
        if slot != self.slot:
            self.output.stop()
            self.slot = slot
            self.step = 0
            self.when = now
        if slot is not None and diff(now, self.when) >= 0:
            pitch, duration = NOTES[self.step]
            self.step = (self.step + 1) % len(NOTES)
            self.when = after(now, duration)
            if pitch:
                self.output.play(self.samples[pitch], loop=True)
            else:
                self.output.stop()


class Brightness:
    def __init__(self, display):
        self.display = display
        self.sensor = None
        if config.AUTO_DIM:
            try:
                from analogio import AnalogIn
                self.sensor = AnalogIn(board.LIGHT)
            except (AttributeError, ImportError, RuntimeError, ValueError) as exc:
                print("Light sensor unavailable:", exc)
        self.display.brightness = config.FIXED_BRIGHT

    def update(self):
        if self.sensor:
            level = (self.sensor.value / 65535) ** 0.6
            self.display.brightness = config.MIN_BRIGHT + level * (config.MAX_BRIGHT - config.MIN_BRIGHT)
