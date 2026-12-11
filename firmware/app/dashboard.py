"""Portrait Home, Calendar and Timer pages for the Titano."""
import displayio
import terminalio
import vectorio
from adafruit_display_text import label

from . import config, wire
from .feed import WEEKDAYS, civil, time_label
from .navigation import HOME, WEEK, MONTH, DAY, TIMERS, ACTIONS, EDIT, grid_start
from .timers import RUNNING, RINGING

BG, PANEL, BORDER, AQUA, GOLD = range(5)
TEXT = 0xF3F4F1
MUTED = 0xA8BBC7
TEAL = 0x86EDDB
AMBER = 0xFFD181
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WMO = ((0,), (1, 2), (3,), (51, 53, 55, 56, 57), (61, 63, 65, 66, 67),
       (80, 81, 82), (95, 96, 99), (71, 73, 75, 77, 85, 86), (45, 48))
WEATHER = ("Clear", "Partly cloudy", "Overcast", "Drizzle", "Rain",
           "Showers", "Thunder", "Snow", "Fog", "Unknown")
STATES = ("Empty", "Ready", "Running", "Paused", "Ringing")
DIGITS = ((14, 17, 19, 21, 25, 17, 14), (4, 12, 4, 4, 4, 4, 14),
          (14, 17, 1, 2, 4, 8, 31), (30, 1, 1, 14, 1, 1, 30),
          (2, 6, 10, 18, 31, 2, 2), (31, 16, 16, 30, 1, 1, 30),
          (6, 8, 16, 30, 17, 17, 14), (31, 1, 2, 4, 8, 8, 8),
          (14, 17, 17, 14, 17, 17, 14), (14, 17, 17, 15, 1, 2, 12))


def fit(value, pixels, scale):
    font = terminalio.FONT
    parts = []
    used = 0
    dot = font.get_glyph(ord(".")).shift_x * scale
    for character in value:
        glyph = font.get_glyph(ord(character))
        if glyph is None or (glyph.shift_x <= 0 and character != " "):
            character = "?"
            glyph = font.get_glyph(ord("?"))
        width = glyph.shift_x * scale
        if used + width > pixels:
            while parts and used + 3 * dot > pixels:
                used -= parts.pop()[1]
            return "".join(char for char, _ in parts) + "..."
        parts.append((character, width))
        used += width
    return "".join(char for char, _ in parts)


def date_text(day):
    _, month, number, weekday, _, _ = civil(day * 86400, 0)
    return "{} {} {}".format(DAYS[weekday], MONTHS[month - 1], number)


