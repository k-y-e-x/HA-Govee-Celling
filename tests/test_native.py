"""Verify the bundled catalog and native effect dispatch without a plafonnier."""

import tempfile
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from govee_ble_local.scenes import scene_upload_frames
from homeassistant.components.light import EFFECT_OFF
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.govee_ceiling.light import CeilingLight
from custom_components.govee_ceiling.native import SCENE_VERSIONS, load_catalog


class NativeScenes(IsolatedAsyncioTestCase):
    def test_catalog_supports_all_parameterized_scenes(self):
        scenes = load_catalog()
        self.assertEqual(len(scenes), 107)
        self.assertEqual(scenes['Govee · Rainbow'].code, 13690)
        for scene in scenes.values():
            with self.subTest(scene=scene.code):
                frames = scene_upload_frames(scene, 'A', SCENE_VERSIONS)
                self.assertEqual(bool(frames), bool(scene.param))
                self.assertTrue(all(len(frame) == 20 for frame in frames or ()))

    async def test_native_selection_and_return_to_regular_color(self):
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            hass.states.async_set('light.source', 'on', {'color_mode': 'rgb', 'rgb_color': (255, 0, 0)})
            scenes = load_catalog()
            light = CeilingLight(hass, 'test', 'Test', '192.168.10.32', 'light.source',
                                 ble_name='GVH60A46415', scenes=scenes)
            light._write = Mock()  # No entity platform in this test
            name = 'Govee · Rainbow'

            with patch('custom_components.govee_ceiling.light.play_scene', new_callable=AsyncMock) as play:
                play.side_effect = HomeAssistantError('Bluetooth unavailable')
                with self.assertRaises(HomeAssistantError):
                    await light.async_turn_on(effect=name)
                self.assertEqual(light.effect, EFFECT_OFF)
                play.side_effect = None
                await light.async_turn_on(effect=name)
                play.assert_awaited_with(hass, 'GVH60A46415', scenes[name], None)

            self.assertEqual(light.effect, name)
            self.assertIsNone(light.engine.task)
            with patch.object(light, '_normal', new_callable=AsyncMock) as normal:
                await light.async_turn_on(effect=EFFECT_OFF)
                normal.assert_awaited_once_with('turn_on', light._context, rgb_color=(255, 0, 0))
            self.assertEqual(light.effect, EFFECT_OFF)
