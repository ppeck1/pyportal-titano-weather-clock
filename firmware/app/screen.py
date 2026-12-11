"""One resident portrait display and its matching touch targets."""
import displayio
import terminalio
import vectorio
from adafruit_display_text import label

from . import config
from .feed import WEEKDAYS, time_label
from .timers import READY, RUNNING, PAUSED, RINGING, diff

BG = 0x101820
PANEL = 0x1A2935
TEXT = 0xF3F4F1
MUTED = 0xA8BBC7
AQUA = 0x7FE4D4
GOLD = 0xFFD181
BORDER = 0x344858
WMO = ((0,), (1, 2), (3,), (51, 53, 55, 56, 57), (61, 63, 65, 66, 67),
       (80, 81, 82), (95, 96, 99), (71, 73, 75, 77, 85, 86), (45, 48))
WEATHER = ("Clear", "Partly cloudy", "Overcast", "Drizzle", "Rain",
           "Showers", "Thunder", "Snow", "Fog", "Unknown")
STATES = ("Empty", "Ready", "Running", "Paused", "Ringing")
COLORS = (MUTED, AQUA, TEXT, GOLD, GOLD)


def fit(value, pixels, scale):
    """Measure actual font advances and substitute a visible glyph when absent."""
    if not value:
        return ""
    width = 0
    shown = []
    dot = terminalio.FONT.get_glyph(ord(".")).shift_x * scale
    for char in value:
        glyph = terminalio.FONT.get_glyph(ord(char))
        if glyph is None or (glyph.shift_x <= 0 and char != " "):
            char = "?"
            glyph = terminalio.FONT.get_glyph(ord(char))
        advance = glyph.shift_x * scale
        width += advance
        if width > pixels:
            while shown and width - advance + 3 * dot > pixels:
                width -= shown.pop()[1]
            return "".join(char for char, _ in shown) + "..."
        shown.append((char, advance))
    return "".join(char for char, _ in shown)


