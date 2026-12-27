"""Stereo loudness measurement (ITU-R BS.1770, EBU R128 / Tech 3341 / Tech 3342).

No audio-device or GUI code lives here, so the numbers can be tested alone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import firwin, sosfilt

SILENCE = -math.inf
ABS_GATE = -70.0
_OFFSET = -0.691

# Loudness histograms: 0.01 LU bins keep memory constant however long we run.
_H_MIN, _H_MAX, _H_STEP = -70.0, 30.0, 0.01
_H_BINS = int(round((_H_MAX - _H_MIN) / _H_STEP))


def _lufs(power: float) -> float:
    return _OFFSET + 10.0 * math.log10(power) if power > 0 else SILENCE


def _db(amplitude: float) -> float:
    return 20.0 * math.log10(amplitude) if amplitude > 0 else SILENCE


def k_weighting_sos(rate: float) -> np.ndarray:
    """BS.1770 pre-filter + RLB high-pass, re-derived for any sample rate."""
    k = math.tan(math.pi * 1681.974450955533 / rate)
    q = 0.7071752369554196
    vh = 10.0 ** (3.999843853973347 / 20.0)
    vb = vh**0.4996667741545416
    a0 = 1.0 + k / q + k * k
    shelf = [
        (vh + vb * k / q + k * k) / a0,
        2.0 * (k * k - vh) / a0,
        (vh - vb * k / q + k * k) / a0,
        1.0,
        2.0 * (k * k - 1.0) / a0,
        (1.0 - k / q + k * k) / a0,
    ]
    k = math.tan(math.pi * 38.13547087602444 / rate)
    q = 0.5003270373238773
    a0 = 1.0 + k / q + k * k
    highpass = [1.0, -2.0, 1.0, 1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0]
    return np.array([shelf, highpass])


class _Histogram:
    """Gated statistics over loudness values, keeping exact power per bin."""

    def __init__(self) -> None:
        self.count = np.zeros(_H_BINS, dtype=np.int64)
        self.power = np.zeros(_H_BINS)

    def add(self, power: float) -> None:
        level = _lufs(power)
        if level > ABS_GATE:
            i = min(_H_BINS - 1, int((level - _H_MIN) / _H_STEP))
            self.count[i] += 1
            self.power[i] += power

    def _gate_bin(self, relative: float) -> int | None:
        n = int(self.count.sum())
        if n == 0:
            return None
        gate = _lufs(float(self.power.sum()) / n) + relative
        return max(0, math.ceil((gate - _H_MIN) / _H_STEP - 1e-9))

    def integrated(self) -> float:
        start = self._gate_bin(-10.0)
        if start is None:
            return SILENCE
        return _lufs(float(self.power[start:].sum()) / int(self.count[start:].sum()))

    def loudness_range(self) -> float:
        start = self._gate_bin(-20.0)
        if start is None:
            return 0.0
        cumulative = np.cumsum(self.count[start:])
        n = int(cumulative[-1])
        low = np.searchsorted(cumulative, round((n - 1) * 0.10) + 1)
        high = np.searchsorted(cumulative, round((n - 1) * 0.95) + 1)
        return float(high - low) * _H_STEP


@dataclass
class Snapshot:
    elapsed: float = 0.0
    momentary: float = SILENCE
    short_term: float = SILENCE
    integrated: float = SILENCE
    loudness_range: float = 0.0
    max_short_term: float = SILENCE
    max_true_peak: float = SILENCE
    peaks: tuple[float, float] = (SILENCE, SILENCE)  # dBTP, latest 100 ms
    correlation: float | None = None
    # (seconds since reset, short-term LUFS), produced since the last snapshot
    history: list[tuple[float, float]] = field(default_factory=list)

    @property
    def plr(self) -> float:
        if math.isinf(self.integrated) or math.isinf(self.max_true_peak):
            return SILENCE
        return self.max_true_peak - self.integrated


class LoudnessEngine:
    """Feed float samples of shape (frames, 2); read `snapshot()` at any time."""

    def __init__(self, rate: int) -> None:
        self.rate = int(rate)
        self._sos = k_weighting_sos(self.rate)
        self._hop = round(self.rate * 0.1)  # 100 ms: 75 % overlap of 400 ms
        self._os = 4 if self.rate < 176400 else 2
        fir = firwin(48 * self._os + 1, 1.0 / self._os, window=("kaiser", 8.0)) * self._os
        # Polyphase interpolator; phase 0 would only return the samples themselves.
        self._phases = [fir[i :: self._os].copy() for i in range(1, self._os)]
        # Kept across resets so that a reset never causes a filter transient.
        self._zi = np.zeros((2, 2, 2))
        self._tail = np.zeros((48, 2))
        self._pending = np.zeros((0, 2))
        self.reset()

    def reset(self) -> None:
        self._pending = self._pending[:0]
        self._blocks: list[float] = []  # K-weighted power, newest 30 hops
        self._hops = 0
        self._integrated = _Histogram()
        self._range = _Histogram()
        self._snap = Snapshot()

    def clear_max(self) -> None:
        self._snap.max_short_term = SILENCE
        self._snap.max_true_peak = SILENCE

    def process(self, samples: np.ndarray) -> None:
        samples = np.nan_to_num(np.asarray(samples, dtype=np.float64))
        if samples.ndim != 2 or samples.shape[1] != 2:
            raise ValueError("expected samples of shape (frames, 2)")
        data = np.concatenate([self._pending, samples])
        n = len(data) // self._hop
        for i in range(n):
            self._process_hop(data[i * self._hop : (i + 1) * self._hop])
        self._pending = data[n * self._hop :].copy()

    def _true_peak(self, hop: np.ndarray) -> np.ndarray:
        data = np.concatenate([self._tail, hop])
        self._tail = data[-48:].copy()
        peaks = []
        for channel in (data[:, 0].copy(), data[:, 1].copy()):
            waves = [channel[48:]] + [np.convolve(channel, h, "valid") for h in self._phases]
            peaks.append(max(max(w.max(), -w.min()) for w in waves))
        return np.array(peaks)

    def _process_hop(self, hop: np.ndarray) -> None:
        s = self._snap
        weighted, self._zi = sosfilt(self._sos, hop, axis=0, zi=self._zi)
        self._blocks.append(float(np.mean(weighted**2, axis=0).sum()))
        del self._blocks[:-30]
        self._hops += 1
        s.elapsed = self._hops * 0.1

        if self._hops >= 4:
            power = sum(self._blocks[-4:]) / 4
            s.momentary = _lufs(power)
            self._integrated.add(power)
        if self._hops >= 30:
            power = sum(self._blocks) / 30
            s.short_term = _lufs(power)
            s.max_short_term = max(s.max_short_term, s.short_term)
            self._range.add(power)
            s.history.append((s.elapsed, s.short_term))
            del s.history[:-6000]

        peak = self._true_peak(hop)
        s.peaks = (_db(peak[0]), _db(peak[1]))
        s.max_true_peak = max(s.max_true_peak, *s.peaks)

        left, right = hop[:, 0], hop[:, 1]
        energy = math.sqrt(float(left @ left) * float(right @ right))
        s.correlation = float(left @ right) / energy if energy > 1e-9 else None

    def snapshot(self) -> Snapshot:
        s = self._snap
        s.integrated = self._integrated.integrated()
        s.loudness_range = self._range.loudness_range()
        out = Snapshot(**{k: getattr(s, k) for k in s.__dataclass_fields__})
        s.history = []
        return out


class SpectrumAnalyzer:
    """31 one-third-octave bands, in dBFS (full-scale sine = 0 dB)."""

    CENTERS = 1000.0 * 2.0 ** (np.arange(-17, 14) / 3.0)

    def __init__(self, rate: int, size: int = 16384) -> None:
        self.size = size
        self._window = np.hanning(size)
        self._scale = 4.0 / (size * float(np.sum(self._window**2)))
        freqs = np.fft.rfftfreq(size, 1.0 / rate)
        edges = np.append(self.CENTERS * 2 ** (-1 / 6), self.CENTERS[-1] * 2 ** (1 / 6))
        self._bounds = np.searchsorted(freqs, edges)

    def bands(self, samples: np.ndarray) -> np.ndarray:
        """`samples`: the latest (size, 2) frames."""
        spec = np.fft.rfft(samples * self._window[:, None], axis=0)
        power = (np.abs(spec) ** 2).mean(axis=1) * self._scale
        total = np.append(0.0, np.cumsum(power))
        band = total[self._bounds[1:]] - total[self._bounds[:-1]]
        return 10.0 * np.log10(np.maximum(band, 1e-12))
