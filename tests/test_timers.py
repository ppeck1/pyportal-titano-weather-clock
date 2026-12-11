import unittest

from firmware.app.timers import (
    EMPTY, MINUTE, PAUSED, READY, RINGING, RUNNING, TICK_PERIOD, Controls, Timers, after,
)


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.t = Timers()
        self.c = Controls(self.t)

    def edge(self, side, down, tick):
        self.c.edge(side, down, tick % TICK_PERIOD)

    def tap(self, side, tick, hold=40):
        self.edge(side, True, tick)
        self.edge(side, False, tick + hold)

    def both(self, tick, gap=40, first=0):
        self.edge(first, True, tick)
        self.edge(1 - first, True, tick + gap)
        self.edge(first, False, tick + gap + 400)
        self.edge(1 - first, False, tick + gap + 420)

    def test_boot_defaults(self):
        self.assertEqual([EMPTY] * 3, [slot.state for slot in self.t.slots])
        self.assertEqual(0, self.t.selected)

    def test_left_then_both_starts_only_completed_tap(self):
        self.tap(0, 0)
        self.both(90)
        self.assertEqual(60130, self.t.slots[0].deadline)
        self.assertEqual(RUNNING, self.t.slots[0].state)
        self.assertEqual(1, self.t.selected)
        self.assertEqual(EMPTY, self.t.slots[1].state)

    def test_double_left_then_double_right(self):
        self.t.adjust(0, 10 * MINUTE)
        for side, begin, end in ((0, 0, 15), (1, 500, 10)):
            self.tap(side, begin)
            self.tap(side, begin + 100)
            self.assertEqual(end * MINUTE, self.t.slots[0].stopped)

    def test_clamp_and_start_at_zero(self):
        self.t.adjust(0, 3 * MINUTE)
        self.tap(1, 0)
        self.tap(1, 100)
        self.both(500)
        self.assertEqual(EMPTY, self.t.slots[0].state)
        self.assertIsNotNone(self.t.cue_until)
        self.t.adjust(0, 97 * MINUTE)
        self.tap(0, 2000)
        self.tap(0, 2120)
        self.assertEqual(99 * MINUTE, self.t.slots[0].stopped)

    def test_double_boundary_both_directions_across_wrap(self):
        for side in (0, 1):
            for gap in (300, 301):
                with self.subTest(side=side, gap=gap):
                    self.setUp()
                    self.t.adjust(0, 10 * MINUTE)
                    self.tap(side, TICK_PERIOD - 100)
                    self.tap(side, TICK_PERIOD - 60 + gap)
                    sign = 1 if side == 0 else -1
                    self.assertEqual((10 + sign * (5 if gap == 300 else 2)) * MINUTE, self.t.slots[0].stopped)

    def test_overlap_boundary_both_orders(self):
        for first in (0, 1):
            for gap in (150, 151):
                with self.subTest(first=first, gap=gap):
                    self.setUp()
                    self.t.adjust(0, MINUTE)
                    self.both(TICK_PERIOD - 100, gap, first)
                    if gap == 150:
                        self.assertEqual(RUNNING, self.t.slots[0].state)
                        self.assertEqual(60050, self.t.slots[0].deadline)
                    else:
                        self.assertEqual(READY, self.t.slots[0].state)
                        self.assertEqual(MINUTE, self.t.slots[0].stopped)

    def test_opposite_nonoverlapping_taps_remain_separate(self):
        self.tap(0, 0)
        self.tap(1, 90)
        self.tap(0, 160)
        self.assertEqual(MINUTE, self.t.slots[0].stopped)

    def test_touch_selection_clears_pair_and_is_ignored_while_held(self):
        self.tap(0, 0)
        self.c.touch("select", 100, 1)
        self.edge(0, True, 130)
        self.c.touch("select", 150, 2)
        self.edge(0, False, 170)
        self.assertEqual([MINUTE, MINUTE, 0], [slot.stopped for slot in self.t.slots])

    def test_four_fast_taps_add_ten_and_hold_has_no_repeat(self):
        for tick in (10, 100, 200, 300):
            self.tap(0, tick)
        self.assertEqual(10 * MINUTE, self.t.slots[0].stopped)
        self.edge(0, True, 1000)
        self.c.expire(9000)
        self.assertEqual(10 * MINUTE, self.t.slots[0].stopped)
        self.edge(0, False, 9000)
        self.assertEqual(11 * MINUTE, self.t.slots[0].stopped)

    def test_three_running_pause_adjust_resume_and_ignore_running_gestures(self):
        for index in range(3):
            self.tap(0, index * 750)
            self.both(index * 750 + 100)
        deadlines = [slot.deadline for slot in self.t.slots]
        self.c.touch("select", 2300, 1)
        self.tap(0, 2450)
        self.both(2600)
        self.assertEqual(deadlines, [slot.deadline for slot in self.t.slots])
        self.c.touch("pause", 3250)
        self.assertEqual(PAUSED, self.t.slots[1].state)
        self.tap(0, 3350)
        self.assertEqual(deadlines[1] - 3250 + MINUTE, self.t.slots[1].stopped)
        self.both(3550)
        self.assertEqual(deadlines[0], self.t.slots[0].deadline)
        self.assertEqual(deadlines[2], self.t.slots[2].deadline)
        self.assertEqual(deadlines[1] - 3250 + MINUTE + 3590, self.t.slots[1].deadline)

    def test_double_right_restores_paused_baseline_even_after_first_tap_hits_zero(self):
        self.t.adjust(0, 7 * MINUTE + 3510)
        self.t.start(0, 0)
        self.t.select(0)
        self.c.touch("pause", 6 * MINUTE)
        self.tap(1, 370000)
        self.tap(1, 370100)
        self.assertEqual(EMPTY, self.t.slots[0].state)
        self.assertEqual(0, self.t.slots[0].stopped)

    def test_two_expire_together_dismiss_one_and_keep_third(self):
        for index, duration in enumerate((MINUTE, MINUTE, 3 * MINUTE)):
            self.t.adjust(index, duration)
            self.t.start(index, 500)
        self.c.expire(60500)
        self.assertEqual([0, 1], self.t.alerts)
        self.assertEqual([RINGING, RINGING, RUNNING], [slot.state for slot in self.t.slots])
        self.both(60650)
        self.assertEqual([1], self.t.alerts)
        self.assertEqual(180500, self.t.slots[2].deadline)
        self.tap(1, 62000)
        self.assertEqual([], self.t.alerts)

    def test_held_at_expiry_and_queue_deadline_order(self):
        self.t.adjust(0, MINUTE + 10)
        self.t.adjust(1, MINUTE)
        self.t.start(0, 0)
        self.t.start(1, 0)
        self.edge(1, True, 59000)
        self.c.expire(60011)
        self.assertEqual([1, 0], self.t.alerts)
        self.edge(0, True, 60100)
        self.edge(0, False, 60110)
        self.edge(1, False, 60120)
        self.assertEqual([1, 0], self.t.alerts)
        self.c.touch("dismiss", 60130)
        self.assertEqual([0], self.t.alerts)

    def test_clear_confirmation_and_no_overwriting_prepared_slots(self):
        self.t.adjust(0, MINUTE)
        self.t.adjust(1, MINUTE)
        self.both(100)
        self.assertEqual(2, self.t.selected)
        self.c.touch("select", 850, 1)
        self.c.touch("clear", 1000)
        self.c.touch("clear", 4001)
        self.assertEqual(READY, self.t.slots[1].state)
        self.c.touch("clear", 7001)
        self.assertEqual(EMPTY, self.t.slots[1].state)

    def test_overflow_drops_incomplete_gesture_until_release(self):
        self.tap(0, 10)
        self.edge(0, True, 80)
        self.c.resync(3)
        self.edge(0, False, 90)
        self.edge(1, False, 100)
        self.assertEqual(MINUTE, self.t.slots[0].stopped)
        self.tap(0, 120)
        self.assertEqual(2 * MINUTE, self.t.slots[0].stopped)

    def test_deadline_and_clear_wrap(self):
        self.t.adjust(0, 3000)
        self.t.start(0, TICK_PERIOD - 1500)
        self.assertEqual(1500, self.t.slots[0].deadline)
        self.c.expire(1499)
        self.assertEqual(1, self.t.slots[0].remaining(1499))
        self.c.expire(1500)
        self.assertEqual([0], self.t.alerts)
