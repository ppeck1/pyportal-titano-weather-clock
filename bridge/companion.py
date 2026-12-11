"""Windows USB companion. Run from the repository root with -m bridge.companion."""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo

from firmware.app import config, wire
from . import providers

DEFAULTS = {
    "port": None, "device_id": config.DEVICE_ID, "usb_serial_number": None,
    "timezone": "Europe/London", "calendars": ["primary"], "busy_titles": False,
    "latitude": 51.4779, "longitude": 0.0, "location": "Greenwich, UK",
    "calendar_seconds": 60, "weather_seconds": 600, "clock_seconds": 30,
}
RECONNECT_SECONDS = 2
HELLO_SECONDS = 5
HEARTBEAT_SECONDS = 8


def encoded(frame):
    result = (json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(result) > config.FRAME_BYTES or wire.decode(result[:-1]) is None:
        raise ValueError("Invalid outgoing dashboard frame")
    return result


class Provider:
    def __init__(self, kind, fetch, every, cache, stop):
        self.kind, self.fetch, self.every, self.cache, self.stop = kind, fetch, every, cache, stop
        self.lock, self.refresh = Lock(), Event()
        self.status = "error"
        self.revision = 0
        try:
            self.value = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.value = None

    def run(self):
        failures = 0
        while not self.stop.is_set():
            self.refresh.clear()
            try:
                result = self.fetch()
                status = "ok"
                failures = 0
            except providers.AuthorizationRequired:
                result, status = None, "auth"
                failures += 1
            except Exception as exc:
                result, status = None, "error"
                failures += 1
                print(f"{self.kind} refresh failed ({type(exc).__name__})")
            with self.lock:
                if result is not None:
                    self.value = result
                self.status = status
                self.revision += 1
            if result is not None:
                try:
                    providers.write_private(self.cache, json.dumps(result, ensure_ascii=False))
                except OSError:
                    print(f"{self.kind} cache could not be saved")
            delay = self.every if not failures else max(self.every, min(900, 15 * 2 ** min(failures, 6)))
            self.refresh.wait(delay)

    def snapshot(self):
        with self.lock:
            return self.value, self.status, self.revision

    def frames(self, now, zone, last_revision):
        value, status, revision = self.snapshot()
        if revision == last_revision:
            return revision, ()
        frames = []
        fetched = None
        if value:
            try:
                fetched = value["fetched"]
                good = providers.agenda_frame(value, now, zone) if self.kind == "agenda" else value
                encoded(good)
                frames.append(good)
            except (AttributeError, KeyError, TypeError, ValueError):
                status, fetched = "error", None
        if status != "ok" or not frames:
            frames.append(providers.frame(self.kind, status="error" if status == "ok" else status, fetched=fetched))
        return revision, frames


def hello_matches(message, settings, diagnostic):
    return (message and message.get("type") == "hello"
            and message.get("product") == config.PRODUCT
            and message.get("device") == settings["device_id"]
            and message.get("diagnostic", False) == diagnostic)


def device_hello(port, settings, diagnostic=False):
    lines = wire.Lines()
    until = monotonic() + HELLO_SECONDS
    while monotonic() < until:
        for line in lines.feed(port.read(128)):
            message = wire.decode(line)
            if hello_matches(message, settings, diagnostic):
                return message
    return None


def identify(port, settings, diagnostic=False):
    return device_hello(port, settings, diagnostic) is not None


def candidates(settings, list_ports):
    ports = sorted(list_ports.comports(), key=lambda port: port.device)
    serial_number = settings["usb_serial_number"]
    if settings["port"] and not serial_number:
        return [settings["port"]]
    return [port.device for port in ports
            if (not settings["port"] or port.device.casefold() == settings["port"].casefold())
            and port.vid == 0x239A and (not serial_number or serial_number == port.serial_number)]


def send(port, frame):
    data = encoded(frame)
    if port.write(data) != len(data):
        raise OSError("Incomplete USB write")


def connected(port, settings, zone, workers, demo, stop, browser=None, boot=None):
    sent = {}
    due = 0.0
    clock_due = 0.0
    # Send cache immediately. Starting a refresh after this write preserves the initial status.
    first = True
    lines = wire.Lines()
    last_hello = monotonic()
    while not stop.is_set():
        tick = monotonic()
        now = datetime.now(providers.UTC)
        if tick >= clock_due:
            send(port, providers.clock_frame(now, zone))
            clock_due = tick + settings["clock_seconds"]
        if demo:
            if tick >= due:
                for message in providers.demo_frames(now, zone)[1:]:
                    send(port, message)
                due = tick + settings["calendar_seconds"]
        else:
            for worker in workers:
                revision, frames = worker.frames(now, zone, sent.get(worker.kind))
                for message in frames:
                    send(port, message)
                sent[worker.kind] = revision
        if first:
            for worker in workers:
                worker.refresh.set()
            first = False
        if port.in_waiting:
            for line in lines.feed(port.read(min(port.in_waiting, 256))):
                inbound = wire.decode(line)
                if hello_matches(inbound, settings, False):
                    last_hello = tick
                    next_boot = inbound.get("boot")
                    if next_boot is not None and next_boot != boot:
                        boot = next_boot
                        # CircuitPython can reload while Windows keeps the same COM port open.
                        sent.clear()
                        clock_due = due = 0.0
                elif browser and inbound and inbound["type"] == "calendar_request":
                    browser.request(inbound)
        if browser:
            reply = browser.drain()
            if reply:
                send(port, reply)
        if tick - last_hello >= HEARTBEAT_SECONDS:
            raise OSError("USB dashboard stopped responding")
        stop.wait(0.1)


def run(settings, zone, directory, demo, diagnostic, with_tray=False):
    import serial
    from serial.tools import list_ports

    stop = Event()
    workers = []
    tray = None
    browser = None
    if not (demo or diagnostic):
        calendar_access = Lock()
        calendar = providers.Calendar(directory, settings, zone)
        from .calendar_browser import CalendarBrowser
        browser = CalendarBrowser(calendar, calendar_access, stop)

        def fetch_calendar():
            with calendar_access:
                return calendar()

        workers = [
            Provider("agenda", fetch_calendar,
                     settings["calendar_seconds"], directory / "agenda-cache.json", stop),
            Provider("weather", lambda: providers.weather(settings),
                     settings["weather_seconds"], directory / "weather-cache.json", stop),
        ]
        for worker in workers:
            Thread(target=worker.run, daemon=True).start()
        if with_tray:
            from .tray import Tray
            tray = Tray(directory, zone, stop, workers[0], calendar_access)

    def service():
        while not stop.is_set():
            for name in candidates(settings, list_ports):
                try:
                    with serial.Serial(name, baudrate=115200, timeout=0.15, write_timeout=1) as port:
                        hello = device_hello(port, settings, diagnostic)
                        if not hello:
                            continue
                        print(f"Identified {settings['device_id']} on {name}")
                        if diagnostic:
                            send(port, providers.clock_frame(datetime.now(providers.UTC), zone))
                            print("Sent a sample clock frame. Check the console for receipt.")
                            return
                        if tray:
                            tray.port = name
                        connected(port, settings, zone, workers, demo, stop, browser, hello.get("boot"))
                except OSError:
                    continue
                finally:
                    if tray:
                        tray.port = None
            stop.wait(RECONNECT_SECONDS)

    try:
        if tray:
            tray.run(service)
        else:
            service()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for worker in workers:
            worker.refresh.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Send synthetic data over USB")
    mode.add_argument("--demo-stdout", action="store_true", help="Print one synthetic snapshot and exit")
    mode.add_argument("--diagnostic", action="store_true", help="Identify diagnostic firmware and send one clock frame")
    mode.add_argument("--authorize", action="store_true", help="Request Google read-only consent on this PC")
    mode.add_argument("--tray", action="store_true", help="Show the Windows notification-area controls")
    parser.add_argument("--port", help="Override the data port (for example COM7)")
    args = parser.parse_args()
    local = os.environ.get("LOCALAPPDATA")
    directory = (Path(local) if local else Path.home() / ".local" / "share") / "PyPortalTitanoDashboard"
    settings = DEFAULTS.copy()
    file = directory / "settings.json"
    if file.is_file():
        settings.update(json.loads(file.read_text(encoding="utf-8-sig")))
    if args.port:
        settings["port"] = args.port
    if not 0 < settings["clock_seconds"] < config.OFFLINE_MS / 1000:
        parser.error("clock_seconds must be positive and shorter than the board's offline timeout")
    if any(settings[key] <= 0 for key in ("calendar_seconds", "weather_seconds")):
        parser.error("Calendar and weather intervals must be positive")
    if not isinstance(settings["calendars"], list) or not settings["calendars"] or not all(
        isinstance(calendar, str) and calendar for calendar in settings["calendars"]
    ):
        parser.error("calendars must be a nonempty list of calendar IDs")
    if not wire.label(settings["device_id"], 40):
        parser.error("device_id must be a nonempty printable string, up to 40 characters")
    if args.authorize:
        directory.mkdir(parents=True, exist_ok=True)
        providers.authorize(directory)
        print("Calendar read-only credentials saved to the local companion directory")
        return
    zone = ZoneInfo(settings["timezone"])
    if args.demo_stdout:
        for message in providers.demo_frames(datetime.now(providers.UTC), zone):
            print(encoded(message).decode("utf-8"), end="")
        return
    if not (args.demo or args.diagnostic):
        directory.mkdir(parents=True, exist_ok=True)
    run(settings, zone, directory, args.demo, args.diagnostic, args.tray)


if __name__ == "__main__":
    main()
