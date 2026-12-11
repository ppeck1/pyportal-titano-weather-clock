# PyPortal Titano USB Desk Dashboard

Turn an Adafruit PyPortal Titano into a portrait desk display with a large 24-hour clock, current weather, today's Google Calendar agenda, and three independent timers. A Windows companion handles internet access and Google sign-in. The Titano receives updates over the same USB cable that powers it.

[Download the dashboard ZIP](https://github.com/ppeck1/pyportal-titano-weather-clock/releases/tag/v1.1.1) · [Get started](#1-install-the-titano-firmware) · [Set up Google Calendar](#3-connect-google-calendar) · [Button controls](#controls)

## Screenshots

Captured from the Titano's 320 × 480 display with sample events, weather, and timers.

| Home | Calendar week | Calendar month |
| --- | --- | --- |
| <img src="docs/screenshots/home.png" alt="Home with a large 24-hour clock, partly cloudy weather, and today's sample agenda" width="220"> | <img src="docs/screenshots/calendar-week.png" alt="Week view with a Monday-to-Sunday date strip and events for the selected day" width="220"> | <img src="docs/screenshots/calendar-month.png" alt="Month view with dots marking days with events and a highlight around the selected date" width="220"> |

| Selected day | Timers |
| --- | --- |
| <img src="docs/screenshots/calendar-day.png" alt="Agenda for a selected day with sample event times and titles" width="220"> | <img src="docs/screenshots/timers.png" alt="Three countdown slots showing a running timer, a paused timer, and an empty slot" width="220"> |

<details>
<summary>See the Titano in its holder</summary>

<img src="docs/screenshots/titano-holder.jpg" alt="PyPortal Titano mounted vertically in a corrugated cardboard stand with a red left button and a black right button" width="360">

The holder photo was edited to remove the original background and the live screen contents for privacy.

</details>

## What you need

- An **Adafruit PyPortal Titano** with CircuitPython 10.x. The firmware was tested on a Titano running 10.0.3. [Titano CircuitPython downloads](https://circuitpython.org/board/pyportal_titano/)
- A Windows PC with Python 3.11 or later, internet access, and a USB data cable. The board gets its updates over USB, so Wi-Fi and Ethernet settings belong to Windows.
- A Google account if you want live Calendar events. You can test with sample data first or run the live clock and weather by themselves.
- Optional physical switches. The defaults use two normally open momentary switches, each connected to GND and its own input. Left is D3 and Right is D4. The built-in touchscreen also works. [Titano pinout](https://learn.adafruit.com/adafruit-pyportal-titano/pinouts)

## 1. Install the Titano firmware

1. Connect the Titano and check `CIRCUITPY\boot_out.txt` for the board and CircuitPython version. Back up the drive to a private folder before replacing files.
2. Download and extract **PyPortal-Titano-USB-Dashboard-v1.1.1.zip** from the release assets. Copy the **contents** of its `board` folder to the root of `CIRCUITPY`. You should see these paths on the board.

   ```text
   CIRCUITPY/
   ├── boot.py
   ├── code.py
   ├── app/
   ├── assets/
   └── lib/
   ```

3. Unplug and reconnect USB. At boot, `boot.py` enables a second serial port for dashboard data alongside the CircuitPython console. Windows Device Manager lists both under **Ports (COM & LPT)**. The companion normally identifies the data port automatically. [CircuitPython USB serial](https://docs.circuitpython.org/en/10.0.3/shared-bindings/usb_cdc/)
4. To turn the board the other way in its holder, change `ROTATION` from `270` to `90` in `CIRCUITPY\app\config.py`. That file also holds switch pin order, touch calibration, and brightness settings.

<details>
<summary>Install from a source checkout</summary>

Copy the contents of `firmware/` to `CIRCUITPY`. In `CIRCUITPY\lib`, install `adafruit_display_text/`, `adafruit_bitmap_font/`, `adafruit_ticks.mpy`, and `adafruit_touchscreen.mpy` from the [Adafruit CircuitPython 10.x library bundle](https://circuitpython.org/libraries). Then reset the board and run the Windows commands below from the checkout root.

</details>

## 2. Install the Windows companion and try the demo

Open PowerShell in the extracted dashboard folder. The companion lives on the PC in that folder. Keep it in a permanent location if you plan to launch it at sign-in.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\bridge\requirements.txt
.\.venv\Scripts\python.exe -m bridge.companion --demo
```

Run `python -m venv .venv` in place of the first line if your Python installation uses `python` as its launcher. When the companion connects, Home shows a clock, sample weather, and sample events. The demo also lets you try the timer controls. Calendar browsing loads events in live mode after you authorize Google. Press **Ctrl+C** in PowerShell to stop the demo before switching to live mode. Use `--demo-stdout` to print a sample clock, agenda, and weather message on a PC without the board.

## 3. Connect Google Calendar

Use the Google account whose primary calendar you want to show. Each installation uses its own OAuth client.

1. In Google Cloud, use [Personal mode onboarding](https://console.cloud.google.com/auth/overview/personal) for a new single-account setup. Choose **Desktop app** as the client type and download its JSON file. Personal mode allows the Google account that created the application to authorize it. If you already have a Google Cloud project with an External or Internal audience, create a Desktop app client under **Google Auth Platform → Clients**. For an External project in Testing, add your Google account under **Audience → Test users**. Testing refresh tokens for Calendar usually expire after seven days. [Google's OAuth setup guide](https://support.google.com/cloud/answer/15544987) · [Google's OAuth token lifetime rules](https://developers.google.com/identity/protocols/oauth2#expiration)
2. In the **same Google Cloud project** that owns the client, open **APIs & Services → Library → Google Calendar API** and click **Enable**. [Google Calendar API in Cloud Console](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com)
3. In PowerShell, create the companion's settings directory and copy the template.

   ```powershell
   $configDir = Join-Path $env:LOCALAPPDATA 'PyPortalTitanoDashboard'
   New-Item -ItemType Directory -Force -Path $configDir | Out-Null
   if (!(Test-Path (Join-Path $configDir 'settings.json'))) {
       Copy-Item .\bridge\settings.example.json (Join-Path $configDir 'settings.json')
   }
   explorer.exe $configDir
   ```

   For an existing installation, keep your existing `settings.json`. Put the downloaded OAuth file in this folder and name it **`credentials.json`**. Enable **View → Show → File name extensions** in File Explorer if you need to check for a double `.json` extension.

4. Run the authorization command. In your browser, choose the Google account for this dashboard and grant the requested access.

   ```powershell
   .\.venv\Scripts\python.exe -m bridge.companion --authorize
   ```

   The companion requests only `https://www.googleapis.com/auth/calendar.events.readonly`. The Desktop app flow uses a temporary `127.0.0.1` callback and needs no manually entered redirect URI. Authorization creates `token.json` beside `credentials.json`. [Google Calendar scopes](https://developers.google.com/workspace/calendar/api/auth)

5. Launch live mode. Right-click the notification-area icon to see whether the Titano is connected and when Calendar last synced. Check the hidden-icons menu if Windows moves the icon there.

   ```powershell
   .\.venv\Scripts\python.exe -m bridge.companion --tray
   ```

   The primary calendar is used by default. To add a calendar you already have access to, copy its **Calendar ID** from Google Calendar under **Settings → [calendar] → Integrate calendar**, then add it to the `calendars` array in `settings.json`. Set `busy_titles` to `true` to replace event titles with **Busy**. Restart the companion after editing settings.

## 4. Set timezone and weather

Edit `%LOCALAPPDATA%\PyPortalTitanoDashboard\settings.json`. The template uses the Greenwich area as a starting example. Replace these values with your own and restart the companion.

| Setting | Example | What it changes |
| --- | --- | --- |
| `timezone` | `"Europe/London"` | Local clock, date, and event times. Use a region/city timezone identifier. |
| `latitude` | `51.4779` | Latitude sent to Open-Meteo. |
| `longitude` | `0.0` | Longitude sent to Open-Meteo. |
| `location` | `"Greenwich, UK"` | Short location label carried in the weather update. |

The companion uses [Open-Meteo](https://open-meteo.com/) for weather in °F. For personal use, this build's public weather endpoint needs no separate API key.

## 5. Start the tray companion when you sign in

1. In Windows **Task Scheduler**, choose **Create Task**. Give the task a name such as **PyPortal Titano Companion**, and under **General** choose **Run only when user is logged on** so the tray icon appears.
2. Add an **At log on** trigger for the same Windows account you used to authorize Google.
3. Add a **Start a program** action with the fields below. Replace `C:\Apps\PyPortalDashboard` with the actual extracted folder path.

   | Field | Value |
   | --- | --- |
   | Program/script | `C:\Apps\PyPortalDashboard\.venv\Scripts\pythonw.exe` |
   | Add arguments | `-m bridge.companion --tray` |
   | Start in | `C:\Apps\PyPortalDashboard` |

4. In **Settings**, choose **Do not start a new instance** and clear the task time limit if one is configured. Exit any manually started companion, then right-click the task and select **Run** to verify the tray icon. The PC must be awake to fetch live data. The board can keep timers running if USB continues supplying power.

## Controls

Press and release **Left** or **Right** to move. Press and release **both together** to select. Repeat the two-button press quickly to go back or cancel an edit. The touchscreen can open the same visible controls.

| Screen | Controls |
| --- | --- |
| Home | Left highlights **Timers**. Right highlights **Calendar**. Today's agenda shows upcoming or in-progress events. |
| Calendar | Left and Right move one date. Hold Right to switch **Week** and **Month**. Hold Left to return to today. Both opens the selected day's agenda. In a long day agenda, Left and Right move between pages. Dots on the month grid mark dates with events. |
| Timers | Left and Right move between slots. Both opens a slot's actions. In the duration editor, tap Left or Right to subtract or add one minute, or double-tap the same button for five minutes. Both starts the timer from the editor. Either button dismisses a ringing timer. |

Timers use the board's own clock and can ring while any page is open. Power loss or a firmware restart clears them.

## Troubleshooting

| Symptom | Try this |
| --- | --- |
| **Waiting for time** or tray says **Disconnected** | Use a USB data cable, confirm there are two serial ports, and close other serial tools or companion instances. If auto-detection misses the data port, run the tray command with `--port COM7`, substituting your data port. |
| **Google sign-in required** | Right-click the tray icon and choose **Reauthorize Google**. Verify the client JSON is a Desktop app client, the correct account is selected, and the Google Calendar API is enabled for the client's project. |
| OAuth **client_user_mismatch** | Use the same Google account that created the Personal mode app. Check your account in the browser's account chooser. |
| OAuth **access_denied** | With an External app in Testing, check that your account is listed as a test user and grant the Calendar events permission on the consent screen. |
| **Weather unavailable** or **stale** | Check Windows internet access and the coordinates in `settings.json`. After a reset or reconnect, the companion resends its latest weather when it identifies the board. |
| **Calendar unavailable** or no events | Check the last sync in the tray menu, the `calendars` IDs, and the configured timezone. **No events on this date** means the queried day is empty. |

## Data, source, and earlier versions

The Windows companion stores OAuth credentials, the refresh token, settings, and recent provider data under `%LOCALAPPDATA%\PyPortalTitanoDashboard`. Treat that folder as private. The board holds the received agenda in memory. The companion calls Google Calendar and Open-Meteo directly and sends compact updates through USB.

`firmware/` contains the dashboard, `bridge/` contains the Windows companion, and `tests/` exercises the USB protocol, calendar ranges, timers, and navigation without the device. Run the suite from the repository root with `.\.venv\Scripts\python.exe -m unittest discover -s tests`.

The earlier [standalone Wi-Fi weather clock](https://github.com/ppeck1/pyportal-titano-weather-clock/releases/tag/v1.0.0) remains available as a tagged release. See [LICENSE](LICENSE) for project terms and the dashboard ZIP for bundled library notices.
