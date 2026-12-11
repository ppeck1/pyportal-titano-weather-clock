"""Calendar and weather adapters. All authorization stays on the Windows PC."""
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from firmware.app.config import PROTOCOL
from firmware.app.feed import time_label

UTC = timezone.utc
SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
TIMEOUT = (4, 8)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class AuthorizationRequired(Exception):
    pass


def frame(kind, **fields):
    return {"v": PROTOCOL, "type": kind, **fields}


def clock_frame(now, zone):
    local = now.astimezone(zone)
    return frame("clock", utc=int(now.timestamp()), offset=int(local.utcoffset().total_seconds()),
                 date=day_label(local.date()), time=time_label(local.hour, local.minute))


def day_label(day):
    return f"{WEEKDAYS[day.weekday()]} {day.month}/{day.day}"


def short_text(value, limit):
    value = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
    return value[:limit] or "Untitled"


def timed_event(start, end, title, zone):
    first = start.astimezone(zone)
    last = end.astimezone(zone)
    return {
        "start": int(start.timestamp()), "end": int(end.timestamp()),
        "day": day_label(first.date()), "end_day": day_label(last.date()),
        "start_label": time_label(first.hour, first.minute),
        "end_label": time_label(last.hour, last.minute),
        "title": short_text(title, 72),
    }


def parse_timed(value, zone):
    instant = datetime.fromisoformat(value["dateTime"])
    if instant.tzinfo is None:
        from zoneinfo import ZoneInfo
        if not value.get("timeZone"):
            raise ValueError("Calendar event has no UTC offset or time zone")
        instant = instant.replace(tzinfo=ZoneInfo(value["timeZone"]))
    return instant.astimezone(zone)


def normalize_events(items, now, zone, hide_titles):
    """Normalize and order by instant. Keep all-day dates in their calendar domain."""
    timed, all_day = [], []
    today = now.astimezone(zone).date()
    horizon = now + timedelta(days=7)
    occurrences = set()
    for calendar, event in items:
        if event.get("status") == "cancelled":
            continue
        start, end = event["start"], event["end"]
        occurrence = (calendar, event["id"], start.get("dateTime", start.get("date")))
        if occurrence in occurrences:
            continue
        occurrences.add(occurrence)
        title = "Busy" if hide_titles else (event.get("summary") or "Untitled")
        if "date" in start:
            first_day, end_day = date.fromisoformat(start["date"]), date.fromisoformat(end["date"])
            if first_day < end_day and end_day > today:
                all_day.append({"first": first_day.isoformat(), "end": end_day.isoformat(),
                                "title": short_text(title, 61)})
        else:
            begins = parse_timed(start, UTC)
            finishes = parse_timed(end, UTC)
            if begins < finishes and begins < horizon and finishes > now:
                timed.append(timed_event(begins, finishes, title, zone))
    timed.sort(key=lambda event: (event["start"], event["end"], event["title"]))
    all_day.sort(key=lambda event: (event["first"], event["end"], event["title"]))
    return {"fetched": int(now.timestamp()), "through": int(horizon.timestamp()),
            "events": timed, "all_day": all_day}


def agenda_frame(snapshot, now, zone):
    today = now.astimezone(zone).date()
    day = today.isoformat()
    utc = int(now.timestamp())
    events = [event for event in snapshot["events"] if event["end"] > utc][:3]
    today_items = [event["title"] for event in snapshot["all_day"] if event["first"] <= day < event["end"]]
    summary = None
    if today_items:
        text = "All day / " + (today_items[0] if len(today_items) == 1 else f"{len(today_items)} events")
        tomorrow = datetime.combine(today + timedelta(days=1), time.min, zone)
        summary = {"text": text, "until": int(tomorrow.timestamp())}
    return frame("agenda", status="ok", fetched=snapshot["fetched"], through=snapshot["through"],
                 events=events, all_day=summary)


