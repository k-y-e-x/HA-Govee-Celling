"""Exercise the platform against real HA Core, with simulated backing lights and transport."""
import asyncio
import base64
import json
import logging
import tempfile
import unittest
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.components.light import LightEntityFeature
from homeassistant.config_entries import ConfigEntries
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import EntityPlatform
from homeassistant.util.color import color_temperature_to_rgb
from custom_components.govee_ceiling import async_setup, EFFECTS
from custom_components.govee_ceiling.engine import ENABLE, DISABLE
from custom_components.govee_ceiling.light import CeilingLight
from custom_components.govee_ceiling.config_flow import private_host


class HAPlatform(unittest.IsolatedAsyncioTestCase):
    async def test_palette_service_starts_a_single_light_with_supplied_colors(self):
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            await async_setup(hass, {})
            frames = asyncio.Queue()

            async def command(call):
                hass.states.async_set(call.data['entity_id'], 'on',
                    {'color_mode': 'rgb', 'rgb_color': (40, 50, 60), 'brightness': 180})

            async def udp(_host, payload):
                if payload not in (ENABLE, DISABLE):
                    frames.put_nowait(base64.b64decode(json.loads(payload)['msg']['data']['pt']))

            hass.services.async_register('light', 'turn_on', command)
            hass.services.async_register('light', 'turn_off', command)
            hass.states.async_set('light.source', 'on',
                {'color_mode': 'rgb', 'rgb_color': (40, 50, 60), 'brightness': 180})
            with patch('custom_components.govee_ceiling.light.send_udp', udp):
                light = CeilingLight(hass, 'palette-test', 'Palette test', '192.168.10.31', 'light.source')
                light.entity_id = 'light.palette_test'
                light.async_write_ha_state = lambda: None
                await light.async_added_to_hass()
                try:
                    await hass.services.async_call('govee_ceiling', 'start_palette_animation', {
                        'entity_ids': [light.entity_id],
                        'palette_hex': ['#F0140A', '#0FDC1E', '#191EE6'],
                        'brightness': 128,
                    }, blocking=True)
                    frame = await asyncio.wait_for(frames.get(), 2)
                    self.assertEqual(light.effect, 'Anneau palette · Pochette')
                    self.assertEqual(tuple(frame[6:9]), (120, 10, 5))
                    self.assertEqual(tuple(frame[63:66]), (20, 25, 30))
                finally:
                    await light.async_will_remove_from_hass()
            await hass.async_stop(force=True)

    async def test_registry_rename_keeps_light_available_and_rekeys_sync_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            try:
                await async_setup(hass, {})
                hass.config_entries = ConfigEntries(hass, {})
                await hass.config_entries.async_initialize()
                dr.async_setup(hass)
                await dr.async_load(hass, load_empty=True)
                await er.async_load(hass, load_empty=True)
                hass.states.async_set('light.source', 'on', {'color_mode': 'rgb', 'rgb_color': (0, 0, 255)})
                light = CeilingLight(hass, 'test', 'Test', '192.168.10.31', 'light.source')
                # This test platform has no config entry to attach a device to.
                light._attr_device_info = None
                platform = EntityPlatform(hass=hass, logger=logging.getLogger(__name__), domain='light',
                    platform_name='govee_ceiling', platform=None, scan_interval=timedelta(seconds=30),
                    entity_namespace=None)
                await platform.async_add_entities([light])
                registry = er.async_get(hass)
                original, renamed = light.entity_id, 'light.renamed_ceiling'
                self.assertEqual(hass.states.get(original).state, 'on')
                registry.async_update_entity(original, new_entity_id=renamed)
                await hass.async_block_till_done()
                self.assertEqual(hass.states.get(renamed).state, 'on')
                self.assertNotIn(original, hass.data['govee_ceiling'])
                self.assertIs(hass.data['govee_ceiling'][renamed], light)
                hass.states.async_set('light.source', 'off')
                await hass.async_block_till_done()
                self.assertEqual(hass.states.get(renamed).state, 'off')
            finally:
                await hass.async_stop(force=True)

    async def test_fixed_panel_keeps_each_lights_normal_color(self):
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            await async_setup(hass, {})
            frames = {}

            async def udp(host, payload):
                if payload not in (ENABLE, DISABLE):
                    frames[host].put_nowait(base64.b64decode(json.loads(payload)['msg']['data']['pt']))

            cases = [
                ({'color_mode': 'rgb', 'rgb_color': (20, 100, 240)}, (20, 100, 240)),
                ({'color_mode': 'color_temp', 'color_temp_kelvin': 2700},
                 tuple(round(c) for c in color_temperature_to_rgb(2700))),
            ]
            async with AsyncExitStack() as stack:
                entities = []
                for i, (attrs, _) in enumerate(cases):
                    source = f'light.source_{i}'
                    host = f'192.168.10.{31+i}'
                    frames[host] = asyncio.Queue()
                    hass.states.async_set(source, 'on', {**attrs, 'brightness': 255})
                    with patch('custom_components.govee_ceiling.light.send_udp', udp):
                        light = CeilingLight(hass, str(i), f'Test {i}', host, source)
                    light.entity_id = f'light.ceiling_{i}'
                    light.async_write_ha_state = lambda: None
                    await light.async_added_to_hass()
                    stack.push_async_callback(light.async_will_remove_from_hass)
                    entities.append(light)

                # The backing integration can report a different color during an effect.
                await entities[0].async_turn_on(effect=EFFECTS[1])
                hass.states.async_set(entities[0].backing, 'on',
                                      {'color_mode': 'rgb', 'rgb_color': (255, 0, 0), 'brightness': 255})
                await hass.services.async_call('govee_ceiling', 'start_synchronized',
                    {'entity_ids': [light.entity_id for light in entities], 'effect': EFFECTS[0]}, blocking=True)
                for _ in range(3):
                    received = await asyncio.wait_for(asyncio.gather(
                        *(frames[light.host].get() for light in entities)), 2)
                    self.assertEqual([tuple(frame[-4:-1]) for frame in received], [rgb for _, rgb in cases])
            await hass.async_stop(force=True)

    async def test_native_light_and_sync(self):
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            writes, packets = [], []
            async def command(call):
                writes.append((call.service, dict(call.data)))
                entity = call.data['entity_id']
                hass.states.async_set(entity, 'on' if call.service == 'turn_on' else 'off',
                    {'color_mode':'rgb','rgb_color':call.data.get('rgb_color',(0,0,255)), 'brightness':128})
            async def udp(host,payload): packets.append((host,payload))
            for name in ('turn_on','turn_off'):
                hass.services.async_register('light',name,command)
            await async_setup(hass,{})
            entities=[]
            with patch('custom_components.govee_ceiling.light.send_udp',udp):
                async with AsyncExitStack() as stack:
                    for i in range(2):
                        source=f'light.source_{i}'
                        hass.states.async_set(source,'on',{'color_mode':'rgb','rgb_color':(0,0,255),'brightness':128})
                        light=CeilingLight(hass,str(i),f'Test {i}',f'192.168.10.{31+i}',source)
                        light.entity_id=f'light.ceiling_{i}'
                        # Keep HA state writes inside an isolated HA state machine.
                        light.async_write_ha_state=lambda: None
                        await light.async_added_to_hass()
                        stack.push_async_callback(light.async_will_remove_from_hass)
                        entities.append(light)
                    a,b=entities
                    self.assertTrue(a.supported_features & LightEntityFeature.EFFECT)
                    self.assertEqual(a.effect_list,list(EFFECTS))
                    await hass.services.async_call('govee_ceiling','start_synchronized',
                        {'entity_ids':[a.entity_id,b.entity_id], 'effect':EFFECTS[1]},blocking=True)
                    await asyncio.sleep(.46)
                    self.assertEqual(a.effect,b.effect)
                    self.assertGreaterEqual(len(packets),4)
                    self.assertEqual(packets[2][1],packets[3][1])
                    await a.async_turn_on(rgb_color=(255,0,0))
                    self.assertEqual(writes[-1],('turn_on',{'entity_id':'light.source_0','rgb_color':(255,0,0)}))
                    self.assertEqual(b.effect,EFFECTS[1])
                    await b.async_turn_off()
                    self.assertEqual(writes[-1],('turn_off',{'entity_id':'light.source_1'}))
                    self.assertEqual(b.effect,'off')
            await hass.async_stop(force=True)

    def test_only_private_hosts(self):
        self.assertEqual(private_host('192.168.10.31'),'192.168.10.31')
        for host in ('127.0.0.1','169.254.1.1','8.8.8.8','light.example'):
            with self.assertRaises(ValueError): private_host(host)
