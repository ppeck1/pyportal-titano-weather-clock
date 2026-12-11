import unittest
from threading import Event, Lock
from unittest.mock import patch
from zoneinfo import ZoneInfo

from bridge.tray import Tray


class Status:
    def __init__(self):
        self.refresh = Event()
        self.data = None, "error", 0

    def snapshot(self):
        return self.data


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.calendar = Status()
        self.tray = Tray(None, ZoneInfo("America/New_York"), Event(), self.calendar, Lock())

    def test_shows_last_success_and_authorization_error_independently_of_usb(self):
        self.assertIn("Never", self.tray.status()[1])
        self.calendar.data = {"fetched": 1797001200}, "auth", 1
        self.tray.port = "COM4"
        connected, last_sync, status = self.tray.status()
        self.assertEqual("PyPortal connected (COM4)", connected)
        self.assertNotIn("Never", last_sync)
        self.assertEqual("Google sign-in required", status)
        self.tray.port = None
        self.assertEqual("PyPortal disconnected", self.tray.status()[0])
        self.assertEqual(last_sync, self.tray.status()[1])

    @patch("bridge.tray.providers.authorize")
    def test_reauthorization_requests_an_immediate_refresh(self, authorize):
        self.tray.auth_running = True
        self.tray._authorize()
        authorize.assert_called_once_with(None)
        self.assertTrue(self.calendar.refresh.is_set())
        self.assertFalse(self.tray.auth_running)
        self.assertEqual("", self.tray.auth_note)
