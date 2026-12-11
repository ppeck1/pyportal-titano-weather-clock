"""Timer state and keypad gestures, independently of the board and wall clock."""
from . import config

TICK_PERIOD = 1 << 29
MINUTE = 60000
EMPTY, READY, RUNNING, PAUSED, RINGING = range(5)


def diff(a, b):
    """Compare CircuitPython ticks across rollover."""
    half = TICK_PERIOD // 2
    return ((a - b + half) % TICK_PERIOD) - half


def after(tick, milliseconds):
    return (tick + milliseconds) % TICK_PERIOD


class Slot:
    def __init__(self):
        self.state = EMPTY
        self.stopped = 0
        self.deadline = 0

    def remaining(self, now):
        if self.state == RUNNING:
            return max(0, diff(self.deadline, now))
        return self.stopped


class Timers:
    def __init__(self):
        self.slots = [Slot(), Slot(), Slot()]
        self.selected = 0
        self.alerts = []
        self.clear_until = None
        self.cue_until = None

    def select(self, slot):
        if self.selected != slot:
            self.selected = slot
            self.clear_until = self.cue_until = None

    def adjust(self, slot, amount, baseline=None):
        timer = self.slots[slot]
        if timer.state in (RUNNING, RINGING):
            return None
        self.clear_until = self.cue_until = None
        previous = timer.stopped
        if baseline is None:
            baseline = (previous, timer.state)
        timer.stopped = max(0, min(config.MAX_MINUTES * MINUTE, baseline[0] + amount))
        timer.state = (PAUSED if baseline[1] == PAUSED else READY) if timer.stopped else EMPTY
        return previous, baseline[1]

    def start(self, slot, now):
        timer = self.slots[slot]
        self.clear_until = None
        if timer.state == EMPTY:
            self.cue_until = after(now, 2000)
        if timer.state not in (READY, PAUSED):
            return
        timer.deadline = after(now, timer.stopped)
        timer.stopped = 0
        timer.state = RUNNING
        for step in (1, 2):
            next_slot = (slot + step) % len(self.slots)
            if self.slots[next_slot].state == EMPTY:
                self.select(next_slot)
                break

    def pause(self, now):
        timer = self.slots[self.selected]
        if timer.state == RUNNING:
            remaining = timer.remaining(now)
            if remaining:
                timer.stopped = remaining
                timer.state = PAUSED

    def clear(self, now):
        timer = self.slots[self.selected]
        if timer.state not in (READY, PAUSED):
            return
        if self.clear_until is not None and diff(self.clear_until, now) >= 0:
            timer.stopped = 0
            timer.state = EMPTY
            self.clear_until = None
        else:
            self.clear_until = after(now, config.CLEAR_MS)

    def expire(self, now):
        expired = []
        for index, timer in enumerate(self.slots):
            if timer.state == RUNNING and diff(now, timer.deadline) >= 0:
                expired.append((diff(timer.deadline, now), index))
                timer.state = RINGING
        for _, index in sorted(expired):
            self.alerts.append(index)
        return expired

    def dismiss(self):
        self.slots[self.alerts.pop(0)].state = EMPTY
        self.clear_until = self.cue_until = None


class Controls:
    def __init__(self, timers):
        self.timers = timers
        self.held = 0
        self.latched = False
        self.first = None
        self.pair = None

    def resync(self, held):
        self.held = held
        self.latched = bool(held)
        self.first = self.pair = None

    def expire(self, now):
        if self.timers.clear_until is not None and diff(now, self.timers.clear_until) > 0:
            self.timers.clear_until = None
        if self.timers.cue_until is not None and diff(now, self.timers.cue_until) > 0:
            self.timers.cue_until = None
        if self.pair and not self.held and diff(now, self.pair[2]) > config.DOUBLE_MS:
            self.pair = None
        if self.timers.expire(now):
            self.resync(self.held)

    def edge(self, side, down, tick):
        self.expire(tick)
        bit = 1 << side
        was_held = self.held
        if bool(was_held & bit) == down:
            return
        if down:
            self.held |= bit
        else:
            self.held &= ~bit
        if self.latched:
            if not self.held:
                self.latched = False
            return
        if self.timers.alerts:
            if down and not was_held:
                self.timers.dismiss()
                self.resync(self.held)
            return
        if down:
            if was_held:
                _, began, slot = self.first
                self.resync(self.held)
                if 0 <= diff(tick, began) <= config.CHORD_MS:
                    self.timers.start(slot, tick)
            else:
                slot = self.timers.selected
                self.first = side, tick, slot
                if self.pair:
                    prior_side, prior_slot, release, _ = self.pair
                    if (side, slot) != (prior_side, prior_slot) or not 0 <= diff(tick, release) <= config.DOUBLE_MS:
                        self.pair = None
        elif self.first:
            _, _, slot = self.first
            self.first = None
            direction = 1 if side == 0 else -1
            if self.pair:
                self.timers.adjust(slot, direction * 5 * MINUTE, self.pair[3])
                self.pair = None
            else:
                baseline = self.timers.adjust(slot, direction * MINUTE)
                if baseline:
                    self.pair = side, slot, tick, baseline

    def touch(self, action, now, slot=None):
        self.expire(now)
        if self.held:
            return
        if action == "select":
            if slot != self.timers.selected:
                self.pair = None
                self.timers.select(slot)
        elif self.timers.alerts:
            if action == "dismiss":
                self.timers.dismiss()
                self.pair = None
        elif action == "pause":
            self.timers.pause(now)
            self.pair = None
        elif action == "clear":
            self.timers.clear(now)
            self.pair = None
