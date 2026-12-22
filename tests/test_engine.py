import asyncio
import base64
import json
from functools import reduce
from operator import xor
import unittest
from custom_components.govee_ceiling.engine import (
    EFFECTS, PALETTE_EFFECT, STATIC_EFFECTS, Engine, colors, packet, send_udp,
)


class Frames(unittest.TestCase):
    def test_patterns_and_cadences(self):
        fixed, dual = STATIC_EFFECTS
        self.assertEqual(len(colors(fixed, 0, 255)), 20)
        for effect in STATIC_EFFECTS:
            self.assertEqual(colors(effect, 0, 255)[:9], [(0,100,0)]*3+[(100,70,0)]*3+[(100,0,0)]*3)
        self.assertEqual(colors(fixed, 0, 255)[-1], colors(fixed, 12, 255)[-1])
        self.assertEqual(colors(dual, 0, 255), colors(dual, 1, 255))
        self.assertNotEqual(colors(dual, 0, 255)[:19], colors(dual, 2, 255)[:19])
        self.assertEqual(colors(dual, 0, 255)[-1], colors(dual, 5, 255)[-1])
        self.assertNotEqual(colors(dual, 0, 255)[-1], colors(dual, 6, 255)[-1])
        self.assertLess(colors(dual, 0, 128)[-1][0], colors(dual, 0, 255)[-1][0])

    def test_palette_effect_rotates_cover_colors_and_keeps_panel_fixed(self):
        palette = ((240, 20, 10), (15, 220, 30), (25, 30, 230))
        panel = (70, 80, 90)
        first = colors(PALETTE_EFFECT, 0, 255, fixed_panel=panel, palette=palette)
        shifted = colors(PALETTE_EFFECT, 2, 255, fixed_panel=panel, palette=palette)
        self.assertEqual(len(first), 20)
        self.assertEqual(first[:19], [palette[i % 3] for i in range(19)])
        self.assertEqual(shifted[:19], [palette[(i - 1) % 3] for i in range(19)])
        self.assertEqual(first[-1], panel)
        self.assertEqual(shifted[-1], panel)

    def test_packet_has_twenty_zones_and_checksum(self):
        frame = base64.b64decode(json.loads(packet(colors(STATIC_EFFECTS[0], 0, 255)))['msg']['data']['pt'])
        self.assertEqual(frame[:6], bytes([187,0,62,176,1,20]))
        self.assertEqual(len(frame), 67)
        self.assertEqual(reduce(xor, frame), 0)


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def test_udp_loopback(self):
        loop = asyncio.get_running_loop()
        received = loop.create_future()
        class Receiver(asyncio.DatagramProtocol):
            def datagram_received(self, data, _):
                if not received.done(): received.set_result(data)
        transport, _ = await loop.create_datagram_endpoint(Receiver, local_addr=('127.0.0.1', 0))
        try:
            await send_udp('127.0.0.1', b'frame', transport.get_extra_info('sockname')[1])
            self.assertEqual(await asyncio.wait_for(received, 1), b'frame')
        finally:
            transport.close()

    async def test_same_phase_independent_stop_and_cleanup(self):
        sent = [[], []]
        async def send(i, data): sent[i].append(data)
        a, b = [Engine(lambda data, i=i: send(i, data), lambda: None, interval=0.01) for i in range(2)]
        epoch = asyncio.get_running_loop().time() + 0.06
        try:
            await asyncio.gather(a.start(EFFECTS[1], epoch), b.start(EFFECTS[1], epoch))
            await asyncio.sleep(.075)
            self.assertGreaterEqual(len(sent[0]), 3)
            self.assertEqual(sent[0][:3], sent[1][:3])
            await a.stop()
            self.assertIsNone(a.effect)
            self.assertEqual(b.effect, EFFECTS[1])
            n = len(sent[0]); m = len(sent[1]); await asyncio.sleep(.03)
            self.assertEqual(len(sent[0]), n)
            self.assertGreater(len(sent[1]), m)
        finally:
            await asyncio.gather(a.stop(), b.stop())
        self.assertEqual(sent[0][-1], sent[1][-1])
        self.assertNotEqual(sent[0][0], sent[0][-1])

    async def test_send_failure_still_disables(self):
        sent=[]
        async def send(data):
            sent.append(data)
            if len(sent)==2: raise OSError('frame failed')
        flags=[]
        engine=Engine(send, lambda: flags.append(True), interval=.01)
        await engine.start(EFFECTS[0], asyncio.get_running_loop().time()+.01)
        await asyncio.sleep(.05)
        self.assertEqual(len(sent), 3)
        self.assertIsNone(engine.effect)
        self.assertTrue(flags)
