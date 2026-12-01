"""
Volumen y mute de los dispositivos de audio del G733 en Windows (Core Audio, solo lectura).

- Micrófono: el botón de mute del headset llega a G HUB (evento HID++ de la feature 0x8010)
  y G HUB silencia el micrófono en Windows, así que el mute de Windows refleja el botón.
  También cambia si se silencia desde Discord, el mezclador, etc.
- Volumen: el de Windows para los audífonos del G733 (teclas de volumen, mezclador). La
  rueda del headset ajusta el volumen dentro del headset y Windows no lo ve (verificado
  2026-12-01: ni el volumen de Windows ni HID++ cambian al girarla).

Nada de esto habla con el headset: no interfiere con G HUB. Sin dependencias: COM a mano
con ctypes (IMMDeviceEnumerator -> IMMDevice -> IAudioEndpointVolume).
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import HRESULT, POINTER, byref, c_float, c_int, c_uint, c_void_p
from dataclasses import dataclass
from typing import Callable, Optional

DEVICE_MATCH = "G733"
POLL_S = 0.5
RESCAN_S = 10.0          # sin endpoints (receptor fuera): volver a buscarlos cada tanto


@dataclass(frozen=True)
class AudioState:
    volume: Optional[int] = None          # % de Windows de los audífonos G733
    speaker_muted: bool = False
    mic_muted: Optional[bool] = None      # None: no hay micrófono G733 activo


# ------------------------------------------------------------------ COM --
class _GUID(ctypes.Structure):
    _fields_ = [("d1", c_uint), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort), ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s: str) -> "_GUID":
        g = cls()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), byref(g))
        return g


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]


_CLSID_MMDeviceEnumerator = "BCDE0395-E52F-467C-8E3D-C4579291692E"
_IID_IMMDeviceEnumerator = "A95664D2-9614-4F35-A746-DE8DB63617E6"
_IID_IAudioEndpointVolume = "5CDF2C82-841E-4546-9722-0CF74078229A"
_PKEY_FRIENDLY_NAME = ("A45C254E-DF1C-4EFD-8020-67D146A850E0", 14)
_RENDER, _CAPTURE, _STATE_ACTIVE, _CLSCTX_ALL = 0, 1, 1, 23


def _call(obj: c_void_p, index: int, *args) -> None:
    """Método `index` de la vtable de un objeto COM; lanza OSError si el HRESULT es de error."""
    vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(HRESULT, c_void_p, *[c_void_p] * len(args))
    proto(vtbl[index])(obj, *args)


def _release(obj: c_void_p) -> None:
    if obj:
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_uint, c_void_p)(vtbl[2])(obj)


def _addr(x) -> int:
    return ctypes.addressof(x)


class _Endpoints:
    """IAudioEndpointVolume de los audífonos y el micrófono del G733 (los que haya)."""

    def __init__(self) -> None:
        self.speaker: Optional[c_void_p] = None
        self.mic: Optional[c_void_p] = None
        enum = c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(byref(_GUID.parse(_CLSID_MMDeviceEnumerator)), None, _CLSCTX_ALL,
                                             byref(_GUID.parse(_IID_IMMDeviceEnumerator)), byref(enum))
        try:
            self.speaker = self._find(enum, _RENDER)
            self.mic = self._find(enum, _CAPTURE)
        finally:
            _release(enum)

    @staticmethod
    def _find(enum: c_void_p, flow: int) -> Optional[c_void_p]:
        coll = c_void_p()
        _call(enum, 3, c_void_p(flow), c_void_p(_STATE_ACTIVE), _addr(coll))     # EnumAudioEndpoints
        try:
            n = c_uint()
            _call(coll, 3, _addr(n))                                             # GetCount
            for i in range(n.value):
                dev = c_void_p()
                _call(coll, 4, c_void_p(i), _addr(dev))                          # Item
                try:
                    if DEVICE_MATCH in _friendly_name(dev):
                        vol = c_void_p()
                        iid = _GUID.parse(_IID_IAudioEndpointVolume)        # que viva durante la llamada
                        _call(dev, 3, _addr(iid), c_void_p(_CLSCTX_ALL), None, _addr(vol))   # Activate
                        return vol
                finally:
                    _release(dev)
        finally:
            _release(coll)
        return None

    def read(self) -> AudioState:
        volume, speaker_muted, mic_muted = None, False, None
        if self.speaker:
            volume, speaker_muted = _volume_and_mute(self.speaker)
        if self.mic:
            mic_muted = _volume_and_mute(self.mic)[1]
        return AudioState(volume, speaker_muted, mic_muted)

    @property
    def found(self) -> bool:
        return bool(self.speaker or self.mic)

    def close(self) -> None:
        for p in (self.speaker, self.mic):
            _release(p)
        self.speaker = self.mic = None


def _friendly_name(dev: c_void_p) -> str:
    store = c_void_p()
    _call(dev, 4, c_void_p(0), _addr(store))                                     # OpenPropertyStore(STGM_READ)
    try:
        key = _PROPERTYKEY(_GUID.parse(_PKEY_FRIENDLY_NAME[0]), _PKEY_FRIENDLY_NAME[1])
        pv = (ctypes.c_byte * 24)()                                              # PROPVARIANT
        _call(store, 5, _addr(key), _addr(pv))                                   # GetValue
        try:
            ptr = c_void_p.from_buffer(pv, 8).value
            return ctypes.wstring_at(ptr) if ptr else ""
        finally:
            ctypes.oledll.ole32.PropVariantClear(pv)
    finally:
        _release(store)


def _volume_and_mute(vol: c_void_p) -> tuple[int, bool]:
    level, mute = c_float(), c_int()
    _call(vol, 9, _addr(level))                                                  # GetMasterVolumeLevelScalar
    _call(vol, 15, _addr(mute))                                                  # GetMute
    return round(level.value * 100), bool(mute.value)


# -------------------------------------------------------------- watcher --
class AudioWatcher:
    """Hilo que lee el estado de audio y llama a `on_change` solo cuando cambia.

    `open_endpoints` se puede sustituir en los tests por algo con read()/found/close().
    """

    def __init__(self, on_change: Callable[[AudioState], None],
                 open_endpoints: Callable[[], object] = _Endpoints) -> None:
        self.on_change = on_change
        self.open_endpoints = open_endpoints
        self._eps = None
        self._last: Optional[AudioState] = None
        self._next_scan = 0.0

    def poll(self, now: float) -> None:
        """Una lectura. Si falla (dispositivo quitado), se vuelven a buscar los endpoints."""
        if self._eps is None:
            if now < self._next_scan:
                return
            try:
                self._eps = self.open_endpoints()
            except OSError:
                self._eps = None
            if self._eps is None or not self._eps.found:
                self._drop(now)
                self._emit(AudioState())
                return
        try:
            state = self._eps.read()
        except OSError:
            self._drop(now)
            state = AudioState()
        self._emit(state)

    def _drop(self, now: float) -> None:
        if self._eps is not None:
            try:
                self._eps.close()
            except OSError:
                pass
        self._eps = None
        self._next_scan = now + RESCAN_S

    def _emit(self, state: AudioState) -> None:
        if state != self._last:
            self._last = state
            self.on_change(state)

    def run(self, stop: threading.Event) -> None:
        import time
        ctypes.oledll.ole32.CoInitialize(None)
        try:
            while not stop.is_set():
                self.poll(time.monotonic())
                stop.wait(POLL_S)
        finally:
            self._drop(0)
            ctypes.windll.ole32.CoUninitialize()


def read_once() -> AudioState:
    """Lectura suelta (para el CLI y pruebas a mano)."""
    ctypes.oledll.ole32.CoInitialize(None)
    eps = _Endpoints()
    try:
        return eps.read()
    finally:
        eps.close()
        ctypes.windll.ole32.CoUninitialize()
