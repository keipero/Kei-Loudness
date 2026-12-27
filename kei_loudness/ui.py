"""The desktop unit: a hardware-style window drawn with QPainter."""

from __future__ import annotations

import math
import time
from collections import deque

import numpy as np
from PySide6.QtCore import QLocale, QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QMenu, QToolTip, QWidget

# Everything is drawn in these units and scaled to the window.
W, H, MARGIN = 1060, 800, 34
LCD = QRectF(81.5, 81.5, 900, 512)
BUTTONS = {"pause": 139, "reset": 260, "view": 380, "preset": 685, "max": 805, "dim": 925}
BUTTON_Y = 674
KNOB, KNOB_R = QPointF(532, 704), 54
POWER = QPointF(998, 674)
TIPS = {
    "pause": "Pause / resume (Space)",
    "reset": "Restart the measurement (R)",
    "view": "Radar / spectrum (T)",
    "preset": "Target presets: -14 / -23 / -24 (P)",
    "max": "Clear maximums (M)",
    "dim": "Screen brightness (D)",
    "knob": "Target: drag, wheel or Up/Down",
    "power": "Quit (Ctrl+Q)",
}
PRESETS = (-14, -23, -24)
SCALES = (50, 60, 75, 90, 100, 125)
DIMS = (0.0, 0.3, 0.55)
SWEEP = 60.0  # seconds per radar revolution

TEXT, GREY, YELLOW = QColor("#eef0ee"), QColor("#a2a7a7"), QColor("#f1ee3b")
CENTER, LEFT, RIGHT = "c", "l", "r"


JAPANESE = {
    "Pause / resume (Space)": "一時停止 / 再開 (Space)",
    "Restart the measurement (R)": "測定をリセット (R)",
    "Radar / spectrum (T)": "レーダー / スペクトラム (T)",
    "Target presets: -14 / -23 / -24 (P)": "目標値の切り替え: -14 / -23 / -24 (P)",
    "Clear maximums (M)": "最大値を消去 (M)",
    "Screen brightness (D)": "画面の明るさ (D)",
    "Target: drag, wheel or Up/Down": "目標値: ドラッグ、ホイール、↑↓",
    "Quit (Ctrl+Q)": "終了 (Ctrl+Q)",
    "Right-click for the menu": "右クリックでメニュー",
    "Loudness meter": "ラウドネスモニター",
    "Output to measure": "測定する出力",
    "Follow the Windows default output": "Windowsの既定の出力に追従",
    "Rescan devices": "デバイスを再検索",
    "Size": "表示サイズ",
    "Compact view": "小型表示",
    "Always on top": "常に手前に表示",
    "Pause": "一時停止",
    "Reset": "リセット",
    "Minimize": "最小化",
    "Quit": "終了",
}


def tr(message: str) -> str:
    """Menus and tooltips follow the system language; the display is English."""
    japanese = QLocale.system().language() == QLocale.Language.Japanese
    return JAPANESE.get(message, message) if japanese else message


def fmt(value: float) -> str:
    return "--" if math.isinf(value) else f"{value:.1f}".replace("-", "\u2212")


def whole(value: float) -> str:
    return f"{value:.0f}".replace("-", "\u2212")


def alpha(color, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(a)
    return c


def gradient(g, *stops):
    for pos, color in stops:
        g.setColorAt(pos, QColor(color))
    return g


def vertical(y0, y1, *stops):
    return gradient(QLinearGradient(0, y0, 0, y1), *stops)


def font(size: int, light: bool = False) -> QFont:
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.Light if light else QFont.Weight.Normal)
    return f


def text(p, s, x, y, size=18, color=TEXT, align=LEFT, light=False, glow=False):
    f = font(size, light)
    width = QFontMetricsF(f).horizontalAdvance(s)
    x -= width if align == RIGHT else width / 2 if align == CENTER else 0
    if glow:
        path = QPainterPath()
        path.addText(QPointF(x, y), f, s)
        for w, a in ((9, 0.07), (5, 0.10)):
            p.strokePath(path, QPen(alpha(color, a), w, j=Qt.PenJoinStyle.RoundJoin))
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QPointF(x, y), s)


def lamp(p, rect: QRectF, color, on: bool, off="#303537"):
    if on:
        for grow, a in ((5, 0.10), (2.5, 0.20)):
            r = rect.adjusted(-grow, -grow, grow, grow)
            path = QPainterPath()
            path.addRoundedRect(r, grow, grow)
            p.fillPath(path, alpha(color, a))
    p.fillRect(rect, QColor(color if on else off))


