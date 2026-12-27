"""Play a quiet 1 kHz tone and compare the reading.

Usage: check_capture.py [part of an output device name]   (default output if omitted)
"""

import pathlib
import sys
import time

import numpy as np
import pyaudiowpatch as pyaudio

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
from kei_loudness.capture import LoopbackMonitor

LEVEL = -50.0

audio = pyaudio.PyAudio()
info = audio.get_default_wasapi_device(d_out=True)
if len(sys.argv) > 1:
    wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
    info = next(d for d in map(audio.get_device_info_by_index, range(audio.get_device_count()))
                if d["hostApi"] == wasapi and d["maxOutputChannels"] and sys.argv[1] in d["name"])
m = LoopbackMonitor(info["name"])
m.start()
time.sleep(2)
r = m.read()
print("device:", r.device, "| before:", r.state, "| elapsed", round(r.snapshot.elapsed, 1))
m.reset()
rate = int(info["defaultSampleRate"])
x = 10 ** (LEVEL / 20) * np.sin(2 * np.pi * 1000 * np.arange(rate * 5) / rate)
out = audio.open(format=pyaudio.paFloat32, channels=2, rate=rate, output=True,
                 output_device_index=info["index"])
half = len(x) * 4 // 5
data = np.column_stack([x, x]).astype(np.float32)
out.write(data[:half].tobytes())
r = m.read()
s = r.snapshot
print(f"expected {LEVEL} | M {s.momentary:.2f} S {s.short_term:.2f} TP {s.max_true_peak:.2f} "
      f"corr {s.correlation} | {r.state} | dropouts {r.dropouts}")
out.write(data[half:].tobytes())
out.close()
audio.terminate()
time.sleep(5)
a = m.read()
time.sleep(1)
b = m.read()
print("after:", b.state, "| clock stopped:", a.snapshot.elapsed == b.snapshot.elapsed)
m.stop()
