"""Checks against the signals described in EBU Tech 3341 / 3342 and BS.1770."""

import math

import numpy as np
import pytest

from kei_loudness.engine import LoudnessEngine, SpectrumAnalyzer, k_weighting_sos

RATES = [44100, 48000, 96000]


def tone(rate, parts, freq=1000.0):
    """Stereo in-phase sine made of (dBFS, seconds) parts."""
    amp = np.concatenate([np.full(round(rate * s), 10 ** (db / 20)) for db, s in parts])
    x = amp * np.sin(2 * np.pi * freq * np.arange(len(amp)) / rate)
    return np.column_stack([x, x])


def measure(rate, x, chunk=4800):
    e = LoudnessEngine(rate)
    for i in range(0, len(x), chunk):
        e.process(x[i : i + chunk])
    return e.snapshot()


def test_filter_matches_the_published_48k_coefficients():
    expected = [
        [1.53512485958697, -2.69169618940638, 1.19839281085285, 1, -1.69065929318241, 0.73248077421585],
        [1.0, -2.0, 1.0, 1, -1.99004745483398, 0.99007225036621],
    ]
    np.testing.assert_allclose(k_weighting_sos(48000), expected, atol=1e-7)


@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("level", [-23.0, -33.0])
def test_3341_steady_tone(rate, level):
    s = measure(rate, tone(rate, [(level, 20)]))
    for value in (s.momentary, s.short_term, s.integrated):
        assert value == pytest.approx(level, abs=0.1)


@pytest.mark.parametrize(
    "parts",
    [
        [(-36, 10), (-23, 60), (-36, 10)],
        [(-72, 10), (-36, 10), (-23, 60), (-36, 10), (-72, 10)],
        [(-26, 20), (-20, 20.1), (-26, 20)],
    ],
    ids=["case3-relative-gate", "case4-absolute-gate", "case5"],
)
def test_3341_gating(parts):
    assert measure(48000, tone(48000, parts)).integrated == pytest.approx(-23, abs=0.1)


@pytest.mark.parametrize(
    "parts, expected",
    [
        ([(-20, 20), (-30, 20)], 10),
        ([(-20, 20), (-15, 20)], 5),
        ([(-40, 20), (-20, 20)], 20),
        ([(-50, 20), (-35, 20), (-20, 20), (-35, 20), (-50, 20)], 15),
    ],
)
def test_3342_loudness_range(parts, expected):
    assert measure(48000, tone(48000, parts)).loudness_range == pytest.approx(expected, abs=1)


@pytest.mark.parametrize("rate", RATES)
@pytest.mark.parametrize("phase", [0, 45, 60, 67.5])
def test_true_peak_between_samples(rate, phase):
    """fs/4 sine: sample peaks under-read by up to 3 dB (3341: +0.2/-0.4 dB)."""
    n = np.arange(rate)
    x = 0.5 * np.sin(np.pi / 2 * n + math.radians(phase))
    x *= np.minimum(1, np.minimum(n, n[::-1]) / 2000)  # fade: no onset overshoot
    peak = measure(rate, np.column_stack([x, x])).max_true_peak
    assert -6.42 <= peak <= -5.82


def test_result_does_not_depend_on_chunk_size():
    x = np.random.default_rng(1).normal(0, 0.1, (48000 * 5, 2))
    a, b = measure(48000, x, 441), measure(48000, x, 100000)
    assert a.integrated == pytest.approx(b.integrated, abs=1e-9)
    assert a.max_true_peak == pytest.approx(b.max_true_peak, abs=1e-9)
    assert a.elapsed == pytest.approx(5)


def test_silence_and_reset():
    e = LoudnessEngine(48000)
    e.process(np.zeros((48000 * 4, 2)))
    s = e.snapshot()
    assert math.isinf(s.integrated) and math.isinf(s.plr) and s.correlation is None
    e.process(tone(48000, [(-20, 4)]))
    # 40 blocks, of which three straddle the onset (1/4, 1/2 and 3/4 full).
    expected = -20 + 10 * math.log10(38.5 / 40)
    assert e.snapshot().integrated == pytest.approx(expected, abs=0.02)
    e.clear_max()
    assert math.isinf(e.snapshot().max_true_peak)
    e.reset()
    s = e.snapshot()
    assert s.elapsed == 0 and math.isinf(s.integrated) and s.history == []


def test_correlation():
    x = tone(48000, [(-20, 1)])
    assert measure(48000, x).correlation == pytest.approx(1)
    assert measure(48000, x * [1, -1]).correlation == pytest.approx(-1)


@pytest.mark.parametrize("rate", RATES)
def test_spectrum_puts_a_tone_in_its_band(rate):
    a = SpectrumAnalyzer(rate)
    bands = a.bands(tone(rate, [(-20, 1)])[: a.size])
    assert np.argmax(bands) == 17
    assert bands[17] == pytest.approx(-20, abs=0.2)