def rounded(rect: QRectF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


def soft_shadow(p, path_for, steps: int, spread: float, strength: float):
    for i in range(steps):
        p.fillPath(path_for(spread * (1 - i / steps)), QColor(0, 0, 0, int(255 * strength / steps)))


# -- the body --------------------------------------------------------------


def noise_brush() -> QBrush:
    grain = np.random.default_rng(7).normal(128, 34, (256, 256))
    grain = np.clip(grain, 0, 255).astype(np.uint8)
    image = QImage(grain.tobytes(), 256, 256, 256, QImage.Format.Format_Grayscale8)
    return QBrush(QPixmap.fromImage(image))


def paint_body(p: QPainter) -> None:
    body = QRectF(0, 0, W, H)
    soft_shadow(p, lambda s: rounded(body.adjusted(8 - s, 14 - s * 0.3, s - 8, s), 34), 22, 32, 0.75)
    shape = rounded(body, 28)
    p.fillPath(
        shape,
        vertical(0, H, (0, "#8a8c8e"), (0.008, "#505153"), (0.05, "#3b3c3e"), (0.09, "#48494b"),
                 (0.45, "#3a3b3d"), (0.74, "#343537"), (0.79, "#454648"), (0.94, "#2f3032"), (1, "#141516")),
    )
    side = gradient(QLinearGradient(0, 0, W, 0), (0, "#55ffffff"), (0.012, "#10ffffff"), (0.03, "#00000000"),
                    (0.97, "#00000000"), (1, "#90000000"))
    p.fillPath(shape, side)
    p.save()
    p.setClipPath(shape)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
    p.setOpacity(0.32)
    p.fillRect(body, noise_brush())
    p.restore()

    rim = QRectF(60, 61, 942, 553)
    p.fillPath(rounded(rim.adjusted(-1, 0, 1, 2), 11), QColor("#88898b"))
    p.fillPath(rounded(rim, 10), vertical(rim.top(), rim.bottom(), (0, "#0e0f10"), (0.05, "#222325"),
                                         (0.9, "#3c3d3f"), (0.985, "#6d6f71"), (1, "#8b8d8f")))
    p.fillPath(rounded(LCD.adjusted(-5, -5, 5, 5), 7), QColor("#030303"))

    for dy, color in ((-1, "#0c0c0d"), (1, "#77797b"), (0, "#c0c2c4")):
        f = font(20)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, 614 + dy, W, 26), Qt.AlignmentFlag.AlignCenter, "KEI-LOUDNESS")

    for x in BUTTONS.values():
        paint_button(p, x, False)

    soft_shadow(p, lambda s: ellipse(QPointF(KNOB.x(), KNOB.y() + 10), KNOB_R + s), 14, 16, 0.8)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#08090a"))
    p.drawEllipse(KNOB, KNOB_R + 4, KNOB_R + 4)
    for i in range(90):
        a = i * math.tau / 90
        light = 0.45 - 0.35 * math.sin(a)
        p.setPen(QPen(QColor.fromHslF(0.58, 0.03, 0.10 + 0.32 * light), 2))
        d = QPointF(math.cos(a), math.sin(a))
        p.drawLine(KNOB + d * (KNOB_R - 6), KNOB + d * KNOB_R)
    cap = QRadialGradient(QPointF(KNOB.x() - 3, KNOB.y() - 32), 88)
    gradient(cap, (0, "#cfd1d2"), (0.14, "#8b8d90"), (0.40, "#525456"), (0.70, "#2f3032"), (1, "#121314"))
    p.fillPath(ellipse(KNOB, KNOB_R - 8), cap)
    brushed = QConicalGradient(KNOB, 20)
    for i in range(9):
        brushed.setColorAt(i / 8, QColor(255, 255, 255, 26 if i % 2 else 0))
    p.fillPath(ellipse(KNOB, KNOB_R - 8), brushed)
    p.strokePath(ellipse(KNOB, KNOB_R - 8.5), QPen(vertical(658, 750, (0, "#d8dadb"), (0.4, "#404244"), (1, "#070808")), 1.5))

    p.setPen(QPen(QColor("#b9bcbe"), 2.4, c=Qt.PenCapStyle.RoundCap))
    p.drawArc(QRectF(POWER.x() - 9, POWER.y() - 9, 18, 18), 125 * 16, 290 * 16)
    p.drawLine(POWER + QPointF(0, -11), POWER + QPointF(0, -2))


