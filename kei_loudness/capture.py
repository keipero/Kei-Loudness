"""Capture what a Windows output device is playing (WASAPI loopback)."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from dataclasses import dataclass

import numpy as np
import pyaudiowpatch as pyaudio

from .engine import LoudnessEngine, Snapshot, SpectrumAnalyzer

RING = 16384
GAP = 0.3  # loopback delivers nothing while nothing plays; treat that as silence
IDLE_AFTER = 3.0  # stop the measurement clock after this much digital silence


class _DefaultOutput:
    """Asks Windows for the current default output (PortAudio caches its own)."""

    def __init__(self) -> None:
        self._ole = ctypes.WinDLL("ole32")
        self._ole.CoInitializeEx(None, 2)
        self._ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        self._enum = ctypes.c_void_p()
        clsid, iid = (ctypes.create_string_buffer(16) for _ in range(2))
        self._ole.CLSIDFromString("{BCDE0395-E52F-467C-8E3D-C4579291692E}", clsid)
        self._ole.CLSIDFromString("{A95664D2-9614-4F35-A746-DE8DB63617E6}", iid)
        self._ole.CoCreateInstance(clsid, None, 23, iid, ctypes.byref(self._enum))

    @staticmethod
    def _method(obj, index, *argtypes):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])

    def id(self) -> str | None:
        if not self._enum:
            return None
        device, text = ctypes.c_void_p(), ctypes.c_void_p()
        out = ctypes.POINTER(ctypes.c_void_p)
        get = self._method(self._enum, 4, ctypes.c_int, ctypes.c_int, out)
        if get(self._enum, 0, 1, ctypes.byref(device)) != 0:
            return None
        try:
            if self._method(device, 5, out)(device, ctypes.byref(text)) != 0:
                return None
            value = ctypes.wstring_at(text.value)
            self._ole.CoTaskMemFree(text)
            return value
        finally:
            self._method(device, 2)(device)


@dataclass
class Reading:
    snapshot: Snapshot
    state: str  # "playing", "silent", "paused" or "no device"
    device: str
    devices: list[str]
    ring: np.ndarray  # latest RING frames, stereo
    analyzer: SpectrumAnalyzer
    dropouts: int


class LoopbackMonitor:
    """One worker thread owns the audio device and the engine."""

    def __init__(self, device: str | None = None) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._reopen = threading.Event()
        self._queue: queue.Queue[bytes] = queue.Queue(maxsize=500)
        self._wanted = device  # None follows the Windows default
        self._paused = False
        self._state = "no device"
        self._name = ""
        self._names: list[str] = []
        self._channels = 2
        self._dropouts = 0
        self._rate = 48000
        self._engine = LoudnessEngine(self._rate)
        self._analyzer = SpectrumAnalyzer(self._rate)
        self._ring = np.zeros((RING, 2))
        self._thread = threading.Thread(target=self._run, name="loopback", daemon=True)

    # -- called from the GUI thread ------------------------------------------

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def reset(self) -> None:
        with self._lock:
            self._engine.reset()
            self._dropouts = 0

    def clear_max(self) -> None:
        with self._lock:
            self._engine.clear_max()

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = paused

    @property
    def wanted(self) -> str | None:
        return self._wanted

    def select(self, device: str | None) -> None:
        self._wanted = device
        self._reopen.set()

    def read(self) -> Reading:
        with self._lock:
            return Reading(
                self._engine.snapshot(),
                "paused" if self._paused and self._state != "no device" else self._state,
                self._name,
                list(self._names),
                self._ring.copy(),
                self._analyzer,
                self._dropouts,
            )

    # -- worker thread -------------------------------------------------------

    def _callback(self, data, _frames, _time, status):
        if status & pyaudio.paInputOverflow:
            self._dropouts += 1
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            self._dropouts += 1
        return None, pyaudio.paContinue

    def _open(self, audio):
        found = list(audio.get_loopback_device_info_generator())
        clean = lambda d: d["name"].removesuffix(" [Loopback]")
        info = next((d for d in found if clean(d) == self._wanted), None)
        if info is None:
            info = audio.get_default_wasapi_loopback()
        rate, channels = int(info["defaultSampleRate"]), int(info["maxInputChannels"])
        while not self._queue.empty():
            self._queue.get_nowait()
        stream = audio.open(
            format=pyaudio.paFloat32,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=info["index"],
            frames_per_buffer=rate // 50,
            stream_callback=self._callback,
        )
        with self._lock:
            # A different device or rate is a different programme: start over.
            if rate != self._rate or (self._name and self._name != clean(info)):
                self._engine = LoudnessEngine(rate)
                self._analyzer = SpectrumAnalyzer(rate)
            self._rate, self._channels = rate, channels
            self._name, self._names = clean(info), [clean(d) for d in found]
            self._state = "silent"
        return stream

    def _run(self) -> None:
        default = _DefaultOutput()
        while not self._stop.is_set():
            self._reopen.clear()
            audio = stream = None
            try:
                current = default.id()
                audio = pyaudio.PyAudio()
                stream = self._open(audio)
                self._pump(stream, default, current)
            except (OSError, LookupError, ValueError):
                with self._lock:
                    self._state = "no device"
                self._reopen.wait(1.5)
            finally:
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
                if audio is not None:
                    audio.terminate()

    def _pump(self, stream, default, current) -> None:
        last_data = checked = time.monotonic()
        while not (self._stop.is_set() or self._reopen.is_set()):
            now = time.monotonic()
            if now - checked > 1.0:
                checked = now
                if not stream.is_active():
                    return
                if self._wanted is None and default.id() != current:
                    return
            try:
                raw = np.frombuffer(self._queue.get(timeout=0.1), np.float32)
            except queue.Empty:
                if time.monotonic() - last_data > GAP:
                    self._feed(np.zeros((self._rate // 10, 2)))
                continue
            last_data = time.monotonic()
            frames = raw.reshape(-1, self._channels)
            # Extra channels are ignored: stereo sources play on front L/R.
            self._feed(np.repeat(frames, 2, axis=1) if self._channels == 1 else frames[:, :2])

    _silence = IDLE_AFTER

    def _feed(self, frames: np.ndarray) -> None:
        with self._lock:
            self._silence = 0.0 if frames.any() else self._silence + len(frames) / self._rate
            idle = self._silence >= IDLE_AFTER
            self._state = "silent" if idle else "playing"
            if self._paused or idle:
                return
            self._engine.process(frames)
            n = min(len(frames), RING)
            self._ring = np.concatenate([self._ring[n:], frames[-n:]])
