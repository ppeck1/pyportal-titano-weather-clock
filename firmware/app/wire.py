"""USB framing and schema shared by the board and companion."""
import json

from . import config

MAX_EPOCH = 4102444800  # 2100-01-01 UTC
ROWS_PER_PAGE = 5
MAX_PAGES = 200


class Lines:
    def __init__(self):
        self.buffer = bytearray(config.FRAME_BYTES - 1)
        self.used = 0
        self.discard = False

    def feed(self, chunk):
        for byte in chunk:
            if byte == 10:
                if not self.discard and self.used:
                    line = bytes(memoryview(self.buffer)[:self.used])
                    self.used = 0
                    yield line
                self.discard = False
            elif not self.discard:
                if self.used == len(self.buffer):
                    self.used = 0
                    self.discard = True
                else:
                    self.buffer[self.used] = byte
                    self.used += 1


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def epoch(value):
    return integer(value, 946684800, MAX_EPOCH)


def label(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and all(ord(c) >= 32 and ord(c) != 127 for c in value)


def event_ok(event):
    return (
        isinstance(event, dict) and epoch(event.get("start")) and epoch(event.get("end"))
        and event["start"] < event["end"] and label(event.get("title"), 72)
        and all(label(event.get(key), 12) for key in ("day", "end_day", "start_label", "end_label"))
    )


def calendar_range(frame):
    start, day, days = frame.get("start"), frame.get("day"), frame.get("days")
    return (integer(frame.get("id"), 1, 65535) and integer(start, 10950, 47481)
            and integer(day, 10957, 47481) and type(days) is int and days in (1, 7, 42)
            and start <= day < start + days and integer(frame.get("page"), 0, MAX_PAGES - 1)
            and (days == 1 or frame["page"] == 0))


def decode(line):
    try:
        frame = json.loads(line.decode("utf-8"))
    except (ValueError, UnicodeError, RuntimeError):
        return None
    if not isinstance(frame, dict) or not integer(frame.get("v"), config.PROTOCOL, config.PROTOCOL):
        return None
    kind = frame.get("type")
    if kind == "hello":
        valid = label(frame.get("product"), 40) and label(frame.get("device"), 40)
        valid = valid and type(frame.get("diagnostic", False)) is bool
        valid = valid and ("boot" not in frame or integer(frame["boot"], 0, (1 << 29) - 1))
    elif kind == "clock":
        valid = (
            epoch(frame.get("utc")) and integer(frame.get("offset"), -50400, 50400)
            and label(frame.get("date"), 24) and label(frame.get("time"), 16)
        )
    elif kind == "calendar_request":
        valid = calendar_range(frame)
    elif kind == "calendar_view":
        status = frame.get("status")
        valid = calendar_range(frame) and status in ("ok", "stale", "auth", "error")
        if "counts" in frame or status in ("ok", "stale"):
            counts, rows, pages = frame.get("counts"), frame.get("rows"), frame.get("pages")
            valid = (valid and isinstance(counts, list) and len(counts) == frame["days"]
                     and all(integer(n, 0, 999) for n in counts)
                     and integer(pages, 0, MAX_PAGES)
                     and isinstance(rows, list) and len(rows) <= ROWS_PER_PAGE
                     and all(isinstance(row, list) and len(row) == 2 and label(row[0], 16)
                             and label(row[1], 56) for row in rows))
    elif kind in ("agenda", "weather"):
        status = frame.get("status")
        fetched = frame.get("fetched")
        valid = status in ("ok", "error", "auth") and (fetched is None or epoch(fetched))
        if status == "ok":
            valid = valid and epoch(fetched)
            if kind == "agenda":
                events = frame.get("events")
                summary = frame.get("all_day")
                through = frame.get("through")
                valid = (
                    valid and epoch(through) and through > fetched
                    and isinstance(events, list) and len(events) <= 3 and all(event_ok(e) for e in events)
                    and (summary is None or isinstance(summary, dict) and label(summary.get("text"), 72)
                         and epoch(summary.get("until")))
                )
            else:
                temp = frame.get("temperature")
                valid = (
                    valid and type(temp) in (int, float) and -150 <= temp <= 160
                    and integer(frame.get("condition"), 0, 99) and label(frame.get("location"), 24)
                )
    else:
        return None
    return frame if valid else None


def encode(frame):
    # CircuitPython's JSON encoder may escape non-ASCII. The byte limit applies after encoding.
    result = (json.dumps(frame) + "\n").encode("utf-8")
    if len(result) > config.FRAME_BYTES:
        raise ValueError("USB frame exceeds the byte limit")
    return result
