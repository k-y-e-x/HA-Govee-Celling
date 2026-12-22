"""Local H60A4 effects. DreamView format from ha-govee-ring, MIT (see NOTICE)."""
import asyncio
import base64
import json
import logging
import math
import socket
from functools import reduce
from operator import xor

STATIC_EFFECTS = ('Anneau tricolore · panneau fixe', 'Anneau tricolore · panneau animé')
PALETTE_EFFECT = 'Anneau palette · Pochette'
EFFECTS = (*STATIC_EFFECTS, PALETTE_EFFECT)
DEFAULT_PALETTE = ((190, 140, 80), (115, 120, 130), (70, 125, 145))
_RING = ((0,100,0),)*3 + ((100,70,0),)*3 + ((100,0,0),)*3
_PANEL = ((70,27,0), (0,60,75), (62,0,70), (68,68,68))
DEFAULT_PANEL = (90,75,55)
_LOGGER = logging.getLogger(__name__)


def colors(effect, tick, brightness, *, fixed_panel=DEFAULT_PANEL, palette=None):
    if effect == PALETTE_EFFECT:
        palette = palette or DEFAULT_PALETTE
        ring = [palette[(i-tick//2) % len(palette)] for i in range(19)]
        panel = fixed_panel
    else:
        panel = fixed_panel if effect == STATIC_EFFECTS[0] else _PANEL[(tick//6) % len(_PANEL)]
        ring = [_RING[((i-tick//2) % 19) % 9] for i in range(19)]
    return [tuple(round(c*brightness/255) for c in zone) for zone in [*ring,panel]]


def _wrap(raw):
    return json.dumps({'msg': {'cmd': 'razer', 'data': {'pt': base64.b64encode(raw).decode()}}}).encode()


def packet(zones):
    if len(zones) != 20:
        raise ValueError('H60A4 requires 20 zones')
    body = bytes([187,0,62,176,1,20, *(c for zone in zones for c in zone)])
    return _wrap(body + bytes([reduce(xor, body)]))


ENABLE = _wrap(bytes([187,0,1,177,1,10]))
DISABLE = _wrap(bytes([187,0,1,177,0,11]))


async def send_udp(host, payload, port=4003):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        await asyncio.get_running_loop().sock_sendto(sock, payload, (host, port))


class Engine:
    def __init__(self, send, changed, *, interval=.35, spawn=asyncio.create_task):
        self.send, self.changed, self.interval, self.spawn = send, changed, interval, spawn
        self.effect = None
        self.task = None
        self.brightness = 255

    async def start(self, effect, epoch=None, *, fixed_panel=DEFAULT_PANEL, palette=None):
        if effect not in EFFECTS:
            raise ValueError('Unknown effect')
        await self.stop()
        self.effect = effect
        if epoch is None:
            epoch = asyncio.get_running_loop().time() + .3
        palette = tuple(tuple(rgb) for rgb in palette) if palette else None
        self.task = self.spawn(self._run(effect, epoch, fixed_panel, palette))
        self.changed()

    async def stop(self):
        task = self.task
        if task is not None:
            if not task.done():
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                # The child can be cancelled before it ever starts.
                if asyncio.current_task().cancelling():
                    raise
            finally:
                self.task = None
                if self.effect is not None:
                    self.effect = None
                    self.changed()

    async def _run(self, effect, epoch, fixed_panel, palette):
        loop = asyncio.get_running_loop()
        try:
            await self.send(ENABLE)
            tick = 0
            while True:
                await asyncio.sleep(max(0, epoch + tick*self.interval - loop.time()))
                # Skip missed frames rather than emitting a burst after a stall.
                tick = max(tick, math.floor((loop.time()-epoch)/self.interval))
                await self.send(packet(colors(effect, tick, self.brightness, fixed_panel=fixed_panel,
                                              palette=palette)))
                tick += 1
        except OSError as err:
            _LOGGER.warning('Flux Govee interrompu : %s', type(err).__name__)
        finally:
            try:
                await self.send(DISABLE)
            except OSError as err:
                _LOGGER.warning('Sortie du mode Govee non confirmée : %s', type(err).__name__)
            finally:
                self.effect = None
                self.changed()
