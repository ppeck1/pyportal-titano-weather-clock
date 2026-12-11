"""Windows notification-area controls for the USB companion."""
from datetime import datetime
from threading import Event, Lock, Thread

from . import providers


class Tray:
    def __init__(self, directory, zone, stop, calendar, calendar_access):
        self.directory, self.zone, self.stop = directory, zone, stop
        self.calendar, self.calendar_access = calendar, calendar_access
        self.port = None
        self.auth_lock = Lock()
        self.auth_running = False
        self.auth_note = ""
        self.ready = Event()

    def status(self):
        port = self.port
        value, state, _ = self.calendar.snapshot()
        stamp = value.get("fetched") if isinstance(value, dict) else None
        date = datetime.fromtimestamp(stamp, self.zone).strftime("%b %d, %H:%M") if stamp else "Never"
        connection = f"PyPortal connected ({port})" if port else "PyPortal disconnected"
        sync = f"Last Calendar sync: {date}"
        detail = self.auth_note or {"auth": "Google sign-in required", "error": "Waiting for Calendar" if not stamp
                                    else "Calendar refresh pending or failed", "ok": "Calendar up to date"}[state]
        return connection, sync, detail

    def authorize(self, icon, item):
        with self.auth_lock:
            if self.auth_running:
                return
            self.auth_running = True
            self.auth_note = "Waiting for Google consent in your browser"
        Thread(target=self._authorize, daemon=True).start()

    def _authorize(self):
        try:
            with self.calendar_access:
                providers.authorize(self.directory)
            self.auth_note = ""
            self.calendar.refresh.set()
        except Exception as exc:
            self.auth_note = "Google authorization did not finish"
            print(f"Calendar reauthorization failed ({type(exc).__name__})")
        finally:
            with self.auth_lock:
                self.auth_running = False

    def run(self, sync):
        import pystray
        from PIL import Image, ImageDraw

        def art(online):
            image = Image.new("RGBA", (64, 64))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((7, 5, 56, 59), radius=12, fill="#25394B")
            draw.rounded_rectangle((13, 11, 50, 46), radius=6, fill="#DFF5F3")
            draw.ellipse((24, 17, 39, 32), outline="#25394B", width=3)
            draw.line((32, 20, 32, 25, 36, 26), fill="#25394B", width=2)
            draw.ellipse((42, 39, 62, 59), fill="#13A775" if online else "#D18F3D",
                         outline="#25394B", width=3)
            return image

        def close(icon, item):
            self.stop.set()
            icon.stop()

        def status_item(index):
            return pystray.MenuItem(lambda _: self.status()[index], None, enabled=False)

        def setup(icon):
            icon.visible = True
            print("Windows notification-area icon started")
            self.ready.set()
            previous = None
            while not self.stop.is_set():
                current = (*self.status(), self.auth_running)
                if current != previous:
                    icon.icon = art(bool(self.port))
                    icon.title = "PyPortal | " + ("Connected" if self.port else "Disconnected")
                    icon.update_menu()
                    previous = current
                self.stop.wait(0.7)

        icon = pystray.Icon("PyPortalTitano", art(False), "PyPortal",
                            pystray.Menu(*(status_item(i) for i in range(3)),
                                         pystray.Menu.SEPARATOR,
                                         pystray.MenuItem("Reauthorize Google", self.authorize,
                                                          enabled=lambda _: not self.auth_running),
                                         pystray.MenuItem("Exit companion", close)))
        errors = []

        def worker():
            self.ready.wait()
            try:
                if not self.stop.is_set():
                    sync()
            except Exception as exc:
                errors.append(exc)
            finally:
                self.stop.set()
                icon.stop()

        Thread(target=worker, daemon=True).start()
        try:
            icon.run(setup)
        finally:
            self.stop.set()
            self.ready.set()
        if errors:
            raise errors[0]
