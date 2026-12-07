"""Settings, translations, reachability, autostart and schedule. No GUI here."""

import json
import locale
import os
import subprocess
import sys

APP_ID = "switchbot-desktop"
APP_NAME = "SwitchBot Desktop"
APP_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "address": "",
    "password": "",
    "host": "",
    "language": "auto",
    "confirm": False,
    "close_to_tray": True,
    "notifications": True,
    "schedule_on": False,
    "schedule_time": "07:00",
    "schedule_days": [0, 1, 2, 3, 4],
}


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def settings_path():
    return os.path.join(config_home(), APP_ID, "settings.json")


def load_settings():
    settings = dict(DEFAULTS)
    try:
        with open(settings_path()) as f:
            stored = json.load(f)
        for key, default in DEFAULTS.items():
            if isinstance(stored.get(key), type(default)):
                settings[key] = stored[key]
    except (OSError, ValueError, AttributeError):
        pass
    return settings


def save_settings(settings):
    path = settings_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    # 0600: the file may hold the Bot password
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(settings, f, indent=2)
    os.replace(tmp, path)


def is_reachable(host):
    """True/False from ping, None when no usable host is configured."""
    host = (host or "").strip()
    if not host or host.startswith("-"):
        return None
    try:
        return subprocess.run(
            ["ping", "-c", "2", "-i", "0.3", "-W", "1", host],
            capture_output=True, timeout=8,
        ).returncode == 0
    except subprocess.TimeoutExpired:
        return False
    except OSError:
        return None


def autostart_path():
    return os.path.join(config_home(), "autostart", APP_ID + ".desktop")


def autostart_enabled():
    return os.path.exists(autostart_path())


def set_autostart(on):
    path = autostart_path()
    if not on:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    command = " ".join(f'"{p}"' for p in (sys.executable, os.path.join(APP_DIR, "app.py")))
    with open(path, "w") as f:
        f.write(
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            f"Exec={command} --minimized\n"
            f"Icon={os.path.join(APP_DIR, 'icon.svg')}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )


def schedule_due(settings, now, last_run):
    """True once, during the scheduled minute of a selected weekday."""
    return (
        settings["schedule_on"]
        and now.weekday() in settings["schedule_days"]
        and now.strftime("%H:%M") == settings["schedule_time"]
        and last_run != now.date()
    )


STRINGS = {
    "en": {
        "press": "Press", "turn_on": "Turn on", "turn_off": "Turn off",
        "working": "Working…", "no_bot": "No Bot selected", "choose_bot": "Choose a Bot",
        "state_on": "Device is on", "state_off": "Device is off", "ready": "Ready",
        "searching": "Looking for the Bot…", "out_of_range": "Bot not in range",
        "battery": "Battery", "signal": "Signal", "mode": "Mode",
        "mode_press": "Press", "mode_switch": "Switch",
        "sent": "Done", "turned_on": "Turned on", "turned_off": "Turned off",
        "already_on": "It was already on", "already_off": "It was already off",
        "no_response": "Pressed, but the device did not change state",
        "err_connect": "Could not connect to the Bot",
        "err_send": "Connection lost. Check the device before trying again",
        "err_password": "Wrong or missing Bot password",
        "err_busy": "The Bot is busy", "err_reply": "The Bot refused the command",
        "err_scan": "Bluetooth is not available",
        "settings": "Settings", "back": "Back", "bot": "Bot", "scan": "Search",
        "scanning": "Searching…", "none_found": "No Bot found",
        "password": "Bot password (only if you set one)",
        "host": "Device IP or hostname (optional)",
        "host_hint": "If the device is on the network only while powered, the app "
                     "knows whether it is on and never toggles it the wrong way.",
        "language": "Language", "auto": "Automatic",
        "confirm_opt": "Ask before pressing", "close_opt": "Close to tray",
        "notify_opt": "Notifications", "autostart_opt": "Start at login",
        "schedule_opt": "Turn on automatically",
        "schedule_hint": "Works while the app is running.",
        "days": "Mo Tu We Th Fr Sa Su", "save": "Save",
        "confirm_q": "Press the button now?", "show": "Show window", "quit": "Quit",
        "still_running": "Still running in the tray.",
    },
    "ro": {
        "press": "Apasă", "turn_on": "Pornește", "turn_off": "Oprește",
        "working": "Lucrez…", "no_bot": "Niciun Bot ales", "choose_bot": "Alege un Bot",
        "state_on": "Aparatul e pornit", "state_off": "Aparatul e oprit", "ready": "Gata",
        "searching": "Caut Bot-ul…", "out_of_range": "Bot-ul nu e în rază",
        "battery": "Baterie", "signal": "Semnal", "mode": "Mod",
        "mode_press": "Apăsare", "mode_switch": "Comutator",
        "sent": "Făcut", "turned_on": "A pornit", "turned_off": "S-a oprit",
        "already_on": "Era deja pornit", "already_off": "Era deja oprit",
        "no_response": "Am apăsat, dar aparatul nu și-a schimbat starea",
        "err_connect": "Nu m-am putut conecta la Bot",
        "err_send": "Conexiune pierdută. Verifică aparatul înainte să reîncerci",
        "err_password": "Parola Bot-ului lipsește sau e greșită",
        "err_busy": "Bot-ul e ocupat", "err_reply": "Bot-ul a refuzat comanda",
        "err_scan": "Bluetooth nu e disponibil",
        "settings": "Setări", "back": "Înapoi", "bot": "Bot", "scan": "Caută",
        "scanning": "Caut…", "none_found": "Niciun Bot găsit",
        "password": "Parola Bot-ului (doar dacă ai pus una)",
        "host": "IP sau nume al aparatului (opțional)",
        "host_hint": "Dacă aparatul apare în rețea doar când e alimentat, aplicația "
                     "știe dacă e pornit și nu îl comută invers.",
        "language": "Limbă", "auto": "Automat",
        "confirm_opt": "Cere confirmare la apăsare", "close_opt": "Închide în tray",
        "notify_opt": "Notificări", "autostart_opt": "Pornește la autentificare",
        "schedule_opt": "Pornește automat",
        "schedule_hint": "Funcționează cât timp aplicația rulează.",
        "days": "Lu Ma Mi Jo Vi Sâ Du", "save": "Salvează",
        "confirm_q": "Apăs butonul acum?", "show": "Arată fereastra", "quit": "Ieșire",
        "still_running": "Rulează în continuare în tray.",
    },
}


def translator(language="auto"):
    if language not in STRINGS:
        env = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG")
        language = (env or locale.getlocale()[0] or "en")[:2]
    table = STRINGS.get(language, STRINGS["en"])
    return table.__getitem__