def countdown(milliseconds):
    seconds = (milliseconds + 999) // 1000
    return "{:02d}:{:02d}".format(seconds // 60, seconds % 60)


class CalendarGrid:
    def __init__(self, group, rows):
        self.bitmap = displayio.Bitmap(308, 43 * rows, 4)
        palette = displayio.Palette(4)
        palette.make_transparent(0)
        palette[1], palette[2], palette[3] = TEXT, MUTED, TEAL
        group.append(displayio.TileGrid(self.bitmap, pixel_shader=palette, x=7, y=124))
        self.key = None

    def paint(self, start, count, month, calendar):
        marks = tuple(bool(calendar.count(start + index)) for index in range(count))
        key = start, month, marks
        if key == self.key:
            return
        self.key = key
        self.bitmap.fill(0)
        for index in range(count):
            row, col = divmod(index, 7)
            _, actual_month, number, _, _, _ = civil((start + index) * 86400, 0)
            color = 2 if month and actual_month != month else 1
            digits = str(number)
            x = col * 44 + (16 if number < 10 else 10)
            y = row * 43 + 8
            for digit in digits:
                for line, pattern in enumerate(DIGITS[int(digit)]):
                    for column in range(5):
                        if pattern & (16 >> column):
                            a, b = x + 2 * column, y + 2 * line
                            self.bitmap[a, b] = self.bitmap[a + 1, b] = color
                            self.bitmap[a, b + 1] = self.bitmap[a + 1, b + 1] = color
                x += 12
            if marks[index]:
                for b in range(row * 43 + 29, row * 43 + 33):
                    for a in range(col * 44 + 19, col * 44 + 23):
                        self.bitmap[a, b] = 3


class Dashboard:
    def __init__(self, display):
        self.display = display
        self.colors = displayio.Palette(5)
        for index, color in enumerate((0x101820, 0x1A2935, 0x344858, 0x2A6664, 0x754B23)):
            self.colors[index] = color
        self.page = None
        self.icon = None
        self.weather_bitmap = None
        try:
            self.weather_bitmap = displayio.OnDiskBitmap("/assets/weather_icons_32x32_9.bmp")
        except (OSError, ValueError):
            print("Weather artwork unavailable")

    def box(self, x, y, width, height, fill=PANEL):
        rectangle = vectorio.Rectangle(pixel_shader=self.colors, color_index=fill,
                                       x=x, y=y, width=width, height=height)
        self.group.append(rectangle)
        return rectangle

    def text(self, key, x, y, scale=1, width=None, color=TEXT, centered=False):
        width = width if width is not None else 308 - x
        line = label.Label(terminalio.FONT, text="", color=color, scale=scale)
        line.anchor_point = (0.5 if centered else 0.0, 0.5)
        line.anchored_position = (x + width // 2 if centered else x, y)
        self.group.append(line)
        self.labels[key] = line, width, scale
        return line

    def set(self, key, value, color=None):
        line, width, scale = self.labels[key]
        if self.values.get(key) != value:
            line.text = fit(value, width, scale)
            self.values[key] = value
        if color is not None and line.color != color:
            line.color = color

    def button(self, key, x, y, width, title):
        button = self.box(x, y, width, 42)
        self.text(key, x + 3, y + 21, 2, width - 6, centered=True)
        self.set(key, title)
        return button

    def rows(self, count, y, gap):
        for i in range(count):
            top = y + gap * i
            self.text(("hour", i), 14, top, 1, 55, TEAL)
            self.text(("event", i), 74, top, 2, 230)

    def set_rows(self, count, rows):
        for i in range(count):
            time, title = rows[i] if i < len(rows) else ("", "")
            self.set(("hour", i), time)
            self.set(("event", i), title)

    def build(self, view):
        self.grid = None
        self.display.root_group = None
        self.group = displayio.Group()
        self.labels, self.values, self.cells = {}, {}, []
        self.box(0, 0, 320, 480, BG)
        self.icon = None
        if view == HOME:
            self.layout_home()
        elif view in (WEEK, MONTH, DAY):
            self.layout_calendar(view)
        else:
            self.layout_timers(view)
        self.alert = self.box(10, 392, 300, 78, GOLD)
        self.alert_text = self.text("alert", 17, 416, 3, 286, centered=True)
        self.alert_hint = self.text("alert_hint", 17, 447, 1, 286, centered=True)
        self.set("alert_hint", "Press a button to dismiss")
        self.alert.hidden = self.alert_text.hidden = self.alert_hint.hidden = True
        self.display.root_group = self.group
        self.page = view

    def layout_home(self):
        self.text("date", 10, 27, 3, 300, TEAL, centered=True)
        self.text("clock", 9, 93, 8, 302, centered=True)
        self.box(12, 150, 296, 100)
        self.text("temperature", 92, 180, 5, 205)
        self.text("weather", 92, 221, 2, 205, MUTED)
        if self.weather_bitmap:
            graphic = displayio.Group(scale=2, x=18, y=167)
            self.icon = displayio.TileGrid(self.weather_bitmap, pixel_shader=self.weather_bitmap.pixel_shader,
                                          tile_width=32, tile_height=32)
            self.icon.hidden = True
            graphic.append(self.icon)
            self.group.append(graphic)
        self.text("today", 12, 277, 3, 120, TEAL)
        self.set("today", "Today")
        self.text("status", 133, 277, 1, 173, MUTED)
        self.text("all_day", 14, 302, 1, 289, MUTED)
        self.rows(3, 330, 28)
        self.text("empty", 14, 350, 2, 292, MUTED)
        self.left = self.button("left", 12, 426, 132, "Timers")
        self.right = self.button("right", 152, 426, 156, "Calendar")

    def draw_home(self, nav, feed):
        utc = feed.utc
        if utc is not None:
            _, _, _, _, hour, minute = feed.local(utc)
            self.set("date", date_text(nav.today))
            self.set("clock", time_label(hour, minute), AMBER if feed.offline else TEXT)
        else:
            self.set("date", "Waiting for time")
            self.set("clock", "--:--", TEXT)
        self.left.color_index = AQUA if nav.focus == 0 else PANEL
        self.right.color_index = AQUA if nav.focus == 1 else PANEL
        weather = feed.weather
        if weather:
            selected = len(WMO)
            for index, codes in enumerate(WMO):
                if weather["condition"] in codes:
                    selected = index
                    break
            if self.icon:
                self.icon.hidden = selected == len(WMO)
                if selected < len(WMO) and self.icon[0] != selected:
                    self.icon[0] = selected
            degree = "°" if terminalio.FONT.get_glyph(176) else " "
            self.set("temperature", "{}{}F".format(round(weather["temperature"]), degree))
            stale = feed.stale(weather, feed.weather_status, config.WEATHER_STALE_S)
            self.set("weather", WEATHER[selected] + (" (stale)" if stale else ""), AMBER if stale else MUTED)
        else:
            self.set("temperature", "-- F")
            self.set("weather", "Weather unavailable")
        agenda = feed.agenda
        rows, day_note, empty = [], "", ""
        if agenda and utc is not None:
            stale = feed.stale(agenda, feed.agenda_status, config.AGENDA_STALE_S)
            _, _, _, _, hour, minute = feed.local(agenda["fetched"])
            state = "Sign-in required" if feed.agenda_status == "auth" else ("Stale" if stale else "Synced")
            self.set("status", state + " " + time_label(hour, minute), AMBER if stale else MUTED)
            midnight = (nav.today + 1) * 86400 - feed.clock["offset"]
            for event in agenda["events"]:
                if event["end"] > utc and event["start"] < midnight:
                    rows.append((event["start_label"], event["title"]))
            summary = agenda.get("all_day")
            if summary and summary["until"] > utc:
                day_note = summary["text"]
            if not rows:
                empty = "No more events today"
        else:
            self.set("status", "Calendar sign-in required" if feed.agenda_status == "auth" else "Waiting for Calendar", AMBER)
        self.set_rows(3, rows)
        self.set("all_day", day_note)
        self.set("empty", empty)

    def layout_calendar(self, view):
        self.text("title", 12, 27, 3, color=TEAL)
        if view in (WEEK, MONTH):
            self.left = self.button("week", 12, 54, 143, "Week")
            self.right = self.button("month", 165, 54, 143, "Month")
            for i in range(7):
                self.text(("weekday", i), 6 + i * 44, 110, 1, 44, MUTED, centered=True)
                self.set(("weekday", i), WEEKDAYS[i])
            for i in range(42 if view == MONTH else 7):
                row, col = divmod(i, 7)
                x, y = 7 + col * 44, 124 + row * 43
                self.cells.append(self.box(x, y, 41, 40))
            self.grid = CalendarGrid(self.group, 6 if view == MONTH else 1)
            self.text("date", 12, 169 if view == WEEK else 400, 2, 296)
            if view == WEEK:
                self.rows(5, 206, 35)
            self.text("status", 12, 419, 1, 296, MUTED)
            self.button("back", 12, 433, 143, "Back")
            self.button("today", 165, 433, 143, "Today")
        else:
            self.text("status", 12, 59, 2, 296, MUTED)
            self.rows(5, 105, 62)
            self.button("previous", 12, 429, 92, "Prev")
            self.button("back", 114, 429, 92, "Back")
            self.button("next", 216, 429, 92, "Next")

    def draw_calendar(self, nav, calendar, feed):
        response = calendar.response if calendar.selection == nav.selection() else None
        rows = response.get("rows", ()) if response else ()
        state = response["status"] if response else None
        if state == "ok" and feed.offline:
            state = "stale"
        status = {"auth": "Google sign-in required", "error": "Calendar unavailable",
                  "stale": "Cached calendar", "ok": "No events on this date" if not rows else ""}.get(
                      state, "Waiting for PC" if feed.offline else "Loading calendar")
        if nav.view == DAY:
            self.set("title", date_text(nav.date))
            nav.pages = response.get("pages", 0) if response else nav.pages
            if nav.pages > 1:
                status = "{}{} of {}".format((status + " | ") if status else "", nav.page + 1, nav.pages)
            self.set_rows(5, rows)
        else:
            start = grid_start(nav.date, nav.view)
            year, month, _, _, _, _ = civil(nav.date * 86400, 0)
            self.set("title", "{} {}".format(MONTHS[month - 1], year))
            self.set("date", date_text(nav.date))
            self.left.color_index = AQUA if nav.view == WEEK else PANEL
            self.right.color_index = AQUA if nav.view == MONTH else PANEL
            for index, cell in enumerate(self.cells):
                day = start + index
                cell.color_index = AQUA if day == nav.date else (BORDER if day == nav.today else PANEL)
            self.grid.paint(start, len(self.cells), month if nav.view == MONTH else None, calendar)
            if nav.view == WEEK:
                self.set_rows(5, rows)
            elif state == "ok":
                status = "Select a date to see events"
        self.set("status", status, MUTED if state == "ok" else AMBER)

    def layout_timers(self, view):
        self.text("title", 12, 30, 4, color=TEAL)
        if view == TIMERS:
            for i in range(3):
                y = 82 + 100 * i
                self.cells.append(self.box(12, y, 296, 88))
                self.text(("slot", i), 22, y + 22, 2, 118)
                self.set(("slot", i), "Timer " + str(i + 1))
                self.text(("state", i), 22, y + 62, 2, 118, MUTED)
                self.text(("remaining", i), 142, y + 46, 4, 154)
            self.text("hint", 12, 402, 1, 296, MUTED)
            self.set("hint", "Left / Right select   Both opens")
            self.button("back", 12, 430, 296, "Back")
        elif view == ACTIONS:
            self.text("remaining", 12, 116, 7, 296, centered=True)
            for i in range(3):
                y = 176 + i * 63
                self.cells.append(self.box(12, y, 296, 53))
                self.text(("action", i), 21, y + 26, 3, 278, centered=True)
            self.text("hint", 12, 401, 2, 296, AMBER, centered=True)
            self.button("back", 12, 430, 296, "Back")
        else:
            self.text("remaining", 12, 132, 7, 296, centered=True)
            self.button("less", 12, 236, 143, "-1 min")
            self.button("more", 165, 236, 143, "+1 min")
            self.text("hint", 12, 324, 2, 296, MUTED, centered=True)
            self.set("hint", "Double tap for 5 min")
            self.button("back", 12, 430, 143, "Back")
            self.right = self.button("start", 165, 430, 143, "Start")

    def draw_timers(self, nav, now):
        timers = nav.timers
        self.set("title", "Timers" if nav.view == TIMERS else "Timer " + str(timers.selected + 1))
        if nav.view == TIMERS:
            for i, slot in enumerate(timers.slots):
                self.cells[i].color_index = GOLD if slot.state == RINGING else (AQUA if i == timers.selected else PANEL)
                self.set(("state", i), STATES[slot.state])
                self.set(("remaining", i), countdown(slot.remaining(now)))
        elif nav.view == ACTIONS:
            slot = timers.slots[timers.selected]
            self.set("remaining", countdown(slot.remaining(now)))
            actions = nav.actions()
            for i, cell in enumerate(self.cells):
                cell.hidden = i >= len(actions)
                cell.color_index = AQUA if i == nav.action else PANEL
                self.set(("action", i), actions[i] if i < len(actions) else "")
            self.set("hint", "Confirm Clear" if nav.clear else "")
        else:
            self.set("remaining", countdown(nav.minutes * 60000))
            self.right.color_index = AQUA if nav.minutes else PANEL

    def render(self, nav, feed, calendar, now):
        if self.page != nav.view:
            self.build(nav.view)
        if nav.view == HOME:
            self.draw_home(nav, feed)
        elif nav.view in (WEEK, MONTH, DAY):
            self.draw_calendar(nav, calendar, feed)
        else:
            self.draw_timers(nav, now)
        alerts = nav.timers.alerts
        self.alert.hidden = self.alert_text.hidden = self.alert_hint.hidden = not alerts
        if alerts:
            self.set("alert", "Timer {} ringing".format(alerts[0] + 1))

    def tap(self, point, nav, now):
        x, y = point[:2]
        if nav.timers.alerts:
            if 392 <= y <= 470:
                nav.touch("dismiss", now)
            return
        if nav.view == HOME:
            if y >= 426:
                nav.touch("home", now, 0 if x < 148 else 1)
            elif 256 <= y < 418:
                nav.touch("home", now, 1)
        elif nav.view in (WEEK, MONTH):
            if 54 <= y <= 96:
                nav.touch("mode", now, WEEK if x < 160 else MONTH)
            elif y >= 433:
                nav.touch("back" if x < 160 else "today", now)
            elif x >= 7 and 124 <= y < (382 if nav.view == MONTH else 167):
                col, row = (x - 7) // 44, (y - 124) // 43
                if col < 7:
                    nav.touch("date", now, grid_start(nav.date, nav.view) + row * 7 + col)
        elif nav.view == DAY and y >= 429:
            if 108 <= x < 213:
                nav.touch("back", now)
            else:
                nav.touch("move", now, 0 if x < 108 else 1)
        elif nav.view == TIMERS:
            if 82 <= y < 370 and (y - 82) % 100 < 88:
                nav.touch("timer", now, (y - 82) // 100)
            elif y >= 430:
                nav.touch("back", now)
        elif nav.view == ACTIONS:
            if 176 <= y < 365 and (y - 176) % 63 < 53:
                index = (y - 176) // 63
                if index < len(nav.actions()):
                    nav.touch("action", now, index)
            elif y >= 430:
                nav.touch("back", now)
        elif nav.view == EDIT:
            if 236 <= y <= 278:
                nav.touch("move", now, 0 if x < 160 else 1)
            elif y >= 430:
                nav.touch("back" if x < 160 else "accept", now)
