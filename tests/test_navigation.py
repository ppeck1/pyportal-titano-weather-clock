import unittest

from firmware.app import config, wire
from firmware.app.calendar_view import CalendarView
from firmware.app.navigation import ACTIONS, DAY, EDIT, HOME, MONTH, TIMERS, WEEK, Navigation
from firmware.app.timers import EMPTY, PAUSED, RUNNING, Timers


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.timers = Timers()
        self.nav = Navigation(self.timers, 20800)
        self.now = 1000

    def gesture(self, keys, gap=20, duration=45):
        for i, key in enumerate(keys):
            self.nav.edge(key, True, self.now + i * gap)
        self.now += duration
        for i, key in enumerate(keys):
            self.nav.edge(key, False, self.now + i * gap)
        self.now += 90

    def flush(self):
        self.now += config.DOUBLE_MS + 1
        self.nav.expire(self.now)

    def accept(self):
        self.gesture((0, 1))
        self.flush()

    def test_select_all_timers_and_start_only_after_confirmation(self):
        self.gesture((0,))
        self.accept()
        self.assertEqual(TIMERS, self.nav.view)
        self.gesture((1,))
        self.gesture((1,))
        self.assertEqual(2, self.timers.selected)
        self.accept()
        self.assertEqual(ACTIONS, self.nav.view)
        self.accept()
        self.assertEqual(EDIT, self.nav.view)
        self.gesture((1,))
        self.gesture((1,))
        self.assertEqual(5, self.nav.minutes)
        self.assertEqual(EMPTY, self.timers.slots[2].state)
        self.gesture((1, 0))
        self.assertEqual(EMPTY, self.timers.slots[2].state)
        self.flush()
        self.assertEqual(TIMERS, self.nav.view)
        self.assertEqual(RUNNING, self.timers.slots[2].state)
        self.gesture((0, 1))
        self.flush()
        self.accept()
        self.assertEqual(PAUSED, self.timers.slots[2].state)

    def test_double_both_cancels_without_starting(self):
        self.nav.change(EDIT)
        self.nav.minutes = 7
        self.gesture((0, 1))
        self.gesture((1, 0))
        self.flush()
        self.assertEqual(ACTIONS, self.nav.view)
        self.assertEqual(EMPTY, self.timers.slots[0].state)

    def test_calendar_week_month_day_and_back(self):
        self.accept()
        self.assertEqual(WEEK, self.nav.view)
        self.gesture((1,))
        self.assertEqual(20801, self.nav.date)
        self.gesture((1,), duration=650)
        self.assertEqual(MONTH, self.nav.view)
        self.gesture((0,), duration=650)
        self.assertEqual(20800, self.nav.date)
        self.accept()
        self.assertEqual(DAY, self.nav.view)
        self.nav.pages = 3
        self.gesture((1,))
        self.assertEqual(1, self.nav.page)
        self.accept()
        self.assertEqual(MONTH, self.nav.view)
        self.gesture((0, 1))
        self.gesture((0, 1))
        self.assertEqual(HOME, self.nav.view)

    def test_releasing_a_late_chord_does_not_select(self):
        self.gesture((0, 1), gap=190, duration=230)
        self.flush()
        self.assertEqual(HOME, self.nav.view)
        self.assertEqual(1, self.nav.focus)

    def test_view_ignores_responses_for_previous_selection(self):
        view = CalendarView()
        self.nav.calendar_view(WEEK)
        view.request(self.nav, self.now)
        first = wire.decode(view.request(self.nav, self.now + 150))
        self.nav.date_to(self.nav.date + 1)
        view.request(self.nav, self.now + 170)
        second = wire.decode(view.request(self.nav, self.now + 340))
        self.assertNotEqual(first["id"], second["id"])
        view.accept(dict(first, status="ok", counts=[0] * 7, rows=[], pages=0))
        self.assertIsNone(view.response)
        view.accept(dict(second, status="ok", counts=[0] * 7, rows=[], pages=0))
        self.assertIsNotNone(view.response)
