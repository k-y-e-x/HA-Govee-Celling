"""H60A4 catalog and native scene commands over Home Assistant Bluetooth."""

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from govee_ble_local import create_device, match
from govee_ble_local.devices import _fold
from govee_ble_local.devices.device import Device
from govee_ble_local.exceptions import GoveeBleError
from govee_ble_local.models import Capability
from govee_ble_local.scenes import Scene, _scene_upload_plan
from govee_ble_local.transport.connection import UploadUnit
from govee_ble_local.wire import build
from homeassistant.components import bluetooth
from homeassistant.exceptions import HomeAssistantError

SCENE_VERSIONS = frozenset({0, 2})


def load_catalog():
    entries = json.loads(Path(__file__).with_name('h60a4_scenes.json').read_text(encoding='utf-8'))
    names = Counter(entry['name'] for entry in entries)
    scenes = {}
    for entry in entries:
        name = entry['name']
        if names[name] > 1:
            name = f"{name} ({entry['code']})"
        scenes[f'Govee · {name}'] = Scene(**entry)
    return scenes


class H60A4SceneDevice(Device):
    """Use the library session with the catalog of the H60A4."""

    async def play(self, scene, brightness):
        plan = _scene_upload_plan(scene, self.profile.scene_dialect, self.scene_versions)
        if scene.param and plan is None:
            raise HomeAssistantError(f'Format de scène H60A4 non pris en charge : {scene.name}.')
        if brightness is not None:
            await self.set_brightness(max(1, round(brightness * 100 / 255)))

        # Same upload unit and activation as Device.set_scene_by_name in 1.10.0.
        # This H60A4 profile has no scene power prefix and only fixed-size A3 uploads.
        ticket = self._ticket()
        async with self._scene_lock, self._zone_power_lock(), self._read_gate:
            with self._conn.hold_heartbeat():
                await self._send_pending_unlock(ticket=ticket)
                if plan is not None:
                    interval = _fold.upload_interval(self._state.hardware_version, plan.path)
                    unit = UploadUnit(plan.pro_type, plan.comm, plan.status_at, interval)
                    await self._conn.send_unacked(lambda _size: plan.frames, before=build.CMD_MODE, unit=unit)
                await self._activate_scene(scene.code, [], ticket, diy=False)


async def play_scene(hass, name, scene, brightness=None):
    devices = {}
    for info in bluetooth.async_discovered_service_info(hass, connectable=True):
        if info.name != name:
            continue
        found = match(info.device, info.advertisement)
        if found and found.sku == 'H60A4' and found.advertisement.pact == (1, 1):
            devices[info.address] = found
    if len(devices) != 1:
        raise HomeAssistantError(f'Plafonnier Bluetooth {name} introuvable ou ambigu.')

    found = next(iter(devices.values()))
    stock = create_device(found.ble_device, found.sku, found.advertisement)
    profile = replace(
        stock.profile,
        capabilities=stock.profile.capabilities | {Capability.SCENES},
        scene_versions=SCENE_VERSIONS,
    )
    device = H60A4SceneDevice(profile, found.ble_device, found.advertisement, sku='H60A4')
    try:
        await device.play(scene, brightness)
    except GoveeBleError as error:
        raise HomeAssistantError(f'Échec de la scène {scene.name} sur {name} : {error}') from error
    finally:
        await device.stop()
