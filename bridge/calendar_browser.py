"""Fetch only calendar ranges requested on the Titano and return compact pages."""
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from threading import Event, Lock, Thread
from time import monotonic

from firmware.app import wire
from . import providers

EPOCH = date(1970, 1, 1)
CACHE_SECONDS = 55
CACHE_LIMIT = 8


def group_events(events, first, span, zone, hide_titles):
    by_day = [[] for _ in range(span)]
    end = first + timedelta(days=span)
    seen = set()
    for calendar, event in events:
        if event.get("status") == "cancelled":
            continue
        start, stop = event["start"], event["end"]
        identity = calendar, event["id"], start.get("date", start.get("dateTime"))
        if identity in seen:
            continue
        seen.add(identity)
        title = providers.short_text("Busy" if hide_titles else event.get("summary") or "Untitled", 56)
        if "date" in start:
            begins = date.fromisoformat(start["date"])
            finishes = date.fromisoformat(stop["date"])
            day = max(first, begins)
            while day < min(end, finishes):
                by_day[(day - first).days].append((-1, "All day", title))
                day += timedelta(days=1)
            continue
        begins = providers.parse_timed(start, zone)
        finishes = providers.parse_timed(stop, zone)
        begin_ts, end_ts = begins.timestamp(), finishes.timestamp()
        day = max(first, begins.date())
        while day < end and day <= finishes.date() and begin_ts < end_ts:
            start_of_day = datetime.combine(day, time.min, zone).timestamp()
            if end_ts > start_of_day:
                by_day[(day - first).days].append((max(begin_ts, start_of_day),
                                                  f"{begins:%H:%M}" if begins.date() == day else "Continues", title))
            day += timedelta(days=1)
    for items in by_day:
        items.sort()
    return by_day


def frame_for(request, data, status):
    result = dict(request, type="calendar_view", status=status)
    if data is not None:
        span = request["days"]
        selected = data[request["day"] - request["start"]]
        size = wire.ROWS_PER_PAGE
        pages = min(wire.MAX_PAGES, (len(selected) + size - 1) // size)
        offset = request["page"] * size
        rows = () if span == 42 else selected[offset:offset + size]
        result.update(counts=[min(999, len(items)) for items in data],
                      rows=[[label, title] for _, label, title in rows], pages=pages)
    return result


class CalendarBrowser:
    def __init__(self, calendar, access, stop):
        self.calendar, self.access, self.stop = calendar, access, stop
        self.wake, self.lock = Event(), Lock()
        self.pending = self.outbound = None
        self.in_flight = None
        self.cache = OrderedDict()
        Thread(target=self.run, daemon=True).start()

    def request(self, value):
        with self.lock:
            if value != self.in_flight:
                self.pending = value
                self.wake.set()

    def drain(self):
        with self.lock:
            frame = self.outbound
            self.outbound = None
        return frame

    def run(self):
        while not self.stop.is_set():
            self.wake.wait(0.5)
            self.wake.clear()
            with self.lock:
                self.in_flight, self.pending = self.pending, None
                request = self.in_flight
            if request:
                frame = self.load(request)
                with self.lock:
                    self.in_flight = None
                    if self.pending is None:
                        self.outbound = frame

    def load(self, request):
        start, span = request["start"], request["days"]
        now = monotonic()
        # A displayed week or single day can reuse a covering cached month.
        data, cached = None, None
        for (origin, size), (fetched, rows) in reversed(self.cache.items()):
            if origin <= start and start + span <= origin + size:
                data = rows[start - origin:start - origin + span]
                if now - fetched < CACHE_SECONDS:
                    return frame_for(request, data, "ok")
                cached = data
                break
        zone = self.calendar.zone
        first = EPOCH + timedelta(days=start)
        try:
            with self.access:
                events = self.calendar.events(datetime.combine(first, time.min, zone),
                                              datetime.combine(first + timedelta(days=span), time.min, zone))
            data = group_events(events, first, span, zone, self.calendar.hide_titles)
        except providers.AuthorizationRequired:
            return frame_for(request, cached, "auth")
        except Exception as exc:
            print(f"Calendar date range could not be loaded ({type(exc).__name__})")
            return frame_for(request, cached, "stale" if cached is not None else "error")
        self.cache[start, span] = monotonic(), data
        self.cache.move_to_end((start, span))
        while len(self.cache) > CACHE_LIMIT:
            self.cache.popitem(last=False)
        return frame_for(request, data, "ok")
