"""SwitchBot Bot over Bluetooth LE. No hub, no cloud, no account.

Protocol: https://github.com/OpenWonderLabs/SwitchBotAPI-BLE
"""

import asyncio
import zlib
from dataclasses import dataclass

from bleak import BleakClient, BleakScanner

SERVICE_DATA_UUID = "0000fd3d-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "cba20002-224d-11e6-9fb8-0002a5d5c51b"
NOTIFY_UUID = "cba20003-224d-11e6-9fb8-0002a5d5c51b"

ACTIONS = {"press": 0x00, "on": 0x01, "off": 0x02}


@dataclass
class BotInfo:
    address: str
    battery: int
    switch_mode: bool
    is_on: bool
    rssi: int


class BotError(Exception):
    """`code` is a translation key understood by the UI."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code
        self.detail = detail


def parse_advert(address, service_data, rssi):
    """BotInfo if this advertisement belongs to a Bot, else None."""
    data = (service_data or {}).get(SERVICE_DATA_UUID)
    if not data or len(data) < 3 or data[0] & 0x7F != ord("H"):
        return None
    switch_mode = bool(data[1] & 0x80)
    return BotInfo(
        address=address,
        battery=min(data[2] & 0x7F, 100),
        switch_mode=switch_mode,
        is_on=switch_mode and not data[1] & 0x40,
        rssi=rssi,
    )


def build_command(action, password=""):
    code = ACTIONS[action]
    if not password:
        return bytes([0x57, 0x01, code])
    crc = zlib.crc32(password.encode()).to_bytes(4, "big")
    return bytes([0x57, 0x11]) + crc + bytes([code])


def check_reply(reply):
    # 0x05 is what some Bot firmwares answer after a successful action
    if reply and reply[0] in (0x01, 0x05):
        return
    status = reply[0] if reply else None
    if status in (0x07, 0x09):
        raise BotError("err_password")
    if status == 0x03:
        raise BotError("err_busy")
    raise BotError("err_reply", reply.hex() if reply else "-")


async def scan(timeout=8.0):
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    bots = [parse_advert(d.address, a.service_data, a.rssi) for d, a in found.values()]
    return sorted((b for b in bots if b), key=lambda b: b.rssi, reverse=True)


async def send(address, action="press", password="", attempts=3):
    """Send one command.

    Only the *connection* is retried. Once the command has been written it is
    never repeated: on a toggle button a second press would undo the first.
    """
    command = build_command(action, password)
    client = None
    last = ""
    for attempt in range(attempts):
        try:
            device = await BleakScanner.find_device_by_address(address, timeout=10)
            if device is None:
                last = "not found"
                continue
            client = BleakClient(device, timeout=15)
            await client.connect()
            break
        except Exception as e:  # BlueZ raises many unrelated types
            last = str(e) or type(e).__name__
            client = None
            if attempt < attempts - 1:
                await asyncio.sleep(1.5)
    if client is None:
        raise BotError("err_connect", last)

    try:
        replies = asyncio.Queue()
        await client.start_notify(NOTIFY_UUID, lambda _, d: replies.put_nowait(bytes(d)))
        await client.write_gatt_char(WRITE_UUID, command, response=True)
        check_reply(await asyncio.wait_for(replies.get(), 10))
    except BotError:
        raise
    except Exception as e:
        raise BotError("err_send", str(e) or type(e).__name__) from e
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
