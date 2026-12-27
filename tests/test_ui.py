"""Drives the window with a synthetic source; no audio device needed."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QLocale, QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kei_loudness.capture import RING, LoopbackMonitor
from kei_loudness.ui import BUTTON_Y, BUTTONS, KNOB, MARGIN, MonitorWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    w = MonitorWindow(LoopbackMonitor(), QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    w._timer.stop()
    w.show()
    yield w
    w.close()


def click(w, x, y):
    k = w.scale / 100
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=QPoint(round((x + MARGIN) * k), round((y + MARGIN) * k)))


def play(w, seconds=5):
    noise = np.random.default_rng(0).normal(0, 0.1, (48000 * seconds, 2))
    for i in range(0, len(noise), 4800):
        w.monitor._feed(noise[i : i + 4800])
    w.tick()


def test_buttons(window):
    w = window
    click(w, BUTTONS["pause"], BUTTON_Y)
    assert w.monitor.paused
    click(w, BUTTONS["pause"], BUTTON_Y)
    assert not w.monitor.paused
    click(w, BUTTONS["view"], BUTTON_Y)
    assert w.rta
    for expected in (-23, -24, -14):
        click(w, BUTTONS["preset"], BUTTON_Y)
        assert w.target == expected
    click(w, BUTTONS["dim"], BUTTON_Y)
    assert w.dim == 1
    play(w)
    assert w.history and w.reading.snapshot.elapsed == pytest.approx(5)
    click(w, BUTTONS["max"], BUTTON_Y)
    w.tick()
    assert np.isinf(w.reading.snapshot.max_true_peak)
    click(w, BUTTONS["reset"], BUTTON_Y)
    w.tick()
    assert not w.history and w.reading.snapshot.elapsed == 0


def test_keyboard_and_target_limits(window):
    for _ in range(40):
        QTest.keyClick(window, Qt.Key.Key_Up)
    assert window.target == -8
    QTest.keyClick(window, Qt.Key.Key_Down)
    assert window.target == -9


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("rta", [False, True])
@pytest.mark.parametrize("sound", [False, True])
def test_every_view_paints(window, compact, rta, sound):
    window.rta = rta
    if compact:
        window.toggle_compact()
    if sound:
        play(window)
    window.tick()
    assert not window.grab().isNull()


def test_settings_survive_restart(app, tmp_path):
    path = str(tmp_path / "s.ini")
    make = lambda: MonitorWindow(LoopbackMonitor(), QSettings(path, QSettings.Format.IniFormat))
    a = make()
    a.set_target(-23)
    a.set_scale(60)
    a.close()
    b = make()
    assert (b.target, b.scale) == (-23, 60)
    b.close()


def test_silence_stops_the_clock_and_pause_drops_audio():
    m = LoopbackMonitor()
    m._feed(np.full((4800, 2), 0.1))
    for _ in range(100):
        m._feed(np.zeros((4800, 2)))
    r = m.read()
    assert r.state == "silent" and 2.9 < r.snapshot.elapsed < 3.2
    m.set_paused(True)
    m._feed(np.full((4800, 2), 0.1))
    after = m.read()
    assert after.state == "paused" and after.snapshot.elapsed == r.snapshot.elapsed
    assert after.ring.shape == (RING, 2)


@pytest.mark.parametrize("language, expected", [("Japanese", "常に手前に表示"), ("English", "Always on top")])
def test_menu_language(window, monkeypatch, language, expected):
    locale = QLocale(getattr(QLocale.Language, language))
    monkeypatch.setattr(QLocale, "system", staticmethod(lambda: locale))
    labels = [a.text() for a in window.build_menu().actions()]
    assert expected in labels
