"""Native HA light with Govee Lights Local backing and a LAN effect stream."""
import asyncio
from functools import partial

from homeassistant.components.light import (
    ATTR_BRIGHTNESS, ATTR_COLOR_MODE, ATTR_COLOR_TEMP_KELVIN, ATTR_EFFECT, ATTR_RGB_COLOR,
    ColorMode, EFFECT_OFF, LightEntity, LightEntityFeature,
)
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_ON, STATE_OFF
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.color import color_temperature_to_rgb

from . import BLE_NAME, DOMAIN
from .engine import DEFAULT_PANEL, EFFECTS, Engine, send_udp
from .native import load_catalog, play_scene


async def async_setup_entry(hass, entry, async_add_entities):
    ble_name = entry.options.get(BLE_NAME)
    scenes = await hass.async_add_executor_job(load_catalog) if ble_name else {}
    async_add_entities([CeilingLight(hass, entry.unique_id or entry.entry_id, entry.title,
                                    entry.data['host'], entry.data['backing'],
                                    ble_name=ble_name, scenes=scenes)])


class CeilingLight(LightEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, hass, identity, name, host, backing, *, ble_name=None, scenes=None):
        self.hass = hass
        self.host = host
        self.backing = backing
        self._ble_name = ble_name
        self._scenes = scenes or {}
        self._native_effect = None
        self._attr_effect_list = [*EFFECTS, *self._scenes]
        self.command_lock = asyncio.Lock()
        self._closed = False
        self._fixed_panel_rgb = DEFAULT_PANEL
        self._attr_unique_id = identity
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, identity)}, name=name,
                                            manufacturer='Govee', model='H60A4')
        self.engine = Engine(partial(send_udp, host), self._write,
                             spawn=lambda coro: hass.async_create_background_task(coro, f'{DOMAIN} effect {identity}'))

    @callback
    def _write(self):
        if not self._closed:
            self.async_write_ha_state()

    async def async_added_to_hass(self):
        self._closed = False
        self.hass.data[DOMAIN][self.entity_id] = self
        self.async_on_remove(async_track_state_change_event(self.hass, self.backing, self._backing_changed))
        self.async_on_remove(self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._shutdown))

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        lights = self.hass.data[DOMAIN]
        lights.pop(old_entity_id, None)
        lights[self.entity_id] = self

    async def _shutdown(self, _event):
        self._closed = True
        async with self.command_lock:
            await self.engine.stop()

    async def async_will_remove_from_hass(self):
        self.hass.data[DOMAIN].pop(self.entity_id, None)
        await self._shutdown(None)

    @callback
    def _backing_changed(self, event):
        new = event.data['new_state']
        if (not new or new.state != STATE_ON) and self.effect != EFFECT_OFF:
            self.hass.async_create_task(self._stop_if_backing_off())
        self._write()

    async def _stop_if_backing_off(self):
        async with self.command_lock:
            if not self.hass.states.is_state(self.backing, STATE_ON):
                await self.engine.stop()
                self._set_native_effect(None)

    def _set_native_effect(self, effect):
        if self._native_effect != effect:
            self._native_effect = effect
            self._write()

    def _attribute(self, key, default=None):
        state = self.hass.states.get(self.backing)
        return state.attributes.get(key, default) if state else default

    @property
    def available(self):
        state = self.hass.states.get(self.backing)
        return not self._closed and state is not None and state.state in (STATE_ON, STATE_OFF)

    @property
    def is_on(self):
        return self.effect != EFFECT_OFF or self.hass.states.is_state(self.backing, STATE_ON)

    @property
    def effect(self):
        return self.engine.effect or self._native_effect or EFFECT_OFF

    @property
    def assumed_state(self):
        return self.effect != EFFECT_OFF

    @property
    def color_mode(self):
        return ColorMode.RGB if self.effect != EFFECT_OFF else self._attribute(ATTR_COLOR_MODE) or ColorMode.RGB

    @property
    def brightness(self):
        return self.engine.brightness if self.engine.effect else self._attribute(ATTR_BRIGHTNESS)

    @property
    def rgb_color(self):
        return None if self.effect != EFFECT_OFF else self._attribute(ATTR_RGB_COLOR)

    @property
    def color_temp_kelvin(self):
        return self._attribute(ATTR_COLOR_TEMP_KELVIN)

    @property
    def min_color_temp_kelvin(self):
        return self._attribute('min_color_temp_kelvin', 2000)

    @property
    def max_color_temp_kelvin(self):
        return self._attribute('max_color_temp_kelvin', 9000)

    async def _normal(self, service, context, **data):
        await self.hass.services.async_call('light', service, {'entity_id': self.backing, **data},
                                            blocking=True, context=context)

    async def prepare_effect(self, context):
        if not self.available:
            raise HomeAssistantError('Plafonnier Govee Lights Local indisponible.')
        if not self.hass.states.is_state(self.backing, STATE_ON):
            await self._normal('turn_on', context)

    async def begin_effect(self, effect, *, epoch=None, brightness=None, palette=None):
        if not self.engine.effect:
            # Snapshot before streaming; the backing status can change during an effect.
            rgb = self._attribute(ATTR_RGB_COLOR)
            kelvin = self._attribute(ATTR_COLOR_TEMP_KELVIN)
            if self._attribute(ATTR_COLOR_MODE) == ColorMode.COLOR_TEMP and kelvin:
                rgb = color_temperature_to_rgb(kelvin)
            self._fixed_panel_rgb = tuple(round(channel) for channel in rgb) if rgb is not None else DEFAULT_PANEL
        if brightness is None:
            brightness = self.brightness or 255
        self.engine.brightness = brightness
        await self.engine.start(effect, epoch=epoch, fixed_panel=self._fixed_panel_rgb, palette=palette)
        self._set_native_effect(None)

    async def async_turn_on(self, **kwargs):
        async with self.command_lock:
            effect = kwargs.get(ATTR_EFFECT)
            if effect in EFFECTS:
                await self.prepare_effect(self._context)
                await self.begin_effect(effect, brightness=kwargs.get(ATTR_BRIGHTNESS))
                return
            if effect in self._scenes:
                await self.prepare_effect(self._context)
                await self.engine.stop()
                await play_scene(self.hass, self._ble_name, self._scenes[effect], kwargs.get(ATTR_BRIGHTNESS))
                self._set_native_effect(effect)
                return
            if effect not in (None, EFFECT_OFF):
                raise HomeAssistantError('Effet Govee inconnu.')
            data = {k: kwargs[k] for k in (ATTR_RGB_COLOR, ATTR_COLOR_TEMP_KELVIN, ATTR_BRIGHTNESS) if k in kwargs}
            color_change = ATTR_RGB_COLOR in data or ATTR_COLOR_TEMP_KELVIN in data
            if self.engine.effect and not color_change and effect is None:
                if ATTR_BRIGHTNESS in data:
                    self.engine.brightness = data[ATTR_BRIGHTNESS]
                    self._write()
                return
            if self._native_effect and not color_change and effect is None:
                if ATTR_BRIGHTNESS in data:
                    await self._normal('turn_on', self._context, **data)
                return
            if self.effect != EFFECT_OFF and effect == EFFECT_OFF and not color_change:
                # Explicit user request to return to regular mode, not a timed restore.
                key = ATTR_COLOR_TEMP_KELVIN if self._attribute(ATTR_COLOR_MODE) == ColorMode.COLOR_TEMP else ATTR_RGB_COLOR
                value = self._attribute(key)
                if value is not None:
                    data[key] = value
                elif self._native_effect:
                    data[ATTR_RGB_COLOR] = DEFAULT_PANEL
            await self.engine.stop()
            await self._normal('turn_on', self._context, **data)
            self._set_native_effect(None)

    async def async_turn_off(self, **kwargs):
        async with self.command_lock:
            await self.engine.stop()
            await self._normal('turn_off', self._context)
            self._set_native_effect(None)