def write_private(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(data, encoding="utf-8")
    temporary.replace(path)


def authorize(directory: Path):
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(directory / "credentials.json"), [SCOPE])
    credentials = flow.run_local_server(host="127.0.0.1", port=0, timeout_seconds=180,
                                        authorization_prompt_message="", prompt="consent")
    if not credentials.has_scopes([SCOPE]):
        raise AuthorizationRequired("Calendar read-only access must be granted")
    write_private(directory / "token.json", credentials.to_json())


class Calendar:
    def __init__(self, directory, settings, zone):
        self.directory = directory
        self.calendars = settings["calendars"]
        self.hide_titles = settings["busy_titles"]
        self.zone = zone

    def events(self, start, end):
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.credentials import Credentials

        def refresh_request(request, *args, **kwargs):
            kwargs["timeout"] = TIMEOUT
            return request(*args, **kwargs)

        from google.auth.transport.requests import Request
        token = self.directory / "token.json"
        try:
            credentials = Credentials.from_authorized_user_file(str(token), [SCOPE])
        except (OSError, ValueError) as exc:
            raise AuthorizationRequired from exc
        if not credentials.has_scopes([SCOPE]):
            raise AuthorizationRequired
        results = []
        try:
            request = Request()
            with AuthorizedSession(credentials, auth_request=lambda *a, **kw: refresh_request(request, *a, **kw)) as session:
                for calendar in self.calendars:
                    url = "https://www.googleapis.com/calendar/v3/calendars/" + quote(calendar, safe="") + "/events"
                    params = {"timeMin": start.isoformat(timespec="seconds"),
                              "timeMax": end.isoformat(timespec="seconds"),
                              "timeZone": self.zone.key, "singleEvents": "true", "orderBy": "startTime",
                              "showDeleted": "false", "maxResults": 250,
                              "fields": "nextPageToken,items(id,status,summary,start,end)"}
                    while True:
                        response = session.get(url, params=params, timeout=TIMEOUT)
                        if response.status_code == 401:
                            raise AuthorizationRequired
                        if response.status_code == 403:
                            errors = response.json().get("error", {}).get("errors") or [{}]
                            if errors[0].get("reason") in ("forbidden", "insufficientPermissions", "accessNotConfigured"):
                                raise AuthorizationRequired
                        response.raise_for_status()
                        data = response.json()
                        results.extend((calendar, event) for event in data.get("items", []))
                        page = data.get("nextPageToken")
                        if not page:
                            break
                        params["pageToken"] = page
        except RefreshError as exc:
            if exc.retryable:
                raise
            raise AuthorizationRequired from exc
        write_private(token, credentials.to_json())
        return results

    def __call__(self):
        now = datetime.now(UTC)
        return normalize_events(self.events(now, now + timedelta(days=7)), now, self.zone, self.hide_titles)


def weather(settings):
    import requests

    response = requests.get("https://api.open-meteo.com/v1/forecast", timeout=TIMEOUT, params={
        "latitude": settings["latitude"], "longitude": settings["longitude"],
        "current": "temperature_2m,weather_code", "temperature_unit": "fahrenheit",
    })
    response.raise_for_status()
    current = response.json()["current"]
    return frame("weather", status="ok", fetched=int(datetime.now(UTC).timestamp()),
                 temperature=float(current["temperature_2m"]), condition=int(current["weather_code"]),
                 location=short_text(settings["location"], 24))


def demo_frames(now, zone):
    examples = [(-10, 15, "Synthetic planning session"), (30, 70, "Design review"),
                (1440, 1480, "Tomorrow's long example title for checking title truncation")]
    events = [timed_event(now + timedelta(minutes=begin), now + timedelta(minutes=end), title, zone)
              for begin, end, title in examples]
    local_day = now.astimezone(zone).date()
    snapshot = {"fetched": int(now.timestamp()), "through": int(now.timestamp()) + 604800,
                "events": events, "all_day": [{"first": local_day.isoformat(),
                "end": (local_day + timedelta(days=1)).isoformat(), "title": "Demo data"}]}
    return (clock_frame(now, zone), agenda_frame(snapshot, now, zone),
            frame("weather", status="ok", fetched=snapshot["fetched"], temperature=48,
                  condition=2, location="Example City"))
