from __future__ import annotations

import math
import threading
from collections import deque
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..telemetry import TelemetrySnapshot
from . import theme


class GlyphButton(QAbstractButton):
    """Botón circular con iconos dibujados a mano (sin emojis)."""

    def __init__(
        self,
        glyph: str,
        size: int = 36,
        accent: str = theme.CYAN,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.glyph = glyph
        self.accent = QColor(accent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._checked_visual = False

    def sizeHint(self) -> QSize:
        return QSize(self.width(), self.height())

    def set_accent(self, value: str) -> None:
        self.accent = QColor(value)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        hovered = self.underMouse()
        if self.isChecked() or self._checked_visual:
            bg = QColor(self.accent)
            bg.setAlpha(50 if not hovered else 70)
        elif hovered:
            bg = QColor(255, 255, 255, 18)
        else:
            bg = QColor(255, 255, 255, 8)
        painter.setPen(QPen(QColor(self.accent.red(), self.accent.green(), self.accent.blue(), 70), 1))
        painter.setBrush(bg)
        painter.drawEllipse(rect)
        color = QColor(self.accent)
        if not self.isEnabled():
            color.setAlpha(80)
        elif not hovered and not self.isChecked():
            color.setAlpha(205)
        pen = QPen(color, 1.9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        s = min(self.width(), self.height())
        self._draw_glyph(painter, cx, cy, s, color)

    def _draw_glyph(self, painter: QPainter, cx: float, cy: float, s: float, color: QColor) -> None:
        glyph = self.glyph
        if glyph == "mic":
            w = s * 0.19
            h = s * 0.30
            painter.drawRoundedRect(QRectF(cx - w / 2, cy - h * 0.72, w, h), w / 2, w / 2)
            painter.drawArc(QRectF(cx - w * 0.85, cy - h * 0.28, w * 1.7, h * 1.35), 180 * 16, 180 * 16)
            painter.drawLine(QPointF(cx, cy + h * 0.58), QPointF(cx, cy + h * 0.92))
            painter.drawLine(
                QPointF(cx - w * 0.42, cy + h * 0.92),
                QPointF(cx + w * 0.42, cy + h * 0.92),
            )
        elif glyph == "send":
            path = QPainterPath(QPointF(cx - s * 0.24, cy - s * 0.18))
            path.lineTo(cx + s * 0.26, cy)
            path.lineTo(cx - s * 0.24, cy + s * 0.18)
            path.lineTo(cx - s * 0.15, cy)
            path.closeSubpath()
            painter.drawPath(path)
        elif glyph == "settings":
            for i, offset in enumerate((-1, 0, 1)):
                y = cy + offset * s * 0.17
                painter.drawLine(QPointF(cx - s * 0.22, y), QPointF(cx + s * 0.22, y))
                knob_x = cx + (-0.10 if i == 0 else 0.08 if i == 2 else 0.0) * s
                painter.setBrush(QColor(color))
                painter.drawEllipse(QPointF(knob_x, y), s * 0.045, s * 0.045)
                painter.setBrush(Qt.BrushStyle.NoBrush)
        elif glyph == "close":
            painter.drawLine(QPointF(cx - s * 0.14, cy - s * 0.14), QPointF(cx + s * 0.14, cy + s * 0.14))
            painter.drawLine(QPointF(cx + s * 0.14, cy - s * 0.14), QPointF(cx - s * 0.14, cy + s * 0.14))
        elif glyph == "minimize":
            painter.drawLine(QPointF(cx - s * 0.15, cy + s * 0.08), QPointF(cx + s * 0.15, cy + s * 0.08))
        elif glyph == "power":
            painter.drawArc(QRectF(cx - s * 0.22, cy - s * 0.22, s * 0.44, s * 0.44), 120 * 16, 300 * 16)
            painter.drawLine(QPointF(cx, cy - s * 0.25), QPointF(cx, cy - s * 0.03))
        elif glyph == "refresh":
            painter.drawArc(QRectF(cx - s * 0.19, cy - s * 0.19, s * 0.38, s * 0.38), 40 * 16, 290 * 16)
            path = QPainterPath(QPointF(cx + s * 0.20, cy - s * 0.12))
            path.lineTo(cx + s * 0.27, cy - s * 0.03)
            path.lineTo(cx + s * 0.15, cy + s * 0.01)
            painter.drawPath(path)
        elif glyph == "speaker":
            path = QPainterPath(QPointF(cx - s * 0.23, cy - s * 0.09))
            path.lineTo(cx - s * 0.12, cy - s * 0.09)
            path.lineTo(cx + s * 0.01, cy - s * 0.22)
            path.lineTo(cx + s * 0.01, cy + s * 0.22)
            path.lineTo(cx - s * 0.12, cy + s * 0.09)
            path.lineTo(cx - s * 0.23, cy + s * 0.09)
            path.closeSubpath()
            painter.drawPath(path)
            painter.drawArc(QRectF(cx - s * 0.05, cy - s * 0.18, s * 0.35, s * 0.36), -55 * 16, 110 * 16)
        elif glyph == "plus":
            painter.drawLine(QPointF(cx - s * 0.15, cy), QPointF(cx + s * 0.15, cy))
            painter.drawLine(QPointF(cx, cy - s * 0.15), QPointF(cx, cy + s * 0.15))
        elif glyph == "stop":
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(cx - s * 0.13, cy - s * 0.13, s * 0.26, s * 0.26), 3, 3)


_STATE_COLORS = {
    "idle": theme.CYAN,
    "listening": theme.AMBER,
    "thinking": theme.VIOLET,
    "speaking": theme.CYAN,
    "error": theme.RED,
}


class ArcReactor(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(260, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._state = "idle"
        self._level = 0.0
        self._target = 0.0
        self._phase = 0.0
        self._pulse = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def set_state(self, state: str) -> None:
        self._state = state if state in _STATE_COLORS else "idle"
        self.update()

    def set_level(self, level: float) -> None:
        self._target = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        self._level += (self._target - self._level) * 0.22
        speed = {"idle": 0.6, "listening": 1.5, "thinking": 3.4, "speaking": 2.1, "error": 1.0}[self._state]
        self._phase = (self._phase + speed) % 360.0
        self._pulse = (self._pulse + (0.045 if self._state in {"thinking", "speaking"} else 0.022)) % (2 * math.pi)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        base = QColor(_STATE_COLORS[self._state])
        alpha_boost = 1.0 if self._state != "idle" else 0.72
        R = side * 0.455
        pulse = (math.sin(self._pulse) + 1.0) / 2.0
        level = self._level

        # Halo exterior.
        glow = QRadialGradient(QPointF(cx, cy), R * (1.08 + level * 0.06))
        glow.setColorAt(0.0, QColor(base.red(), base.green(), base.blue(), int((26 + 34 * pulse) * alpha_boost)))
        glow.setColorAt(0.55, QColor(base.red(), base.green(), base.blue(), int(14 * alpha_boost)))
        glow.setColorAt(1.0, QColor(base.red(), base.green(), base.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), R * (1.12 + level * 0.06), R * (1.12 + level * 0.06))

        # Anillos segmentados.
        painter.save()
        painter.translate(cx, cy)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        self._ring(painter, R, 2.0, base, 20, -self._phase * 0.55, 360, 4.0, int(145 * alpha_boost))
        self._ring(painter, R * 0.89, 1.2, base, 6, self._phase * 0.9 + 25, 360, 46.0, int(90 * alpha_boost))
        self._ring(painter, R * 0.81, 2.4, base, 4, -self._phase * 1.3, 300, 10.0, int(180 * alpha_boost))
        self._ring(painter, R * 0.72, 1.0, base, 24, self._phase * 0.35, 360, 5.0, int(80 * alpha_boost))
        painter.restore()

        # Marcas radiales.
        painter.save()
        painter.translate(cx, cy)
        for angle in range(0, 360, 10):
            rad = math.radians(angle)
            long = angle % 30 == 0
            r0 = R * 1.015
            r1 = R * (1.055 if long else 1.035)
            col = QColor(base)
            col.setAlpha(int((160 if long else 70) * alpha_boost))
            painter.setPen(QPen(col, 1.2 if long else 0.8))
            painter.drawLine(
                QPointF(r0 * math.cos(rad), r0 * math.sin(rad)),
                QPointF(r1 * math.cos(rad), r1 * math.sin(rad)),
            )
        painter.restore()

        # Hexágono.
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self._phase * 0.22)
        for radius, alpha, width in ((R * 0.63, 105, 1.2), (R * 0.49, 55, 0.9)):
            poly = QPolygonF()
            for i in range(6):
                a = math.radians(60 * i - 90)
                poly.append(QPointF(radius * math.cos(a), radius * math.sin(a)))
            col = QColor(base)
            col.setAlpha(int(alpha * alpha_boost))
            painter.setPen(QPen(col, width))
            painter.drawPolygon(poly)
        painter.restore()

        # Onda radial cuando escucha/habla.
        if self._state in {"listening", "speaking"}:
            painter.save()
            painter.translate(cx, cy)
            for i in range(64):
                a = i * (360 / 64)
                mod = 0.3 + 0.7 * abs(math.sin(math.radians(a) * 3 + self._phase * 0.08))
                length = R * (0.018 + (level * 0.10 + (0.015 if self._state == "speaking" else 0)) * mod)
                rad = math.radians(a)
                col = QColor(base)
                col.setAlpha(125)
                painter.setPen(QPen(col, 1.1))
                painter.drawLine(
                    QPointF(R * 0.685 * math.cos(rad), R * 0.685 * math.sin(rad)),
                    QPointF((R * 0.685 + length) * math.cos(rad), (R * 0.685 + length) * math.sin(rad)),
                )
            painter.restore()

        # Puntos orbitales.
        painter.save()
        painter.translate(cx, cy)
        if self._state == "thinking":
            for i in range(3):
                a = math.radians(self._phase * 2.2 + i * 120)
                x, y = R * 0.40 * math.cos(a), R * 0.40 * math.sin(a)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(base.red(), base.green(), base.blue(), 220))
                painter.drawEllipse(QPointF(x, y), 3.0, 3.0)
        elif self._state in {"idle", "listening"}:
            a = math.radians(self._phase * (1.4 if self._state == "listening" else 0.5))
            x, y = R * 0.55 * math.cos(a), R * 0.55 * math.sin(a)
            col = QColor(base)
            col.setAlpha(190 if self._state == "listening" else 100)
            painter.setBrush(col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(x, y), 2.2, 2.2)
        painter.restore()

        # Núcleo.
        core_r = R * (0.185 + 0.025 * pulse + 0.03 * level)
        core_grad = QRadialGradient(QPointF(cx, cy), core_r * 2.4)
        core_grad.setColorAt(0.0, QColor(255, 255, 255, 245))
        core_grad.setColorAt(0.18, QColor(base.red(), base.green(), base.blue(), 245))
        core_grad.setColorAt(0.55, QColor(base.red(), base.green(), base.blue(), 90))
        core_grad.setColorAt(1.0, QColor(base.red(), base.green(), base.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(core_grad)
        painter.drawEllipse(QPointF(cx, cy), core_r * 2.4, core_r * 2.4)
        painter.setBrush(QColor(235, 255, 255, 245))
        painter.drawEllipse(QPointF(cx, cy), core_r * 0.62, core_r * 0.62)

        painter.setPen(QPen(QColor(base.red(), base.green(), base.blue(), 170), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), core_r * 1.22, core_r * 1.22)

        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            painter.setPen(QPen(QColor(base.red(), base.green(), base.blue(), 80), 1.0))
            painter.drawLine(
                QPointF(cx + dx * core_r * 1.45, cy + dy * core_r * 1.45),
                QPointF(cx + dx * core_r * 1.95, cy + dy * core_r * 1.95),
            )

    @staticmethod
    def _ring(
        painter: QPainter,
        radius: float,
        width: float,
        base: QColor,
        segments: int,
        offset: float,
        span: float,
        gap: float,
        alpha: int,
    ) -> None:
        col = QColor(base)
        col.setAlpha(max(10, min(255, alpha)))
        painter.setPen(QPen(col, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        step = span / segments
        rect = QRectF(-radius, -radius, radius * 2, radius * 2)
        for i in range(segments):
            start = offset + i * step + gap / 2
            end = offset + (i + 1) * step - gap / 2
            painter.drawArc(rect, int(start * 16), int((end - start) * 16))


class Waveform(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(44)
        self.setMaximumHeight(58)
        self._state = "idle"
        self._level = 0.0
        self._target = 0.0
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def set_level(self, level: float) -> None:
        self._target = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        self._level += (self._target - self._level) * 0.25
        self._phase += 0.19
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(_STATE_COLORS.get(self._state, theme.CYAN))
        if self._state == "idle":
            color.setAlpha(120)
        bars = 52
        gap = 2.4
        bar_w = max(1.8, (self.width() - gap * (bars - 1)) / bars)
        mid = self.height() / 2
        base = 0.08 + self._level * 0.72
        if self._state in {"thinking", "speaking"}:
            base += 0.11
        for i in range(bars):
            mod = 0.45 + 0.55 * abs(
                math.sin(self._phase + i * 0.42) * math.sin(self._phase * 0.63 + i * 0.13)
            )
            h = max(2.0, (self.height() * 0.42) * base * (0.35 + 0.9 * mod))
            x = i * (bar_w + gap) + bar_w / 2
            alpha = 105 + int(120 * min(1.0, mod))
            col = QColor(color)
            col.setAlpha(alpha)
            painter.setPen(QPen(col, bar_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))
        painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 28), 1))
        painter.drawLine(QPointF(0, mid), QPointF(self.width(), mid))


class Sparkline(QWidget):
    def __init__(self, color: str = theme.CYAN, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.values: deque[float] = deque(maxlen=40)
        self.color = QColor(color)
        self.setMinimumHeight(18)
        self.setMaximumHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def add_value(self, value: float | None) -> None:
        if value is None:
            return
        self.values.append(max(0.0, min(100.0, float(value))))
        self.update()

    def set_color(self, color: str) -> None:
        self.color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if len(self.values) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        values = list(self.values)
        n = len(values)
        step = w / max(1, n - 1)
        path = QPainterPath()
        path.moveTo(0, h - (values[0] / 100.0) * (h - 2) - 1)
        for i, value in enumerate(values[1:], 1):
            path.lineTo(i * step, h - (value / 100.0) * (h - 2) - 1)
        fill = QLinearGradient(0, 0, 0, h)
        fill.setColorAt(0.0, QColor(self.color.red(), self.color.green(), self.color.blue(), 45))
        fill.setColorAt(1.0, QColor(self.color.red(), self.color.green(), self.color.blue(), 0))
        fill_path = QPainterPath(path)
        fill_path.lineTo(w, h)
        fill_path.lineTo(0, h)
        fill_path.closeSubpath()
        painter.fillPath(fill_path, fill)
        glow = QPen(QColor(self.color.red(), self.color.green(), self.color.blue(), 45), 4.0)
        painter.setPen(glow)
        painter.drawPath(path)
        painter.setPen(QPen(self.color, 1.4))
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(235, 255, 255))
        painter.drawEllipse(QPointF(w - 1, h - (values[-1] / 100.0) * (h - 2) - 1), 1.8, 1.8)


class FanIndicator(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.percent: float | None = None
        self._angle = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(40)

    def set_percent(self, percent: float | None) -> None:
        self.percent = percent

    def _tick(self) -> None:
        speed = 0.8 + (self.percent or 0) * 0.16
        self._angle = (self._angle + speed) % 360
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = cy = self.width() / 2
        r = self.width() * 0.38
        col = QColor(theme.AMBER if self.percent is not None else theme.MUTED)
        if self.percent is None:
            col.setAlpha(100)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self._angle)
        painter.setPen(QPen(col, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(5):
            painter.save()
            painter.rotate(i * 72)
            path = QPainterPath(QPointF(0, -2.0))
            path.quadTo(r * 0.48, -r * 0.55, r, -r * 0.12)
            path.quadTo(r * 0.48, r * 0.08, 0, 2.0)
            path.closeSubpath()
            painter.drawPath(path)
            painter.restore()
        painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(col)
        painter.drawEllipse(QPointF(cx, cy), 2.2, 2.2)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 80), 1))
        painter.drawEllipse(QPointF(cx, cy), r * 1.25, r * 1.25)


class TelemetryCard(QWidget):
    def __init__(self, title: str, accent: str = theme.CYAN, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title_text = title
        self.accent = QColor(accent)
        self.active = False
        self.setMinimumHeight(102)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 9, 14, 8)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel(title)
        self.title_label.setFont(theme.spaced_font(8, QFont.Weight.Medium, 1.8, "Bahnschrift"))
        self.title_label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        top.addWidget(self.title_label)
        top.addStretch(1)
        self.fan = FanIndicator() if title.upper() == "VENTILADORES" else None
        if self.fan:
            top.addWidget(self.fan)
        layout.addLayout(top)
        value_row = QHBoxLayout()
        value_row.setContentsMargins(0, 0, 0, 0)
        value_row.setSpacing(4)
        self.value_label = QLabel("—")
        self.value_label.setFont(theme.font(21, QFont.Weight.DemiBold, "Bahnschrift"))
        self.value_label.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
        value_row.addWidget(self.value_label, 0, Qt.AlignmentFlag.AlignBottom)
        self.unit_label = QLabel("")
        self.unit_label.setFont(theme.spaced_font(8, QFont.Weight.Medium, 1.0, "Bahnschrift"))
        self.unit_label.setStyleSheet(f"color: {theme.MUTED}; background: transparent; padding-bottom: 3px;")
        value_row.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        layout.addLayout(value_row)
        self.sub_label = QLabel("SENSOR NO DISPONIBLE")
        self.sub_label.setFont(theme.mono_font(8))
        self.sub_label.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        layout.addWidget(self.sub_label)
        self.spark = Sparkline(accent)
        layout.addWidget(self.spark)

    def set_active(self, active: bool) -> None:
        self.active = active
        self.update()

    def update_metrics(
        self,
        primary: str,
        unit: str,
        secondary: str,
        history_value: float | None,
        fan_percent: float | None = None,
        accent: str | None = None,
    ) -> None:
        self.value_label.setText(primary)
        self.unit_label.setText(unit)
        self.sub_label.setText(secondary)
        self.spark.add_value(history_value)
        if accent:
            self.accent = QColor(accent)
            self.spark.set_color(accent)
        if self.fan:
            self.fan.set_percent(fan_percent)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath()
        cut = 11
        path.moveTo(1, 8)
        path.quadTo(1, 1, 8, 1)
        path.lineTo(w - cut, 1)
        path.lineTo(w - 1, cut)
        path.lineTo(w - 1, h - 8)
        path.quadTo(w - 1, h - 1, w - 8, h - 1)
        path.lineTo(8, h - 1)
        path.quadTo(1, h - 1, 1, h - 8)
        path.closeSubpath()
        fill = QLinearGradient(0, 0, 0, h)
        fill.setColorAt(0.0, QColor(9, 30, 43, 215))
        fill.setColorAt(1.0, QColor(5, 18, 28, 205))
        painter.setBrush(fill)
        border = QColor(self.accent)
        border.setAlpha(100 if self.active else 42)
        painter.setPen(QPen(border, 1.0))
        painter.drawPath(path)
        acc = QColor(self.accent)
        acc.setAlpha(220 if self.active else 90)
        painter.setPen(QPen(acc, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(1, 17), QPointF(1, h - 18))
        # Esquinas técnicas.
        painter.setPen(QPen(QColor(acc.red(), acc.green(), acc.blue(), 80), 1.0))
        painter.drawLine(QPointF(w - 36, 1), QPointF(w - cut - 3, 1))
        painter.drawLine(QPointF(w - 1, cut + 4), QPointF(w - 1, cut + 18))


class ChatView(QScrollArea):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setStyleSheet("background: transparent;")
        self._inner = QWidget()
        self._inner.setStyleSheet("background: transparent;")
        self._layout = QVBoxLayout(self._inner)
        self._layout.setContentsMargins(2, 4, 2, 4)
        self._layout.setSpacing(9)
        self._layout.addStretch(1)
        self.setWidget(self._inner)
        self._messages: list[QWidget] = []
        self.assistant_name = "OSIRIS"

    def add_message(self, role: str, text: str) -> None:
        role = role.lower()
        if role == "system":
            label = QLabel(text)
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFont(theme.font(8.5))
            label.setStyleSheet(f"color: {theme.MUTED_DARK}; padding: 2px 12px; background: transparent;")
            self._layout.insertWidget(self._layout.count() - 1, label)
            self._messages.append(label)
            self._trim()
            QTimer.singleShot(20, self.scroll_to_bottom)
            return

        is_user = role == "user"
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        bubble = QFrame()
        bubble.setObjectName("ChatBubble")
        bubble.setMaximumWidth(455)
        bubble.setStyleSheet(
            f"""
            QFrame#ChatBubble {{
                background-color: {'rgba(30, 86, 100, 150)' if is_user else 'rgba(8, 31, 44, 190)'};
                border: 1px solid {'rgba(88, 230, 255, 100)' if is_user else 'rgba(50, 115, 135, 90)'};
                border-radius: 10px;
            }}
            QLabel {{ background: transparent; }}
            """
        )
        b_layout = QVBoxLayout(bubble)
        b_layout.setContentsMargins(12, 7, 12, 8)
        b_layout.setSpacing(2)
        meta = QLabel(("TÚ" if is_user else self.assistant_name) + "   ·   " + datetime.now().strftime("%H:%M"))
        meta.setFont(theme.spaced_font(7.5, QFont.Weight.DemiBold, 1.6, "Bahnschrift"))
        meta.setStyleSheet(f"color: {theme.CYAN if not is_user else theme.AMBER}; background: transparent;")
        b_layout.addWidget(meta)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setFont(theme.font(9.5))
        body.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
        body.setMaximumWidth(430)
        b_layout.addWidget(body)
        if is_user:
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch(1)
        self._layout.insertWidget(self._layout.count() - 1, container)
        self._messages.append(container)
        self._trim()
        QTimer.singleShot(20, self.scroll_to_bottom)

    def add_error(self, text: str) -> None:
        label = QLabel("⚠  " + text)
        label.setWordWrap(True)
        label.setFont(theme.font(9))
        label.setStyleSheet(
            f"color: {theme.RED}; background: rgba(70, 12, 22, 120); "
            f"border: 1px solid rgba(255, 101, 120, 80); border-radius: 7px; padding: 7px 9px;"
        )
        self._layout.insertWidget(self._layout.count() - 1, label)
        self._messages.append(label)
        self._trim()
        QTimer.singleShot(20, self.scroll_to_bottom)

    def _trim(self) -> None:
        while len(self._messages) > 36:
            widget = self._messages.pop(0)
            self._layout.removeWidget(widget)
            widget.deleteLater()

    def scroll_to_bottom(self) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def clear_chat(self) -> None:
        for widget in self._messages:
            self._layout.removeWidget(widget)
            widget.deleteLater()
        self._messages.clear()


class StatusPill(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = "EN ESPERA"
        self._color = QColor(theme.CYAN_SOFT)
        self.setFixedHeight(26)
        self.setMinimumWidth(124)
        self._pulse = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(70)

    def set_status(self, text: str, color: str) -> None:
        self._text = text.upper()
        self._color = QColor(color)
        self.update()

    def _tick(self) -> None:
        self._pulse = (self._pulse + 0.1) % (math.pi * 2)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        painter.setPen(QPen(QColor(self._color.red(), self._color.green(), self._color.blue(), 80), 1))
        painter.setBrush(QColor(8, 27, 39, 160))
        painter.drawRoundedRect(rect, 13, 13)
        pulse = (math.sin(self._pulse) + 1) / 2
        glow = QColor(self._color)
        glow.setAlpha(int(90 + 120 * pulse))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(14, self.height() / 2), 4.0, 4.0)
        painter.setPen(QPen(self._color, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(14, self.height() / 2), 5.5, 5.5)
        painter.setPen(QColor(theme.TEXT))
        f = theme.spaced_font(7.5, QFont.Weight.DemiBold, 1.8, "Bahnschrift")
        painter.setFont(f)
        painter.drawText(
            QRectF(26, 0, self.width() - 32, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._text,
        )


class HeaderBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dragging = False
        self._offset = None
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._offset = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging and self._offset is not None:
            self.window().move(event.globalPosition().toPoint() - self._offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._offset = None
        super().mouseReleaseEvent(event)