def ellipse(c: QPointF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(c, r, r)
    return path


def paint_button(p: QPainter, x: float, pressed: bool) -> None:
    r = QRectF(x - 37, BUTTON_Y - 26, 74, 52)
    if not pressed:
        soft_shadow(p, lambda s: rounded(r.adjusted(-s, 4 - s, s, 7 + s), 25 + s), 8, 7, 0.55)
    p.fillPath(rounded(r.adjusted(-4, -3, 4, 6), 28), QColor("#66686a"))
    p.fillPath(rounded(r.adjusted(-4, -4, 4, 4), 28), QColor("#0a0a0b"))
    if pressed:
        r.adjust(1.5, 2.5, -1.5, 0.5)
    g = QRadialGradient(QPointF(x, r.top() + 6), 58)
    stops = ("#5d5f61", "#3d3f40", "#28292b", "#141516") if pressed else ("#9b9d9f", "#5a5c5e", "#353638", "#1a1b1c")
    p.fillPath(rounded(r, 24), gradient(g, *zip((0, 0.3, 0.62, 1), stops)))
    edge = vertical(r.top(), r.bottom(), (0, "#707274" if pressed else "#c6c8ca"), (0.35, "#3a3b3d"), (1, "#050505"))
    p.strokePath(rounded(r.adjusted(0.7, 0.7, -0.7, -0.7), 23), QPen(edge, 1.3))


def paint_glass(p: QPainter) -> None:
    """Reflection and inner shadow; LCD coordinates."""
    shine = QPolygonF([QPointF(0, 0), QPointF(900, 0), QPointF(900, 46), QPointF(0, 343)])
    path = QPainterPath()
    path.addPolygon(shine)
    p.fillPath(path, gradient(QLinearGradient(0, 0, 120, 340), (0, "#2cffffff"), (1, "#0effffff")))
    for x0, x1 in ((0, 16), (900, 884)):
        g = QLinearGradient(x0, 0, x1, 0)
        p.fillRect(QRectF(min(x0, x1), 0, 16, 512), gradient(g, (0, "#b0000000"), (1, "#00000000")))
    p.fillRect(QRectF(0, 0, 900, 12), vertical(0, 12, (0, "#c0000000"), (1, "#00000000")))
    p.fillRect(QRectF(0, 0, 900, 1), QColor(255, 255, 255, 40))


# -- the window ------------------------------------------------------------


class MonitorWindow(QWidget):
    def __init__(self, monitor, settings: QSettings) -> None:
        super().__init__()
        self.monitor, self.settings = monitor, settings
        self.target = int(settings.value("target", -14))
        self.dim = int(settings.value("dim", 0)) % len(DIMS)
        self.rta = settings.value("view", "radar") == "rta"
        self.compact = settings.value("compact", "false") == "true"
        self.scale = int(settings.value("scale", 75))
        self.on_top = settings.value("on_top", "false") == "true"

        self.history: deque[tuple[float, float]] = deque(maxlen=int(SWEEP * 10) - 15)
        self.reading = monitor.read()
        self.meter, self.hold, self.hold_time = [-60.0, -60.0], [-60.0, -60.0], [0.0, 0.0]
        self.bands = np.full(31, -90.0)
        self.correlation = 0.0
        self.scope_gain = 1.0
        self._last = time.monotonic()
        self._pressed: str | None = None
        self._drag = None
        self._layers: dict = {}

        self.setWindowTitle("Kei-Loudness")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("Loudness meter"))
        self._apply_flags()
        self._apply_size()
        position = settings.value("position")
        if position is not None and any(
            s.availableGeometry().contains(position + self.rect().center()) for s in self.screen().virtualSiblings()
        ):
            self.move(position)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(33)

    # -- window state --------------------------------------------------------

    def _apply_flags(self) -> None:
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowMinimizeButtonHint
        if self.on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _apply_size(self) -> None:
        self._layers.clear()
        k = self.scale / 100
        size = (440, 132) if self.compact else ((W + 2 * MARGIN) * k, (H + 2 * MARGIN) * k)
        self.setFixedSize(round(size[0]), round(size[1]))
        self.update()

    def set_scale(self, percent: int) -> None:
        self.scale = percent
        self._apply_size()

    def toggle_compact(self) -> None:
        self.compact = not self.compact
        self._apply_size()

    def toggle_on_top(self) -> None:
        self.on_top = not self.on_top
        position = self.pos()
        self._apply_flags()
        self.move(position)
        self.show()

    def closeEvent(self, event) -> None:
        for key, value in {
            "target": self.target, "dim": self.dim, "view": "rta" if self.rta else "radar",
            "compact": str(self.compact).lower(), "on_top": str(self.on_top).lower(),
            "scale": self.scale, "position": self.pos(), "device": self.monitor.wanted or "",
        }.items():
            self.settings.setValue(key, value)
        self.settings.sync()
        super().closeEvent(event)

    # -- commands ------------------------------------------------------------

    def set_target(self, value: int) -> None:
        self.target = max(-36, min(-8, value))
        self.update()

    def command(self, name: str) -> None:
        if name == "pause":
            self.monitor.set_paused(not self.monitor.paused)
        elif name == "reset":
            self.monitor.reset()
            self.history.clear()
            self.hold = [-60.0, -60.0]
        elif name == "view":
            self.rta = not self.rta
        elif name == "preset":
            i = PRESETS.index(self.target) + 1 if self.target in PRESETS else 0
            self.set_target(PRESETS[i % len(PRESETS)])
        elif name == "max":
            self.monitor.clear_max()
            self.hold = [-60.0, -60.0]
        elif name == "dim":
            self.dim = (self.dim + 1) % len(DIMS)
        elif name == "power":
            self.close()
        self.update()

    def keyPressEvent(self, event) -> None:
        K = Qt.Key
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.key() == K.Key_Q:
                self.close()
            return
        names = {K.Key_Space: "pause", K.Key_R: "reset", K.Key_T: "view", K.Key_P: "preset",
                 K.Key_M: "max", K.Key_D: "dim"}
        if event.key() in names:
            if not event.isAutoRepeat():
                self.command(names[event.key()])
        elif event.key() in (K.Key_Up, K.Key_Down):
            self.set_target(self.target + (1 if event.key() == K.Key_Up else -1))
        elif event.key() == K.Key_C and not event.isAutoRepeat():
            self.toggle_compact()
        else:
            super().keyPressEvent(event)

    def _unit(self, pos: QPointF) -> QPointF:
        return pos / (self.scale / 100) - QPointF(MARGIN, MARGIN)

    def hit(self, pos: QPointF) -> str | None:
        if self.compact:
            return None
        u = self._unit(pos)
        if math.hypot(u.x() - KNOB.x(), u.y() - KNOB.y()) <= KNOB_R + 4:
            return "knob"
        if math.hypot(u.x() - POWER.x(), u.y() - POWER.y()) <= 22:
            return "power"
        if abs(u.y() - BUTTON_Y) <= 30:
            return next((n for n, x in BUTTONS.items() if abs(u.x() - x) <= 41), None)
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._pressed = self.hit(event.position())
        if self._pressed == "knob":
            self._drag = (event.globalPosition().y(), self.target)
        elif self._pressed is None and self.windowHandle():
            self.windowHandle().startSystemMove()
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._pressed == "knob" and self._drag:
            self.set_target(self._drag[1] + round((self._drag[0] - event.globalPosition().y()) / 7))
        elif not event.buttons():
            name = self.hit(event.position())
            self.setCursor(Qt.CursorShape.SizeVerCursor if name == "knob" else
                           Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:
        name, self._pressed, self._drag = self._pressed, None, None
        if name and name != "knob" and self.hit(event.position()) == name:
            self.command(name)
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if self.compact:
            self.toggle_compact()
        else:
            self.mousePressEvent(event)

    def wheelEvent(self, event) -> None:
        if self.hit(event.position()) == "knob" and event.angleDelta().y():
            self.set_target(self.target + (1 if event.angleDelta().y() > 0 else -1))

    def event(self, event) -> bool:
        if event.type() == event.Type.ToolTip:
            tip = TIPS.get(self.hit(QPointF(event.pos())), "Right-click for the menu")
            QToolTip.showText(event.globalPos(), tr(tip), self)
            return True
        return super().event(event)

    def contextMenuEvent(self, event) -> None:
        self.build_menu().exec(event.globalPos())

    def build_menu(self) -> QMenu:
        menu = QMenu(self)

        def add(parent, label, slot, checked=None, group=None):
            action = QAction(label, parent)
            if checked is not None:
                action.setCheckable(True)
                action.setChecked(checked)
                if group:
                    group.addAction(action)
            action.triggered.connect(lambda _=False: slot())
            parent.addAction(action)

        devices = menu.addMenu(tr("Output to measure"))
        group = QActionGroup(devices)
        wanted = self.monitor.wanted
        add(devices, tr("Follow the Windows default output"), lambda: self.monitor.select(None), wanted is None, group)
        devices.addSeparator()
        for name in self.reading.devices:
            add(devices, name.replace("&", "&&"), lambda n=name: self.monitor.select(n), wanted == name, group)
        devices.addSeparator()
        add(devices, tr("Rescan devices"), lambda: self.monitor.select(self.monitor.wanted))
        sizes = menu.addMenu(tr("Size"))
        group = QActionGroup(sizes)
        for s in SCALES:
            add(sizes, f"{s}%", lambda s=s: self.set_scale(s), s == self.scale, group)
        add(menu, tr("Compact view") + "\tC", self.toggle_compact, self.compact)
        add(menu, tr("Always on top"), self.toggle_on_top, self.on_top)
        menu.addSeparator()
        add(menu, tr("Pause") + "\tSpace", lambda: self.command("pause"), self.monitor.paused)
        add(menu, tr("Reset") + "\tR", lambda: self.command("reset"))
        menu.addSeparator()
        add(menu, tr("Minimize"), self.showMinimized)
        add(menu, tr("Quit") + "\tCtrl+Q", self.close)
        return menu

    # -- animation -----------------------------------------------------------

    def tick(self) -> None:
        now = time.monotonic()
        dt, self._last = min(now - self._last, 0.5), now
        self.reading = r = self.monitor.read()
        if self.history and r.snapshot.elapsed < self.history[-1][0]:
            self.history.clear()
        self.history.extend(r.snapshot.history)
        if self.isMinimized():
            return
        live = r.state == "playing"
        for i, peak in enumerate(r.snapshot.peaks if live else (-60.0, -60.0)):
            self.meter[i] = max(peak, self.meter[i] - 20 * dt, -60.0)
            if self.meter[i] >= self.hold[i]:
                self.hold[i], self.hold_time[i] = self.meter[i], now
            elif now - self.hold_time[i] > 2:
                self.hold[i] = max(self.meter[i], self.hold[i] - 12 * dt)
        c = r.snapshot.correlation if live else None
        self.correlation += ((c or 0.0) - self.correlation) * min(1, dt * 6)
        if self.rta and not self.compact:
            bands = r.analyzer.bands(r.ring) if live else np.full(31, -90.0)
            self.bands = np.maximum(bands, self.bands - 30 * dt)
        if self.compact:
            self.update()
        else:
            self.update(self._screen_rect().toRect().adjusted(1, 1, -1, -1))

    # -- painting ------------------------------------------------------------

    def _layer(self, name: str, paint) -> QPixmap:
        dpr = self.devicePixelRatioF()
        key = (name, dpr)
        if key not in self._layers:
            pixmap = QPixmap(round(self.width() * dpr), round(self.height() * dpr))
            pixmap.setDevicePixelRatio(dpr)
            pixmap.fill(Qt.GlobalColor.transparent)
            p = QPainter(pixmap)
            self._setup(p)
            paint(p)
            p.end()
            self._layers[key] = pixmap
        return self._layers[key]

    def _setup(self, p: QPainter) -> None:
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        p.scale(self.scale / 100, self.scale / 100)
        p.translate(MARGIN, MARGIN)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        if self.compact:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
            self.paint_compact(p)
            return
        if self._screen_rect().toAlignedRect().contains(event.rect()):
            self._paint_screen(p)
            return
        p.drawPixmap(0, 0, self._layer("body", paint_body))
        self._setup(p)
        if self._pressed in BUTTONS:
            paint_button(p, BUTTONS[self._pressed], True)
        a = math.radians((self.target + 22) * 9.6 - 90)
        d = QPointF(math.cos(a), math.sin(a))
        p.setPen(QPen(QColor("#f4f5f1"), 4, c=Qt.PenCapStyle.RoundCap))
        p.drawLine(KNOB + d * 28, KNOB + d * 40)

        self._paint_screen(p)

    def _screen_rect(self) -> QRectF:
        """The LCD in window coordinates, aligned to physical pixels."""
        dpr, k = self.devicePixelRatioF(), self.scale / 100
        snap = lambda v: round(v * dpr) / dpr
        x, y = snap((LCD.x() + MARGIN) * k), snap((LCD.y() + MARGIN) * k)
        return QRectF(x, y, snap(LCD.width() * k), snap(LCD.height() * k))

    def _screen_layer(self, name: str, key, paint, base: QPixmap | None = None) -> QPixmap:
        """An LCD-sized pixmap, repainted only when `key` changes."""
        dpr = self.devicePixelRatioF()
        old = self._layers.get(name)
        if old and old[0] == (key, dpr):
            return old[1]
        if base is not None:
            pixmap = base.copy()
        else:
            rect = self._screen_rect()
            pixmap = QPixmap(round(rect.width() * dpr), round(rect.height() * dpr))
            pixmap.setDevicePixelRatio(dpr)
            pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        p.scale(self.scale / 100, self.scale / 100)
        paint(p)
        p.end()
        self._layers[name] = ((key, dpr), pixmap)
        return pixmap

    def _paint_screen(self, p: QPainter) -> None:
        r = self.reading
        rect = self._screen_rect()
        still = (self.target, self.rta, self.monitor.paused, r.device)
        base = self._screen_layer("still", still, self.paint_still)
        values = (still, r.state, r.snapshot.elapsed, r.snapshot.max_true_peak, r.snapshot.max_short_term,
                  round(self.correlation * 15), max(self.hold) > -1.0)
        slow = self._screen_layer("values", values, self.paint_values, base)
        p.resetTransform()
        p.drawPixmap(rect.topLeft(), slow)
        p.save()
        p.setClipRect(rect)
        p.translate(rect.topLeft())
        p.scale(self.scale / 100, self.scale / 100)
        if self.rta:
            self.paint_bands(p)
        self.paint_meters(p)
        self.paint_scope(p, r.state == "playing")
        p.restore()
        p.drawPixmap(rect.topLeft(), self._screen_layer("glass", self.dim, self._paint_cover))

    def _paint_cover(self, p: QPainter) -> None:
        if DIMS[self.dim]:
            p.fillRect(QRectF(0, 0, 900, 512), QColor(0, 0, 0, int(255 * DIMS[self.dim])))
        paint_glass(p)

    def _state(self) -> tuple[str, str]:
        return {
            "playing": ("PC Playback", "#2bdc5a"),
            "silent": ("No Signal", "#f0b429"),
            "paused": ("Paused", "#f0b429"),
        }.get(self.reading.state, ("No Device", "#ff3636"))

    ROWS = (("Program Loudness", "LUFS"), ("True-peak Max", "dBTP"), ("Loudness Max", "LUFS"),
            ("Loudness Range", "LU"), ("Peak to Loudness", "dB"))

    def paint_still(self, p: QPainter) -> None:
        """Everything that only changes when a control is used."""
        p.fillRect(QRectF(0, 0, 900, 512), vertical(0, 512, (0, "#111516"), (1, "#050607")))
        text(p, "Peak", 38, 27)
        text(p, "Loud", 414, 27, align=RIGHT)
        name = QFontMetricsF(font(16)).elidedText(self.reading.device, Qt.TextElideMode.ElideRight, 300)
        text(p, name, 18, 441, 16, GREY)
        p.fillRect(QRectF(455, 0, 1, 454), QColor("#24292b"))
        for i, (label, unit) in enumerate(self.ROWS):
            y = 59 + i * 65
            text(p, label, 470, y)
            text(p, unit, 610, y + 36, 18, GREY)
            p.fillRect(QRectF(480, y + 45, 184, 1), QColor("#2b3032"))
        text(p, "Correlation", 470, 392)
        text(p, "\u22121", 470, 438, 16, GREY)
        text(p, "0", 565, 438, 16, GREY, CENTER)
        text(p, "+1", 660, 438, 16, GREY, RIGHT)
        self.paint_meter_scale(p)
        self.paint_scope_frame(p)
        if self.rta:
            self.paint_rta_frame(p)
        else:
            for k in range(108):
                self._ring_led(p, k, False)
            for offset in range(-36, 19, 6):
                a = math.radians(90 + (offset + 36) * 5)
                text(p, whole(self.target + offset), 225 + 192 * math.cos(a), 228 + 192 * math.sin(a), 17, align=CENTER)

        p.fillRect(QRectF(0, 454, 900, 58), vertical(454, 512, (0, "#1d2224"), (1, "#090b0c")))
        p.fillRect(QRectF(0, 454, 900, 1), QColor("#343a3c"))
        labels = {"pause": "RUN" if self.monitor.paused else "PAUSE", "reset": "RESET",
                  "view": "RADAR" if self.rta else "RTA", "preset": "PRESET", "max": "CLR MAX", "dim": "DIM"}
        for name, label in labels.items():
            text(p, label, BUTTONS[name] - LCD.x(), 490, 21, YELLOW if name == "reset" else TEXT, CENTER)
        text(p, "Target", 450, 474, 16, GREY, CENTER)
        text(p, f"{whole(self.target)} LUFS", 450, 499, 23, align=CENTER)

    def paint_values(self, p: QPainter) -> None:
        """Readings that change with each 100 ms measurement step."""
        s = self.reading.snapshot
        live = self.reading.state == "playing"
        if not self.rta:
            self.paint_radar(p, live)
        lamp(p, QRectF(18, 14, 13, 13), "#ff3636", max(self.hold) > -1.0, "#501516")
        lamp(p, QRectF(422, 14, 13, 13), "#ff3636", live and s.short_term > self.target + 1, "#501516")
        t = int(s.elapsed + 1e-6)
        text(p, f"{t // 3600:02}:{t // 60 % 60:02}:{t % 60:02}", 440, 442, 24, align=RIGHT)
        label, color = self._state()
        lamp(p, QRectF(470, 14, 13, 13), color, True)
        text(p, label, 492, 27)
        lra = s.loudness_range if s.elapsed >= 3 else -math.inf
        for i, value in enumerate((s.integrated, s.max_true_peak, s.max_short_term, lra, s.plr)):
            text(p, fmt(value), 598, 96 + i * 65, 34, YELLOW, RIGHT, light=True, glow=True)
        c = round(self.correlation * 15)
        for i in range(31):
            v = i - 15
            color = "#ffffff" if v == 0 else "#38e0ec" if v > 0 else "#ff9d2e"
            lamp(p, QRectF(470 + i * 6.2, 404, 4.2, 13), color, v == 0 or 0 < v <= c or c <= v < 0)

    def _ring_led(self, p: QPainter, k: int, on: bool) -> None:
        offset = -36 + k / 2
        color = "#4a97ff" if offset < -6 else "#2df466" if offset < 1 else "#ffd22e"
        p.save()
        p.translate(225, 222)
        p.rotate(90 + k * 2.5)
        lamp(p, QRectF(158, -1.7, 13, 3.4), color, on, "#373b3d")
        p.restore()

    def paint_radar(self, p: QPainter, live: bool) -> None:
        c, hole, edge = QPointF(225, 222), 28.0, 148.0
        T = self.target

        def at(angle, r):
            return QPointF(c.x() + r * math.cos(angle), c.y() + r * math.sin(angle))

        def angle(t):
            return math.tau * (t % SWEEP) / SWEEP - math.pi / 2

        points = list(self.history)[::-2][::-1]  # 0.2 s steps: 1.2 degrees
        if len(points) > 1:
            fill = QRadialGradient(c, edge)
            r0 = lambda x: (hole + (edge - hole) * x) / edge
            gradient(fill, (r0(0), "#36c9dc"), (r0(0.245), "#2fc3cf"), (r0(0.255), "#20c79a"), (r0(0.495), "#1fcf86"),
                     (r0(0.505), "#16e669"), (r0(0.745), "#22fb58"), (r0(0.755), "#ffe22e"), (1, "#ff9d1e"))
            outer = [at(angle(t), max(hole, min(edge, 118 + (v - T) * 5))) for t, v in points]
            inner = [at(angle(t), hole) for t, _ in reversed(points)]
            shape = QPainterPath()
            shape.addPolygon(QPolygonF(outer + inner))
            shape.closeSubpath()
            shape.setFillRule(Qt.FillRule.WindingFill)
            for w, a in ((9, 0.10),):
                p.strokePath(shape, QPen(alpha("#16e669", a), w, j=Qt.PenJoinStyle.RoundJoin))
            p.fillPath(shape, fill)

        grid = alpha("#52829b", 0.65)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r in (58, 88, 118, 148):
            p.setPen(QPen(QColor("#8fc9ec"), 1.8) if r == 118 else QPen(grid, 1))
            p.drawEllipse(c, r, r)
        p.setPen(QPen(alpha("#52829b", 0.5), 1))
        for i in range(12):
            p.drawLine(at(i * math.pi / 6, hole), at(i * math.pi / 6, edge))
        hub = QRadialGradient(c - QPointF(6, 9), 32)
        p.fillPath(ellipse(c, hole), gradient(hub, (0, "#292d30"), (1, "#0b0d0e")))
        if points:
            a = angle(points[-1][0])
            p.setPen(QPen(QColor("#e9f5ff"), 1.8))
            p.drawLine(at(a, hole), at(a, edge))
        for i, offset in enumerate((0, -6, -12)):
            y = c.y() - 118 + i * 30
            p.fillPath(rounded(QRectF(c.x() - 37, y - 10, 34, 20), 4), QColor(5, 9, 11, 200))
            text(p, whole(T + offset), c.x() - 6, y + 6, 17, TEXT if offset else "#9fd8ff", RIGHT)

        momentary = self.reading.snapshot.momentary if live else -math.inf
        for k in range(108):
            if T - 36 + k / 2 > momentary:
                break
            self._ring_led(p, k, True)

    RTA_TOP, RTA_BOTTOM, RTA_FLOOR = 90, 372, -80

    def _rta_y(self, db: float) -> float:
        return self.RTA_TOP + (self.RTA_BOTTOM - self.RTA_TOP) * db / self.RTA_FLOOR

    def paint_rta_frame(self, p: QPainter) -> None:
        text(p, "Spectrum", 20, 62)
        text(p, "dBFS, 1/3 oct", 440, 62, 16, GREY, RIGHT)
        for db in range(0, self.RTA_FLOOR - 1, -20):
            p.fillRect(QRectF(55, self._rta_y(db), 385, 1), QColor("#2d3538"))
            text(p, whole(db), 48, self._rta_y(db) + 6, 16, GREY, RIGHT)
        for label, i in (("50", 4), ("200", 10), ("1k", 17), ("5k", 24), ("20k", 30)):
            text(p, label, 63 + i * 12.3, 396, 16, GREY, CENTER)

    def paint_bands(self, p: QPainter) -> None:
        bottom = self.RTA_BOTTOM
        fill = vertical(self.RTA_TOP, bottom, (0, "#ff5a3a"), (0.12, "#ffe22e"), (0.4, "#22fb58"), (1, "#36c9dc"))
        cells = []
        for i, level in enumerate(self.bands):
            height = bottom - self._rta_y(max(self.RTA_FLOOR, min(0, float(level))))
            cells += [QRectF(58 + i * 12.3, bottom - 5 - k * 6, 10, 4) for k in range(int(height / 6))]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fill))
        p.drawRects(cells)

    def paint_meter_scale(self, p: QPainter) -> None:
        text(p, "dBTP", 737, 27, 17, GREY, RIGHT)
        for i, name in enumerate("LR"):
            text(p, name, 779 + i * 58, 27, align=CENTER)
            for db in range(0, -60, -1):
                p.fillRect(QRectF(757 + i * 58, 44 - db * 4, 44, 2.8), QColor("#33383a"))
        for db in (0, -6, -12, -18, -24, -30, -40, -50, -60):
            text(p, whole(db), 737, 51 - db * 4, 17, align=RIGHT)
            p.fillRect(QRectF(743, 45 - db * 4, 8, 1), GREY)

    def paint_meters(self, p: QPainter) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(2):
            x, level, hold = 757 + i * 58, self.meter[i], self.hold[i]
            if level > -60:
                lit = [db for db in range(0, -60, -1) if db <= level]
                for color, part in (("#ff343b", [d for d in lit if d > -6]), ("#f0ec32", [d for d in lit if d <= -6])):
                    p.setBrush(QColor(color))
                    p.drawRects([QRectF(x, 44 - db * 4, 44, 2.8) for db in part])
            if hold > -60:
                p.fillRect(QRectF(x, 44 - min(0, hold) * 4, 44, 2.8), QColor("#ff5a5f" if hold > -6 else "#fff56b"))

    SCOPE, SCOPE_R = QPointF(795, 442), 112.0

    def paint_scope_frame(self, p: QPainter) -> None:
        c, radius = self.SCOPE, self.SCOPE_R
        p.setPen(QPen(QColor("#5c6466"), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(c.x() - radius, c.y() - radius, 2 * radius, 2 * radius), 45 * 16, 90 * 16)
        for sign in (-1, 1):
            d = QPointF(sign * math.sqrt(0.5), -math.sqrt(0.5))
            p.setPen(QPen(QColor("#2f3638"), 1))
            p.drawLine(c, c + d * radius)
            q = c + d * (radius + 14)
            text(p, "L" if sign < 0 else "R", q.x(), q.y() + 6, 17, align=CENTER)

    def paint_scope(self, p: QPainter, live: bool) -> None:
        if not live:
            return
        frames = self.reading.ring[-1600:]
        x = (frames[:, 1] - frames[:, 0]) * math.sqrt(0.5)
        y = (frames[:, 1] + frames[:, 0]) * math.sqrt(0.5)
        flip = np.where(y < 0, -1.0, 1.0)
        x, y = x * flip, y * flip
        peak = float(np.hypot(x, y).max())
        if peak < 1e-5:
            return
        gain = self.SCOPE_R * 0.96 / peak
        self.scope_gain += (gain - self.scope_gain) * (1.0 if gain < self.scope_gain else 0.08)
        # Accumulate the dots in a half-unit grid: far cheaper than drawing each.
        width, height = 400, 236
        col = np.clip((x * self.scope_gain * 2 + width / 2).astype(int), 2, width - 3)
        row = np.clip((height - 4 - y * self.scope_gain * 2).astype(int), 2, height - 3)
        hits = np.bincount(row * width + col, minlength=width * height).reshape(height, width).astype(np.float32)
        near = hits.copy()
        near[1:] += hits[:-1]
        near[:, 1:] += near[:, :-1].copy()
        glow = np.zeros_like(near)
        for dy in (-2, 0, 2):
            for dx in (-2, 0, 2):
                glow += np.roll(near, (dy, dx), (0, 1))
        a = 1.0 - np.exp(-(1.1 * near + 0.07 * glow))
        pixels = np.empty((height, width, 4), np.uint8)
        for i, channel in enumerate((YELLOW.blueF(), YELLOW.greenF(), YELLOW.redF(), 1.0)):
            pixels[..., i] = a * channel * 255
        image = QImage(pixels.tobytes(), width, height, width * 4, QImage.Format.Format_ARGB32_Premultiplied)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(self.SCOPE.x() - width / 4, self.SCOPE.y() - height / 2 + 2, width / 2, height / 2), image)

    def paint_compact(self, p: QPainter) -> None:
        s = self.reading.snapshot
        body = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.fillPath(rounded(body, 14), vertical(0, self.height(), (0, "#6b6d6f"), (0.04, "#3c3d3f"), (1, "#1c1d1e")))
        screen = body.adjusted(8, 8, -8, -8)
        p.fillPath(rounded(screen, 6), vertical(0, self.height(), (0, "#111516"), (1, "#050607")))
        label, color = self._state()
        lamp(p, QRectF(22, 21, 10, 10), color, True)
        text(p, label, 40, 31, 14)
        text(p, f"Target {whole(self.target)}", 268, 31, 14, GREY, RIGHT)
        text(p, fmt(s.integrated), 150, 86, 50, YELLOW, RIGHT, light=True, glow=True)
        text(p, "LUFS", 160, 85, 15, GREY)
        if not math.isinf(s.integrated):
            diff = s.integrated - self.target
            over = diff > 1
            text(p, ("+" if diff > 0 else "") + fmt(diff) + " LU", 268, 64, 20, "#ffb02e" if over else "#2df466", RIGHT)
        text(p, f"S {fmt(s.short_term)}   M {fmt(s.momentary)}   TP {fmt(s.max_true_peak)}", 22, 113, 14)
        for i, name in enumerate("LR"):
            y = 42 + i * 28
            text(p, name, 284, y + 14, 14)
            for k in range(30):
                db = -60 + k * 2
                on = self.meter[i] > -60 and db <= self.meter[i]
                color = "#ff343b" if db >= -6 else "#f0ec32"
                p.fillRect(QRectF(300 + k * 4, y, 3, 18), QColor(color if on else "#33383a"))
        for db in (-60, -30, 0):
            text(p, whole(db), 300 + (db + 60) * 2, 113, 12, GREY, CENTER if db else RIGHT)
