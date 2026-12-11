"""Two-button navigation, independent of display and serial APIs."""
from . import config
from .feed import civil
from .timers import EMPTY, READY, RUNNING, PAUSED, MINUTE, diff

HOME, WEEK, MONTH, DAY, TIMERS, ACTIONS, EDIT = range(7)
HOLD_MS = 600
MIN_DAY, MAX_DAY = 10957, 47481


def month_start(day):
    return day - civil(day * 86400, 0)[2] + 1


def weekday(day):
    return (day + 3) % 7  # 1970-01-01 was Thursday; Monday is column zero.


def grid_start(day, view):
    if view == DAY:
        return day
    first = month_start(day) if view == MONTH else day
    return first - weekday(first)


class Navigation:
    def __init__(self, timers, today):
        self.timers = timers
        self.today = self.date = today
        self.view = HOME
        self.focus = 1
        self.return_view = WEEK
        self.page = self.pages = 0
        self.action = 0
        self.minutes = 0
        self.clear = False
        self.held = 0
        self.press = None
        self.chord = False
        self.blocked = False
        self.pending = None
        self.revision = 0

    def resync(self, held):
        self.held = held
        self.blocked = bool(held)
        self.press = self.pending = None
        self.chord = False

    def change(self, view):
        self.view = view
        self.clear = False
        self.revision += 1

    def date_to(self, day):
        new = min(MAX_DAY, max(MIN_DAY, day))
        if self.date != new:
            self.date = new
            self.page = self.pages = 0
            self.revision += 1

    def update_today(self, today):
        if today != self.today:
            self.today = today
            if self.view == HOME:
                self.date_to(today)
            self.revision += 1

    def calendar_view(self, view):
        if view == DAY:
            self.return_view = self.view
        self.page = self.pages = 0
        self.change(view)

    def selection(self):
        if self.view not in (WEEK, MONTH, DAY):
            return None
        return self.view, self.date, self.page

    def actions(self):
        slot = self.timers.slots[self.timers.selected]
        if slot.state == RUNNING:
            return ("Pause",)
        if slot.state == PAUSED:
            return ("Resume", "Set duration", "Clear")
        if slot.state == READY:
            return ("Start", "Set duration", "Clear")
        return ("Set duration",)

    def timer_action(self, now):
        name = self.actions()[self.action]
        slot = self.timers.slots[self.timers.selected]
        if name == "Pause":
            self.timers.pause(now)
            self.action = 0
        elif name in ("Start", "Resume"):
            self.start_timer(now)
        elif name == "Clear":
            if self.clear:
                slot.stopped, slot.state = 0, EMPTY
                self.action = 0
                self.change(TIMERS)
            else:
                self.clear = True
        else:
            self.minutes = (slot.stopped + MINUTE - 1) // MINUTE
            self.change(EDIT)

    def start_timer(self, now):
        selected = self.timers.selected
        self.timers.start(selected, now)
        self.timers.select(selected)
        self.change(TIMERS)

    def accept(self, now):
        if self.view == HOME:
            if self.focus:
                self.date_to(self.today)
                self.calendar_view(WEEK)
            else:
                self.change(TIMERS)
        elif self.view in (WEEK, MONTH):
            self.calendar_view(DAY)
        elif self.view == DAY:
            self.calendar_view(self.return_view)
        elif self.view == TIMERS:
            self.action = 0
            self.change(ACTIONS)
        elif self.view == ACTIONS:
            self.timer_action(now)
        elif self.minutes:
            slot = self.timers.slots[self.timers.selected]
            slot.stopped = self.minutes * MINUTE
            slot.state = READY
            self.start_timer(now)

    def back(self):
        if self.view == DAY:
            self.calendar_view(self.return_view)
        elif self.view == EDIT or self.clear:
            self.change(ACTIONS)
        elif self.view == ACTIONS:
            self.change(TIMERS)
        else:
            self.change(HOME)

    def move(self, side, amount=1):
        direction = -1 if side == 0 else 1
        if self.view == HOME:
            self.focus = side
        elif self.view in (WEEK, MONTH):
            self.date_to(self.date + direction * amount)
        elif self.view == DAY:
            index = min(max(0, self.pages - 1), max(0, self.page + direction))
            if index != self.page:
                self.page = index
                self.revision += 1
        elif self.view == TIMERS:
            self.timers.select((self.timers.selected + direction) % len(self.timers.slots))
        elif self.view == ACTIONS:
            self.clear = False
            self.action = (self.action + direction) % len(self.actions())
        else:
            self.minutes = max(0, min(config.MAX_MINUTES, self.minutes + direction * amount))

    def hold(self, side):
        if self.view in (WEEK, MONTH, DAY):
            if side == 0:
                self.date_to(self.today)
            else:
                base = self.return_view if self.view == DAY else self.view
                self.calendar_view(MONTH if base == WEEK else WEEK)

    def touch(self, action, now, value=None):
        if self.held:
            return
        self.pending = None
        if self.timers.alerts:
            if action == "dismiss":
                self.timers.dismiss()
            return
        if action == "home":
            self.focus = value
            self.accept(now)
        elif action == "date":
            self.date_to(value)
            self.accept(now)
        elif action == "mode":
            self.calendar_view(value)
        elif action == "today":
            self.date_to(self.today)
        elif action == "timer":
            self.timers.select(value)
            self.accept(now)
        elif action == "action":
            if self.action != value:
                self.clear = False
            self.action = value
            self.accept(now)
        elif action == "move":
            self.move(value)
        elif action == "back":
            self.back()
        elif action == "accept":
            self.accept(now)

    def settle(self, now):
        if self.pending and diff(now, self.pending[1]) > config.DOUBLE_MS and not self.held:
            key, _ = self.pending
            self.pending = None
            self.single(key, now)

    def expire(self, now):
        if self.timers.expire(now):
            self.resync(self.held)
        self.settle(now)

    def single(self, key, now):
        if key == 2:
            self.accept(now)
        else:
            self.move(key)

    def release(self, key, elapsed, now):
        if elapsed >= HOLD_MS:
            self.pending = None
            if key != 2:
                self.hold(key)
            return
        if self.pending:
            prior, released = self.pending
            self.pending = None
            if key == prior and diff(now - elapsed, released) <= config.DOUBLE_MS:
                if key == 2:
                    self.back()
                else:
                    self.move(key, 5)
                return
            self.single(prior, now)
        if key == 2 or self.view == EDIT:
            self.pending = key, now
        else:
            self.single(key, now)

    def edge(self, side, down, tick):
        self.expire(tick)
        mask = 1 << side
        before = self.held
        if bool(before & mask) == down:
            return
        if down:
            self.held |= mask
        else:
            self.held &= ~mask
        if self.blocked:
            if not self.held:
                self.blocked = False
            return
        if self.timers.alerts:
            if down:
                self.timers.dismiss()
                self.resync(self.held)
            return
        if down:
            if not before:
                self.press = side, tick
            elif self.press and diff(tick, self.press[1]) <= config.CHORD_MS:
                self.chord = True
            else:
                self.resync(self.held)
        elif not self.held and self.press:
            first, began = self.press
            self.press = None
            key = 2 if self.chord else first
            self.chord = False
            self.release(key, diff(tick, began), tick)
