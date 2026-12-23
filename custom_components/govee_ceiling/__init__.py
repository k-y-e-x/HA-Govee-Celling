"""Govee H60A4 lights and manually selected local effects."""
import asyncio
from contextlib import AsyncExitStack

from homeassistant.const import Platform
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service
import voluptuous as vol

from .engine import EFFECTS, PALETTE_EFFECT

DOMAIN = 'govee_ceiling'
BLE_NAME = 'ble_name'
PLATFORMS = [Platform.LIGHT]


async def async_setup(hass, config):
    lights = hass.data.setdefault(DOMAIN, {})

    async def synchronized(call):
        ids = sorted(set(call.data['entity_ids']))
        if len(ids) < 2 or any(e not in lights for e in ids):
            raise HomeAssistantError('Sélectionne au moins deux lampes Govee Plafonniers chargées.')
        targets = [lights[e] for e in ids]
        if len({light.host for light in targets}) != len(targets):
            raise HomeAssistantError('Les plafonniers doivent avoir des adresses distinctes.')
        async with AsyncExitStack() as stack:
            for light in targets:
                await stack.enter_async_context(light.command_lock)
            if any(not light.available for light in targets):
                raise HomeAssistantError('Au moins un plafonnier est indisponible.')
            prepared = await asyncio.gather(*(light.prepare_effect(call.context) for light in targets),
                                            return_exceptions=True)
            for result in prepared:
                if isinstance(result, BaseException):
                    raise result
            epoch = hass.loop.time() + .4
            try:
                for light in targets:
                    await light.begin_effect(call.data['effect'], epoch=epoch)
            except BaseException:
                await asyncio.gather(*(light.engine.stop() for light in targets), return_exceptions=True)
                raise

    async_register_admin_service(hass, DOMAIN, 'start_synchronized', synchronized, schema=vol.Schema({
        vol.Required('entity_ids'): cv.entity_ids,
        vol.Required('effect'): vol.In(EFFECTS),
    }))

    async def start_palette_animation(call):
        ids = sorted(set(call.data['entity_ids']))
        if not ids or any(entity_id not in lights for entity_id in ids):
            raise HomeAssistantError('Sélectionne un ou plusieurs plafonniers Govee Plafonniers chargés.')
        targets = [lights[entity_id] for entity_id in ids]
        if len({light.host for light in targets}) != len(targets):
            raise HomeAssistantError('Les plafonniers doivent avoir des adresses distinctes.')
        palette = tuple(tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
                        for color in call.data['palette_hex'])
        async with AsyncExitStack() as stack:
            for light in targets:
                await stack.enter_async_context(light.command_lock)
            if any(not light.available for light in targets):
                raise HomeAssistantError('Au moins un plafonnier est indisponible.')
            prepared = await asyncio.gather(*(light.prepare_effect(call.context) for light in targets),
                                            return_exceptions=True)
            for result in prepared:
                if isinstance(result, BaseException):
                    raise result
            epoch = hass.loop.time() + .4
            try:
                for light in targets:
                    await light.begin_effect(PALETTE_EFFECT, epoch=epoch,
                        brightness=call.data['brightness'], palette=palette)
            except BaseException:
                await asyncio.gather(*(light.engine.stop() for light in targets), return_exceptions=True)
                raise

    async_register_admin_service(hass, DOMAIN, 'start_palette_animation', start_palette_animation,
        schema=vol.Schema({
            vol.Required('entity_ids'): cv.entity_ids,
            vol.Required('palette_hex'): vol.All(
                [vol.Match(r'^#[0-9A-Fa-f]{6}$')], vol.Length(min=2, max=5)),
            vol.Optional('brightness', default=255): vol.All(vol.Coerce(int), vol.Range(min=1, max=255)),
        }))
    return True


async def async_setup_entry(hass, entry):
    entry.async_on_unload(entry.add_update_listener(_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _reload_entry(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
