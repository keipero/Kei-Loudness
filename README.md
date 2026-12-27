# Kei-Loudness

A stereo loudness meter for whatever your Windows PC is playing. It reads the output device directly (WASAPI loopback), so no virtual audio cable is needed.

![Kei-Loudness](docs/screenshot.png)

## Features

- Program (integrated), short-term and momentary loudness, loudness range, true-peak maximum and peak-to-loudness ratio
- 60-second loudness radar and a 1/3-octave spectrum
- L/R peak meters, phase correlation and a vectorscope
- Follows the Windows default output automatically, or stays on a device you choose
- Compact view, always-on-top and adjustable size
- The measurement clock stops after 3 seconds of silence

## Getting started

### Windows build

Download the zip from [Releases](../../releases), extract it and run `Kei-Loudness.exe`. The executable is not signed, so Windows may show a warning the first time.

### From source

Tested with Python 3.14 on Windows 11.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Kei-Loudness.bat
```

### Controls

| Control | Key | Action |
|---|---|---|
| PAUSE | Space | Pause or resume |
| RESET | R | Restart the measurement |
| RTA | T | Switch between radar and spectrum |
| Knob | Up / Down | Change the target (dragging and the mouse wheel also work) |
| PRESET | P | Cycle the target through -14, -23 and -24 |
| CLR MAX | M | Clear the true-peak and loudness maximums |
| DIM | D | Screen brightness |
| | C | Compact view |
| Power symbol | Ctrl+Q | Quit |

Right-click for the output device, window size and other options. Drag the body to move the window. Menus appear in Japanese on Japanese systems and in English elsewhere.

## About the readings

- Loudness uses the ITU-R BS.1770 K-weighting and gating. True peak uses 4x oversampling (2x at sample rates of 176.4 kHz and above).
- The automated tests use synthesized signals based on part of EBU Tech 3341 and 3342. The meter has not been run against the official EBU audio files and is not certified.
- It measures what is actually being played. Volume settings in the player, loudness normalization by streaming services and notification sounds all affect the result.
- Audio-driver effects such as loudness equalization also change the result. Turn them off for accurate readings.
- ASIO and WASAPI exclusive-mode playback cannot be captured. On outputs with more than two channels, only front left and right are measured.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe tools\check_capture.py   # plays a quiet test tone
.\tools\build.ps1
```

## License

Copyright (C) 2026 keipero

Kei-Loudness is free software under the [GNU General Public License, version 3](LICENSE) (GPL-3.0-only). You may use, modify and redistribute it, but if you distribute a modified version you must provide its source code under the same license. It comes without any warranty.

The Windows build bundles Python, Qt / PySide6 (LGPLv3), NumPy, SciPy and PyAudioWPatch. Their license texts are in its `licenses` folder.
