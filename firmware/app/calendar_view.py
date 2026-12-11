"""Bounded request state for the on-device calendar browser."""
from . import config, wire
from .navigation import WEEK, MONTH, DAY, grid_start
from .timers import diff

REQUEST_PAUSE = 140
RETRY_MS = 1500
REFRESH_MS = 60000


class CalendarView:
    def __init__(self):
        self.selection = None
        self.response = None
        self.counts = None
        self.count_start = None
        self.serial = 0
        self.changed = self.sent = None

    def accept(self, frame):
        if frame["id"] == self.serial and self.selection and frame["day"] == self.selection[1]:
            self.response = frame
            if "counts" in frame:
                self.counts = frame["counts"]
                self.count_start = frame["start"]

    def request(self, nav, now):
        selection = nav.selection()
        if selection != self.selection:
            self.selection = selection
            self.response = None
            self.changed, self.sent = now, None
            self.serial = self.serial % 65535 + 1
        if not selection or diff(now, self.changed) < REQUEST_PAUSE:
            return None
        if self.sent is not None:
            wait = REFRESH_MS if self.response else RETRY_MS
            if diff(now, self.sent) < wait:
                return None
        self.sent = now
        view, day, page = selection
        start = grid_start(day, view)
        span = 42 if view == MONTH else 7 if view == WEEK else 1
        return wire.encode({"v": config.PROTOCOL, "type": "calendar_request", "id": self.serial,
                            "day": day, "start": start, "days": span, "page": page})

    def count(self, day):
        if self.counts is None:
            return None
        index = day - self.count_start
        if 0 <= index < len(self.counts):
            return self.counts[index]
        return None