class Screen:
    def __init__(self, display):
        self.display = display
        self.width, self.height = display.width, display.height
        self.context_y, self.tiles_y = self.y(320), self.y(364)
        self.action = None
        self.lines = {}
        self.group = displayio.Group()
        self.palette = {}
        for color in (BG, PANEL, BORDER, AQUA, GOLD):
            palette = displayio.Palette(1)
            palette[0] = color
            self.palette[color] = palette
        self.box(0, 0, self.width, self.height, BG)
        for y in (108, 319):
            self.box(10, self.y(y), self.width - 20, 1, BORDER)
        self.box(0, self.context_y, self.width, self.tiles_y - self.context_y, PANEL)

        weather_left = self.width - 109
        self.add("date", 12, 21, width=weather_left - 18, scale=2, color=MUTED)
        self.add("clock", 12, 54, width=weather_left - 20, scale=4)
        self.add("clock_status", 12, 90, width=weather_left - 18, color=GOLD)
        self.icon = self.weather_icon(weather_left, self.y(14))
        self.add("temp", weather_left + 35, 30, width=70, scale=2)
        self.add("condition", weather_left, 61, width=103, color=MUTED)
        self.add("location", weather_left, 77, width=103)
        self.add("weather_status", weather_left, 94, width=103, color=GOLD)

        self.add("agenda_status", 12, 124, color=MUTED)
        self.add("focus", 12, 151, scale=2, color=AQUA)
        self.add("primary", 12, 181, scale=2)
        self.add("primary_time", 12, 206)
        self.add("extra_1", 12, 229)
        self.add("extra_1_time", 12, 245, color=MUTED)
        self.add("extra_2", 12, 265)
        self.add("extra_2_time", 12, 281, color=MUTED)
        self.add("all_day", 12, 305, color=MUTED)

        self.action_x = self.width - 120
        self.action_box = self.box(self.action_x, self.context_y + 2, 117,
                                   self.tiles_y - self.context_y - 3, BORDER)
        self.add("context", 12, 341, width=self.action_x - 15, scale=2)
        self.add("action", self.action_x + 10, 341, width=103, scale=2)
        self.outlines = []
        outline_colors = displayio.Palette(3)
        for index, color in enumerate((BORDER, AQUA, GOLD)):
            outline_colors[index] = color
        self.bounds = []
        for index in range(3):
            left = index * self.width // 3
            right = (index + 1) * self.width // 3
            self.bounds.append((left, right))
            inner = right - left - 8
            outline = vectorio.Rectangle(pixel_shader=outline_colors, x=left + 2, y=self.tiles_y + 6,
                                          width=right - left - 4, height=self.height - self.tiles_y - 10)
            self.group.append(outline)
            self.outlines.append(outline)
            self.box(left + 4, self.tiles_y + 8, inner, self.height - self.tiles_y - 14, PANEL)
            self.add("slot" + str(index), left + 12, 391, width=inner - 16, scale=2)
            self.add("time" + str(index), left + 12, 427, width=inner - 16, scale=2)
            self.add("state" + str(index), left + 12, 457, width=inner - 16)
        display.root_group = self.group

    def y(self, value):
        return self.height * value // 480

    def box(self, x, y, width, height, color):
        box = vectorio.Rectangle(pixel_shader=self.palette[color], x=x, y=y, width=width, height=height)
        self.group.append(box)
        return box

    def add(self, name, x, y, width=None, scale=1, color=TEXT):
        line = label.Label(terminalio.FONT, text="", x=x, y=self.y(y), color=color, scale=scale)
        self.group.append(line)
        self.lines[name] = [line, width if width is not None else self.width - x - 12, scale, None]

    def set(self, name, value, color=None):
        item = self.lines[name]
        line = item[0]
        if item[3] != value:
            line.text = fit(value, item[1], item[2])
            item[3] = value
        if color is not None and line.color != color:
            line.color = color

    def weather_icon(self, x, y):
        try:
            bitmap = displayio.OnDiskBitmap("/assets/weather_icons_32x32_9.bmp")
            palette = bitmap.pixel_shader
            # The existing sheet uses a black background. Keep the icon tiles opaque.
            tile = displayio.TileGrid(bitmap, pixel_shader=palette, tile_width=32,
                                      tile_height=32, x=x, y=y)
            tile.hidden = True
            self.group.append(tile)
            return tile
        except (OSError, ValueError) as exc:
            print("Weather icon unavailable:", exc)
            return None

    def draw_clock(self, feed):
        if feed.utc is not None:
            _, month, day, weekday, hour, minute = feed.local(feed.utc)
            self.set("date", "{} {}/{}".format(WEEKDAYS[weekday], month, day))
            self.set("clock", time_label(hour, minute))
            self.set("clock_status", "USB offline" if feed.offline else "",
                     GOLD if feed.offline else MUTED)
        else:
            self.set("date", "Waiting for USB")
            self.set("clock", "--:--")
            self.set("clock_status", "Clock unsynced", GOLD)

    def draw_weather(self, feed):
        weather = feed.weather
        if not weather:
            self.set("temp", "-- F")
            self.set("weather_status", "Weather unavailable")
            return
        index = len(WMO)
        for candidate, codes in enumerate(WMO):
            if weather["condition"] in codes:
                index = candidate
                break
        if self.icon:
            self.icon.hidden = index == len(WMO)
            if index < len(WMO) and self.icon[0] != index:
                self.icon[0] = index
        degree = "°" if terminalio.FONT.get_glyph(176) else " "
        self.set("temp", "{}{}F".format(round(weather["temperature"]), degree))
        self.set("condition", WEATHER[index])
        self.set("location", weather["location"])
        stale = feed.stale(weather, feed.weather_status, config.WEATHER_STALE_S)
        self.set("weather_status", "Weather stale" if stale else "")

    def draw_agenda(self, feed):
        agenda = feed.agenda
        utc = feed.utc
        stale = True
        timed = ()
        summary = None
        if not agenda:
            status = "Calendar sign-in required" if feed.agenda_status == "auth" else "Calendar unavailable"
        elif utc is None:
            status = "Calendar cached / waiting for clock"
        else:
            stale = feed.stale(agenda, feed.agenda_status, config.AGENDA_STALE_S)
            _, month, day, _, hour, minute = feed.local(agenda["fetched"])
            prefix = "Sign-in required" if feed.agenda_status == "auth" else ("Stale" if stale else "Synced")
            status = "{}  /  {}/{} {}".format(prefix, month, day, time_label(hour, minute))
            timed = [event for event in agenda["events"] if event["end"] > utc]
            summary = agenda.get("all_day")
        self.set("agenda_status", status, GOLD if stale else MUTED)
        self.set("all_day", summary["text"] if summary and summary["until"] > utc else "")
        if timed:
            event = timed[0]
            ongoing = event["start"] <= utc
            delta = (event["end"] if ongoing else event["start"]) - utc
            minutes = (delta + 59) // 60
            unit = "{}h {:02d}m".format(minutes // 60, minutes % 60) if minutes >= 60 else "{}m".format(minutes)
            self.set("focus", ("NOW / " if ongoing else "NEXT / ") + unit)
            self.set("primary", event["title"])
            self.set("primary_time", self.event_time(event))
        else:
            self.set("focus", "AGENDA")
            self.set("primary", "Reconnect to refresh" if agenda and stale
                     else ("No upcoming events" if agenda else ""))
            self.set("primary_time", "")
        for index in (1, 2):
            event = timed[index] if len(timed) > index else None
            self.set("extra_" + str(index), event["title"] if event else "")
            self.set("extra_{}_time".format(index), self.event_time(event) if event else "")

    @staticmethod
    def event_time(event):
        end_day = event["end_day"] + " " if event["end_day"] != event["day"] else ""
        return "{} {} - {}{}".format(event["day"], event["start_label"], end_day, event["end_label"])

    def draw_timers(self, timers, now):
        timer = timers.slots[timers.selected]
        context = ""
        action = None
        if timers.alerts:
            context, action = "Timer {} ringing".format(timers.alerts[0] + 1), "Dismiss"
        elif timers.clear_until is not None and diff(timers.clear_until, now) >= 0:
            context, action = "Tap to confirm", "Clear"
        elif timers.cue_until is not None and diff(timers.cue_until, now) >= 0:
            context = "Set time first"
        elif timer.state == READY:
            context, action = "Both to start", "Clear"
        elif timer.state == PAUSED:
            context, action = "Both to resume", "Clear"
        elif timer.state == RUNNING:
            context, action = "Timer {} running".format(timers.selected + 1), "Pause"
        else:
            context = "Left + / Right -"
        self.set("context", context, GOLD if timers.alerts else TEXT)
        self.set("action", action or "")
        self.action_box.hidden = action is None
        self.action = action.lower() if action else None
        for index, slot in enumerate(timers.slots):
            selected = timers.selected == index
            color_index = 2 if slot.state == RINGING else int(selected)
            if self.outlines[index].color_index != color_index:
                self.outlines[index].color_index = color_index
            suffix = str(index)
            self.set("slot" + suffix, "Timer " + str(index + 1))
            seconds = (slot.remaining(now) + 999) // 1000
            self.set("time" + suffix, "{:02d}:{:02d}".format(seconds // 60, seconds % 60))
            state = STATES[slot.state]
            self.set("state" + suffix, ">" + state if selected else state, COLORS[slot.state])

    def tap(self, point, controls, now):
        x, y = point[:2]
        if self.tiles_y <= y < self.height:
            for index, (left, right) in enumerate(self.bounds):
                if left <= x < right:
                    controls.touch("select", now, index)
                    return
        elif self.context_y <= y < self.tiles_y and self.action and self.action_x <= x < self.width:
            controls.touch(self.action, now)
