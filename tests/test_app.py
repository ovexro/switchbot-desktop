"""No hardware needed: QT_QPA_PLATFORM=offscreen python -m unittest discover tests"""

import asyncio
import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app  # noqa: E402
import bot_ble  # noqa: E402
import core  # noqa: E402
from PyQt5.QtGui import QIcon  # noqa: E402

qt = app.QApplication.instance() or app.QApplication([])


class Protocol(unittest.TestCase):
    def test_advert(self):
        info = bot_ble.parse_advert("AA", {bot_ble.SERVICE_DATA_UUID: b"H\x00\x64\x00"}, -50)
        self.assertEqual((info.battery, info.switch_mode, info.is_on), (100, False, False))
        info = bot_ble.parse_advert("AA", {bot_ble.SERVICE_DATA_UUID: b"H\x80\x32"}, -50)
        self.assertEqual((info.battery, info.switch_mode, info.is_on), (50, True, True))
        self.assertIsNone(bot_ble.parse_advert("AA", {bot_ble.SERVICE_DATA_UUID: b"T\x00\x64"}, 0))
        self.assertIsNone(bot_ble.parse_advert("AA", {}, 0))

    def test_commands(self):
        self.assertEqual(bot_ble.build_command("press").hex(), "570100")
        self.assertEqual(bot_ble.build_command("off").hex(), "570102")
        self.assertEqual(bot_ble.build_command("press", "123456789").hex(), "5711cbf4392600")

    def test_replies(self):
        bot_ble.check_reply(b"\x01\xff\x00")
        with self.assertRaises(bot_ble.BotError):
            bot_ble.check_reply(b"\x07")
        with self.assertRaises(bot_ble.BotError):
            bot_ble.check_reply(b"")

    def test_command_is_never_written_twice(self):
        client = mock.AsyncMock()
        client.write_gatt_char.side_effect = OSError("link lost")
        with mock.patch.object(bot_ble.BleakScanner, "find_device_by_address",
                               mock.AsyncMock(return_value=object())), \
             mock.patch.object(bot_ble, "BleakClient", return_value=client):
            with self.assertRaises(bot_ble.BotError):
                asyncio.run(bot_ble.send("AA"))
        self.assertEqual(client.write_gatt_char.await_count, 1)


class Core(unittest.TestCase):
    def test_settings_are_private(self):
        core.save_settings(dict(core.DEFAULTS, password="x"))
        self.assertEqual(os.stat(core.settings_path()).st_mode & 0o777, 0o600)
        self.assertEqual(core.load_settings()["password"], "x")

    def test_host(self):
        self.assertIsNone(core.is_reachable(""))
        self.assertIsNone(core.is_reachable("-f"))

    def test_autostart(self):
        core.set_autostart(True)
        with open(core.autostart_path()) as f:
            self.assertIn("--minimized", f.read())
        core.set_autostart(False)
        self.assertFalse(core.autostart_enabled())

    def test_schedule(self):
        s = dict(core.DEFAULTS, schedule_on=True)
        monday = datetime.datetime(2026, 12, 7, 7, 0)
        self.assertTrue(core.schedule_due(s, monday, None))
        self.assertFalse(core.schedule_due(s, monday, monday.date()))
        self.assertFalse(core.schedule_due(s, monday + datetime.timedelta(days=5), None))

    def test_translations_complete(self):
        self.assertEqual(set(core.STRINGS["en"]), set(core.STRINGS["ro"]))


class Gui(unittest.TestCase):
    def setUp(self):
        core.save_settings(dict(core.DEFAULTS, address="AA", host="h", language="en"))
        with mock.patch.object(app.Window, "check_bot"), mock.patch.object(app.Window, "check_host"):
            self.window = app.Window(QIcon())

    def perform(self, intent, states):
        async def go():
            with mock.patch.object(core, "is_reachable", side_effect=states), \
                 mock.patch.object(bot_ble, "send", mock.AsyncMock()) as send, \
                 mock.patch.object(app.asyncio, "sleep", mock.AsyncMock()):
                result = await self.window.perform(self.window.settings, intent, False)
            return result, send.await_count

        return asyncio.run(go())

    def test_turn_on_when_already_on_does_not_press(self):
        self.assertEqual(self.perform("on", [True]), (("already_on", True), 0))

    def test_turn_on(self):
        self.assertEqual(self.perform("on", [False, True]), (("turned_on", True), 1))

    def test_no_response(self):
        self.assertEqual(self.perform("on", [False] * 31), (("no_response", False), 1))

    def test_button_label_follows_state(self):
        self.window.host_state = True
        self.window.refresh()
        self.assertEqual(self.window.act_press.text(), "Turn off")

    def test_language_change_rebuilds_ui(self):
        self.window.open_settings()
        self.window.language_box.setCurrentIndex(self.window.language_box.findData("ro"))
        with mock.patch.object(app.Window, "check_bot"), mock.patch.object(app.Window, "check_host"):
            self.window.save()
        self.assertEqual(self.window.act_press.text(), "Apasă")


if __name__ == "__main__":
    unittest.main()
