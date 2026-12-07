# SwitchBot Desktop

Control a **SwitchBot Bot** (the little arm that presses buttons) from your Linux
desktop, directly over Bluetooth. No hub, no cloud, no account.

![Main window and settings](docs/screenshot.png)

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/ovexro/switchbot-desktop/main/install.sh | bash
```

Run the same command again to update. Then open **SwitchBot Desktop** from the
menu, choose your Bot, and save.

## Features

- One big button, plus the same action in the tray icon's right-click menu
- Closes or minimizes to the tray; optional start at login
- Battery, signal strength and Bot mode (press or switch)
- Optional **device state**: give the IP of the device the Bot presses. If it
  answers ping only while powered on, the button reads *Turn on* / *Turn off*,
  and "turn on" never presses a device that is already on
- Optional daily schedule, confirmation before pressing, notifications
- English and Romanian

## Requirements

A Bluetooth LE adapter and a desktop with a system tray. On GNOME without a tray
you need the *AppIndicator* extension (Ubuntu ships it, Debian does not).

## Notes

- The command is never re-sent automatically after it has been written, because
  a second press would undo the first on a power button.
- Device state relies on ping. A device that stays on the network in standby
  cannot be detected this way: leave the field empty.
- Bots protected by a password are supported by the code but have not been
  tested on real hardware.
- The schedule only runs while the app is running.

## Uninstall

```bash
~/.local/share/switchbot-desktop/uninstall.sh          # keeps settings
~/.local/share/switchbot-desktop/uninstall.sh --purge  # removes settings too
```

## Development

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover tests
```

## Disclaimer

Unofficial project, not affiliated with or endorsed by SwitchBot / Wonderlabs.
Be careful with anything that heats up or moves when switched on remotely.

MIT license.
