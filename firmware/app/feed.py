"""Apply validated host updates while retaining last successful sections."""
import time

from . import config, wire
from .timers import diff

UNIX_2000 = 946684800
CYCLE_SECONDS = 28 * 365 * 86400 + 7 * 86400
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def civil(utc, offset):
    # CircuitPython's time.localtime has a signed 32-bit limit. Within the
    # supported centuries a 28-year shift preserves the Gregorian calendar.
    local = utc + offset
    years = 0
    if local < UNIX_2000:
        local += CYCLE_SECONDS
        years = -28
    elif local > 2147483647:
        local -= CYCLE_SECONDS
        years = 28
        if local > 2147483647:
            local -= CYCLE_SECONDS
            years = 56
        if local > 2147483647:
            local -= CYCLE_SECONDS
            years = 84
    value = getattr(time, "gmtime", time.localtime)(local)
    return value.tm_year + years, value.tm_mon, value.tm_mday, value.tm_wday, value.tm_hour, value.tm_min


def time_label(hour, minute):
    return "{:02d}:{:02d}".format(hour, minute)


class Feed:
    def __init__(self, now):
        self.last_tick = now
        self.clock = None
        self.clock_age = 0
        self.agenda = self.weather = None
        self.agenda_status = self.weather_status = "error"
        self.revision = 0

    def advance(self, now):
        self.clock_age += max(0, diff(now, self.last_tick))
        self.last_tick = now

    def receive(self, frame, now):
        kind = frame["type"]
        if kind in ("clock", "agenda", "weather"):
            self.revision += 1
        if kind == "clock":
            self.last_tick = now
            self.clock_age = 0
            self.clock = frame
        elif kind == "agenda":
            self.agenda_status = frame["status"]
            if self.agenda_status == "ok":
                self.agenda = frame
        elif kind == "weather":
            self.weather_status = frame["status"]
            if self.weather_status == "ok":
                self.weather = frame

    @property
    def utc(self):
        if self.clock:
            return self.clock["utc"] + self.clock_age // 1000
        return None

    @property
    def offline(self):
        return self.clock is None or self.clock_age >= config.OFFLINE_MS

    def local(self, utc):
        return civil(utc, self.clock["offset"])

    def stale(self, section, status, max_age):
        return self.offline or status != "ok" or self.utc - section["fetched"] >= max_age


class Receiver:
    def __init__(self, port, feed, diagnostic=False, calendar=None):
        self.port = port
        self.feed = feed
        self.calendar = calendar
        self.connected = False
        self.lines = wire.Lines()
        self.last_hello = None
        self.hello_pending = b""
        self.request_pending = b""
        self.hello = wire.encode({"v": config.PROTOCOL, "type": "hello",
                                  "product": config.PRODUCT, "device": config.DEVICE_ID,
                                  "diagnostic": diagnostic, "boot": feed.last_tick})
        if port is not None:
            port.timeout = 0
            port.write_timeout = 0

    def poll(self, now):
        self.feed.advance(now)
        if self.port is None or not self.port.connected:
            if self.connected:
                self.lines = wire.Lines()
                self.last_hello = None
                self.hello_pending = b""
                self.request_pending = b""
                self.connected = False
            return
        self.connected = True
        # Keep sending hello even after clock sync so a restarted companion can identify us.
        try:
            waiting = min(config.USB_CHUNK, self.port.in_waiting)
            if waiting:
                chunk = self.port.read(waiting)
                if chunk:
                    for line in self.lines.feed(chunk):
                        frame = wire.decode(line)
                        if frame:
                            if self.calendar and frame["type"] == "calendar_view":
                                self.calendar.accept(frame)
                            else:
                                self.feed.receive(frame, now)
            if self.request_pending:
                written = self.port.write(self.request_pending)
                if written:
                    self.request_pending = self.request_pending[written:]
                return
            if self.last_hello is None or diff(now, self.last_hello) >= config.HELLO_MS:
                if not self.hello_pending:
                    self.last_hello = now
                    self.hello_pending = self.hello
            if self.hello_pending:
                written = self.port.write(self.hello_pending)
                if written:
                    self.hello_pending = self.hello_pending[written:]
        except OSError:
            # USB can disappear between checking the connection and accessing the stream.
            return

    def browse(self, nav, now):
        if self.connected and not (self.request_pending or self.hello_pending):
            self.request_pending = self.calendar.request(nav, now) or b""
