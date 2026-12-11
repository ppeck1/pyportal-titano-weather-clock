import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from bridge import companion, providers
from firmware.app import config, wire
from firmware.app.feed import Feed, Receiver
from firmware.app.timers import MINUTE, Controls, Timers

NOW = datetime.fromisoformat("2026-11-01T06:00:00+00:00")
ZONE = ZoneInfo("America/New_York")
CLOCK, AGENDA, WEATHER = providers.demo_frames(NOW, ZONE)


class Port:
    def __init__(self):
        self.buffer = bytearray()
        self.outgoing = bytearray()
        self.connected = True

    @property
    def in_waiting(self):
        return len(self.buffer)

    def read(self, length):
        data = bytes(self.buffer[:length])
        del self.buffer[:length]
        return data

    def write(self, data):
        # Simulate a partial nonblocking CDC write.
        size = min(12, len(data))
        self.outgoing.extend(data[:size])
        return size


class ProtocolTests(unittest.TestCase):
    def test_fragment_combined_overflow_and_exact_limit(self):
        lines = wire.Lines()
        self.assertEqual([], list(lines.feed(b'a')))
        self.assertEqual([b'ab', b'c'], list(lines.feed(b'b\nc\n\n')))
        self.assertEqual([], list(lines.feed(b'x' * 2048)))
        self.assertEqual([b'new'], list(lines.feed(b'discard\nnew\n')))
        self.assertEqual([b'y' * 2047], list(lines.feed(b'y' * 2047 + b'\n')))

    def test_schema_rejects_malformed_unsupported_and_timer_commands(self):
        for invalid in (b'\xff', b'[]', b'null', b'{bad}', b'{"v":1,"type":"start"}',
                        b'{"v":true,"type":"hello"}',
                        wire.encode(dict(CLOCK, v=2)), wire.encode(dict(CLOCK, utc=True)),
                        wire.encode(dict(WEATHER, temperature="hot")),
                        wire.encode(dict(AGENDA, events=[None]))):
            self.assertIsNone(wire.decode(invalid))

    def test_offline_clock_jump_bad_frames_and_reconnect_preserve_deadlines(self):
        port = Port()
        feed = Feed(0)
        receiver = Receiver(port, feed)
        timers = Timers()
        controls = Controls(timers)
        timers.adjust(0, 5 * MINUTE)
        timers.start(0, 0)
        deadline = timers.slots[0].deadline

        port.buffer.extend(companion.encoded(CLOCK) + companion.encoded(AGENDA))
        for tick in range(0, 50, 5):
            receiver.poll(tick)
        self.assertEqual(AGENDA, feed.agenda)
        self.assertEqual(CLOCK["utc"], feed.utc)
        self.assertFalse(feed.offline)
        port.buffer.extend(b"x" * 2050 + b"\n" + b'{"v":1,"type":"clock","utc":0}\n')
        for tick in range(60, 200, 5):
            receiver.poll(tick)
        self.assertEqual(AGENDA, feed.agenda)
        port.buffer.extend(b'{"v":1,')
        receiver.poll(300)
        port.connected = False
        receiver.poll(config.OFFLINE_MS + 1)
        self.assertTrue(feed.offline)
        self.assertTrue(feed.stale(feed.agenda, feed.agenda_status, 150))
        port.connected = True
        port.buffer.extend(companion.encoded(dict(CLOCK, utc=CLOCK["utc"] + 3600)))
        receiver.poll(91000)
        self.assertFalse(feed.offline)
        self.assertEqual(CLOCK["utc"] + 3600, feed.utc)
        self.assertEqual(deadline, timers.slots[0].deadline)
        controls.expire(deadline)
        self.assertEqual([0], timers.alerts)

    def test_partial_board_hello_and_exact_host_identity(self):
        feed = Feed(700)
        port = Port()
        receiver = Receiver(port, feed)
        for now in range(40):
            receiver.poll(now)
        hello, = list(wire.Lines().feed(port.outgoing))
        self.assertEqual(700, wire.decode(hello)["boot"])
        self.assertTrue(companion.hello_matches(wire.decode(hello), companion.DEFAULTS, False))
        self.assertFalse(companion.hello_matches(wire.decode(hello), companion.DEFAULTS, True))
        self.assertFalse(companion.hello_matches(wire.decode(hello),
                                                 dict(companion.DEFAULTS, device_id="wrong"), False))

    def test_weather_clock_and_agenda_resend_after_firmware_reloads_on_same_port(self):
        stop = Event()
        port = Port()
        sent = []
        heartbeats = iter((100, 200, None))

        def heartbeat(boot):
            return wire.encode({"v": config.PROTOCOL, "type": "hello", "product": config.PRODUCT,
                                "device": config.DEVICE_ID, "boot": boot})

        def write(data):
            sent.append(wire.decode(data))
            return len(data)

        def wait(_):
            boot = next(heartbeats, ...)
            if boot is ...:
                stop.set()
            elif boot is not None:
                port.buffer.extend(heartbeat(boot))

        port.write = write
        stop.wait = wait
        workers = [
            SimpleNamespace(kind=frame["type"], refresh=Event(),
                            frames=lambda now, zone, revision, frame=frame: (1, (frame,) if revision is None else ()))
            for frame in (AGENDA, WEATHER)
        ]
        companion.connected(port, companion.DEFAULTS, ZONE, workers, False, stop, boot=100)
        self.assertEqual(["clock", "agenda", "weather"] * 2, [frame["type"] for frame in sent])

    def test_port_discovery_requires_adafruit_and_configured_serial(self):
        ports = SimpleNamespace(comports=lambda: [SimpleNamespace(device="COM5", vid=0x239A, serial_number="A"),
                                                   SimpleNamespace(device="COM6", vid=0x239A, serial_number="B"),
                                                   SimpleNamespace(device="COM7", vid=0x1234, serial_number="A")])
        settings = dict(companion.DEFAULTS, usb_serial_number="A")
        self.assertEqual(["COM5"], companion.candidates(settings, ports))
        self.assertEqual([], companion.candidates(dict(settings, port="COM7"), ports))
        self.assertEqual(["COM8"], companion.candidates(dict(companion.DEFAULTS, port="COM8"), ports))

    def test_cached_failure_and_successful_empty_are_different(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "agenda-cache.json"
            cached = providers.normalize_events([], NOW, ZONE, False)
            cache.write_text(json.dumps(cached), encoding="utf-8")
            worker = companion.Provider("agenda", None, 60, cache, Event())
            worker.status = "auth"
            rev, messages = worker.frames(NOW, ZONE, None)
            self.assertEqual(["ok", "auth"], [frame["status"] for frame in messages])
            self.assertEqual((), worker.frames(NOW, ZONE, rev)[1])
            board = Feed(0)
            board.receive(AGENDA, 0)
            board.receive(messages[1], 0)
            self.assertEqual(AGENDA, board.agenda)
            self.assertEqual("auth", board.agenda_status)
            board.receive(messages[0], 0)
            self.assertEqual([], board.agenda["events"])
            self.assertEqual("ok", board.agenda_status)

    def test_non_ascii_titles_fit_wire_budget(self):
        frame = dict(AGENDA, events=[dict(event, title="😀" * 72) for event in AGENDA["events"]])
        self.assertLessEqual(len(companion.encoded(frame)), 2048)
        self.assertEqual(frame, wire.decode(companion.encoded(frame)))


class AgendaTests(unittest.TestCase):
    def test_recurrence_cancellation_all_day_overlap_tomorrow_and_dst(self):
        def timed(identifier, title, start, end, **extra):
            return {"id": identifier, "summary": title, "start": {"dateTime": start},
                    "end": {"dateTime": end}, **extra}

        first = timed("series-exception", "Earlier local 1:30", "2026-11-01T01:30:00-04:00",
                      "2026-11-01T01:45:00-05:00", recurringEventId="series")
        second = timed("second", "Later local 1:15", "2026-11-01T01:15:00-05:00",
                       "2026-11-01T01:45:00-05:00")
        tomorrow = timed("tomorrow", "Tomorrow", "2026-11-02T09:00:00-05:00", "2026-11-02T10:00:00-05:00")
        all_day = {"id": "day", "summary": "Conference", "start": {"date": "2026-10-31"}, "end": {"date": "2026-11-02"}}
        ended = {"id": "ended", "summary": "Expired", "start": {"date": "2026-10-31"}, "end": {"date": "2026-11-01"}}
        items = [("primary", event) for event in (tomorrow, first, first, second, all_day, ended,
                                                   {"id": "cancelled", "status": "cancelled"})]
        result = providers.normalize_events(items, NOW, ZONE, False)
        visible = providers.agenda_frame(result, NOW, ZONE)
        self.assertEqual(["Earlier local 1:30", "Later local 1:15", "Tomorrow"],
                         [event["title"] for event in visible["events"]])
        self.assertLess(visible["events"][0]["start"], int(NOW.timestamp()))
        self.assertEqual("01:30", visible["events"][0]["start_label"])
        self.assertEqual("01:15", visible["events"][1]["start_label"])
        self.assertEqual("Mon 11/2", visible["events"][2]["day"])
        self.assertEqual("All day / Conference", visible["all_day"]["text"])
        busy = providers.normalize_events(items + [("other", first)], NOW, ZONE, True)
        self.assertEqual(4, len(busy["events"]))
        self.assertTrue(all(event["title"] == "Busy" for event in busy["events"]))

    def test_host_sends_effective_dst_offset(self):
        before = datetime.fromisoformat("2026-11-01T05:59:59+00:00")
        self.assertEqual(-4 * 3600, providers.clock_frame(before, ZONE)["offset"])
        self.assertEqual(-5 * 3600, CLOCK["offset"])
        self.assertEqual("01:00", CLOCK["time"])
