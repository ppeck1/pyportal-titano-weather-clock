import unittest
from datetime import date
from zoneinfo import ZoneInfo

from bridge.calendar_browser import EPOCH, frame_for, group_events
from bridge.companion import encoded
from firmware.app.wire import decode


class CalendarRangeTests(unittest.TestCase):
    def test_midnight_and_exclusive_all_day_bounds(self):
        first = date(2026, 11, 1)
        fixtures = [
            {"id":"timed", "summary":"Late event", "start":{"dateTime":"2026-10-31T23:30:00-04:00"},
             "end":{"dateTime":"2026-11-01T01:30:00-05:00"}},
            {"id":"all", "summary":"All day", "start":{"date":"2026-11-01"}, "end":{"date":"2026-11-02"}},
            {"id":"midnight", "summary":"Ends at midnight", "start":{"dateTime":"2026-11-01T22:00:00-05:00"},
             "end":{"dateTime":"2026-11-02T00:00:00-05:00"}},
        ]
        grouped = group_events([("primary", e) for e in fixtures], first, 7,
                               ZoneInfo("America/New_York"), False)
        self.assertEqual(["All day", "Continues", "22:00"], [event[1] for event in grouped[0]])
        self.assertEqual([], grouped[1])

    def test_month_contains_counts_without_titles_and_day_paginates(self):
        first = (date(2026, 11, 1) - EPOCH).days
        request = {"v":1, "type":"calendar_request", "start":first, "day":first, "days":42, "id":1, "page":0}
        calendar = [[(i, "12:00", "Meeting {}".format(i)) for i in range(8)]] + [[] for _ in range(41)]
        month = decode(encoded(frame_for(request, calendar, "ok")))
        self.assertEqual(8, month["counts"][0])
        self.assertEqual([], month["rows"])
        page = decode(encoded(frame_for(dict(request, days=1, page=1), calendar[:1], "ok")))
        self.assertEqual(2, page["pages"])
        self.assertEqual(["Meeting 5", "Meeting 6", "Meeting 7"], [row[1] for row in page["rows"]])
