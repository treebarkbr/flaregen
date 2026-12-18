"""Custom painted widgets for the Flaregen desktop studio."""

from __future__ import annotations

import math
import os

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .theme import make_font, mix, qc


def _clip_round(painter: QPainter, rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def draw_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    font: QFont,
    color: QColor | str,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    elide: bool = False,
) -> None:
    painter.setFont(font)
    painter.setPen(QColor(color))
    if elide:
        metrics = QFontMetricsF(font)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
    painter.drawText(rect, int(align), text)


# ---------------------------------------------------------------------------
# Vector icon set (24 x 24 design grid)
# ---------------------------------------------------------------------------

def draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor | str, width: float = 1.6) -> None:
    if not name:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    sx = rect.width() / 24.0
    sy = rect.height() / 24.0
    painter.translate(rect.topLeft())
    painter.scale(sx, sy)
    c = QColor(color)
    pen = QPen(c, width / max(0.001, (sx + sy) / 2.0))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    def line(*pts: tuple[float, float]) -> None:
        for a, b in zip(pts, pts[1:]):
            painter.drawLine(QPointF(*a), QPointF(*b))

    if name == "play":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(c))
        painter.drawPolygon(QPolygonF([QPointF(8.2, 5.2), QPointF(19.0, 12.0), QPointF(8.2, 18.8)]))
    elif name == "plus":
        line((12, 5), (12, 19))
        line((5, 12), (19, 12))
    elif name == "minus":
        line((5, 12), (19, 12))
    elif name == "close":
        line((6.2, 6.2), (17.8, 17.8))
        line((17.8, 6.2), (6.2, 17.8))
    elif name == "maximize":
        painter.drawRoundedRect(QRectF(6.0, 6.0, 12.0, 12.0), 1.8, 1.8)
    elif name == "restore":
        painter.drawRoundedRect(QRectF(5.2, 8.2, 10.6, 10.6), 1.6, 1.6)
        line((8.6, 5.4), (17.0, 5.4), (18.8, 7.2), (18.8, 15.2))
    elif name == "export":
        line((12, 4), (12, 15))
        line((7.6, 10.8), (12, 15), (16.4, 10.8))
        line((4.8, 15.8), (4.8, 19.2), (19.2, 19.2), (19.2, 15.8))
    elif name == "import":
        line((12, 15.5), (12, 5))
        line((7.6, 9.4), (12, 5), (16.4, 9.4))
        line((4.8, 15.8), (4.8, 19.2), (19.2, 19.2), (19.2, 15.8))
    elif name == "image":
        painter.drawRoundedRect(QRectF(3.8, 5.0, 16.4, 14.0), 2.2, 2.2)
        painter.setBrush(QBrush(c))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(8.6, 9.6), 1.35, 1.35)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        line((4.8, 16.4), (9.6, 12.0), (12.8, 14.8), (15.4, 12.2), (19.2, 15.6))
    elif name == "check":
        line((5.2, 12.6), (9.8, 17.0), (18.8, 7.2))
    elif name == "alert":
        painter.drawEllipse(QPointF(12, 12), 8.6, 8.6)
        line((12, 7.4), (12, 13.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(c))
        painter.drawEllipse(QPointF(12, 16.3), 1.1, 1.1)
    elif name == "copy":
        painter.drawRoundedRect(QRectF(8.4, 8.4, 11.0, 11.0), 1.8, 1.8)
        line((5.6, 15.4), (5.6, 5.8), (7.0, 4.6), (15.6, 4.6))
    elif name == "arrow-right":
        line((4.8, 12), (18.8, 12))
        line((13.4, 6.6), (18.8, 12), (13.4, 17.4))
    elif name == "layout":
        painter.drawRoundedRect(QRectF(3.8, 5.2, 16.4, 13.6), 2.0, 2.0)
        line((12, 5.6), (12, 18.4))
        painter.drawEllipse(QPointF(12, 12), 2.8, 2.8)
        line((4.2, 12), (9.2, 12))
        line((14.8, 12), (19.8, 12))
    elif name == "grid":
        for x in (6.4, 13.8):
            for y in (6.4, 13.8):
                painter.drawEllipse(QPointF(x + 1.9, y + 1.9), 2.3, 2.3)
    elif name == "sparkle":
        line((12, 4), (13.8, 10.2), (20, 12), (13.8, 13.8), (12, 20), (10.2, 13.8), (4, 12), (10.2, 10.2), (12, 4))
    elif name == "refresh":
        painter.drawArc(QRectF(4.6, 4.6, 14.8, 14.8), 35 * 16, 280 * 16)
        line((16.4, 4.0), (17.2, 8.0), (13.2, 8.8))
    elif name == "aperture":
        painter.drawEllipse(QPointF(12, 12), 8.4, 8.4)
        for angle in (0, 120, 240):
            rad = math.radians(angle)
            painter.drawLine(QPointF(12 + 3.2 * math.cos(rad), 12 + 3.2 * math.sin(rad)),
                             QPointF(12 + 8.4 * math.cos(rad + 0.7), 12 + 8.4 * math.sin(rad + 0.7)))
    painter.restore()


# ---------------------------------------------------------------------------
# Buttons and controls
# ---------------------------------------------------------------------------

_BUTTON_KINDS: dict[str, dict[str, str]] = {
    "primary": {"bg": "#f1f2f4", "hover": "#ffffff", "text": "#0b0c0e", "border": "#ffffff", "border_alpha": "0.10"},
    "secondary": {"bg": "rgba(255,255,255,0.055)", "hover": "rgba(255,255,255,0.09)", "text": "#e7e9ed", "border": "#ffffff", "border_alpha": "0.085"},
    "ghost": {"bg": "rgba(255,255,255,0.0)", "hover": "rgba(255,255,255,0.06)", "text": "#a9aeb7", "border": "#ffffff", "border_alpha": "0.0"},
    "outline": {"bg": "rgba(255,255,255,0.02)", "hover": "rgba(255,255,255,0.06)", "text": "#e7e9ed", "border": "#ffffff", "border_alpha": "0.11"},
    "amber": {"bg": "rgba(255,179,92,0.13)", "hover": "rgba(255,179,92,0.20)", "text": "#ffcb90", "border": "#ffb35c", "border_alpha": "0.24"},
    "danger": {"bg": "rgba(255,107,107,0.10)", "hover": "rgba(255,107,107,0.18)", "text": "#ff9a9a", "border": "#ff6b6b", "border_alpha": "0.25"},
}


class HoverButton(QPushButton):
    def __init__(
        self,
        text: str = "",
        icon: str | None = None,
        kind: str = "secondary",
        parent: QWidget | None = None,
        *,
        height: int = 34,
        pill: bool = False,
        icon_only: bool = False,
        min_width: int = 0,
        font_size: float = 12.0,
    ) -> None:
        super().__init__(text, parent)
        self._icon = icon
        self._kind = kind
        self._pill = pill
        self._icon_only = icon_only
        self._height = height
        self._hover = 0.0
        self._pressed = False
        self._busy = False
        self._angle = 0.0
        self._min_width = min_width
        self._font = make_font(font_size, 590 if kind == "primary" else 540, letter_spacing=0.05)
        self.setFont(self._font)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(height)
        if icon_only:
            self.setFixedWidth(height)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    @property
    def busy(self) -> bool:
        return self._busy

    def set_busy(self, flag: bool) -> None:
        self._busy = flag
        if flag:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 18.0) % 360.0
        self.update()

    def _on_anim(self, value: object) -> None:
        self._hover = float(value)
        self.update()

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._animate_to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._animate_to(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._pressed = False
        self.update()
        if self._busy:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(self._font)
        if self._icon_only:
            return QSize(self._height, self._height)
        text_w = fm.horizontalAdvance(self.text()) if self.text() else 0.0
        pad = 26.0
        if self._icon:
            pad = 13.0 + 15.0 + (7.0 if self.text() else 0.0) + 13.0
        width = max(self._min_width, int(math.ceil(text_w + pad)))
        return QSize(width, self._height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        spec = _BUTTON_KINDS.get(self._kind, _BUTTON_KINDS["secondary"])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0 if self._pill else min(11.0, rect.height() / 2.0)
        if self._icon_only and self._kind == "ghost":
            radius = 8.0

        bg = mix(spec["bg"], spec["hover"], self._hover)
        if self._pressed:
            bg = mix(bg, "#000000", 0.14)
        if not self.isEnabled():
            bg.setAlpha(int(bg.alpha() * 0.55))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)

        border_alpha = float(spec["border_alpha"])
        if border_alpha > 0:
            border_color = QColor(spec["border"])
            border_color.setAlpha(int(255 * border_alpha + 28 * self._hover))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(border_color, 1.0))
            painter.drawRoundedRect(rect, radius, radius)

        if self.hasFocus():
            focus = QColor(T.ACCENT)
            focus.setAlpha(110)
            painter.setPen(QPen(focus, 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), max(2.0, radius - 1.5), max(2.0, radius - 1.5))

        text_color = QColor(spec["text"])
        if not self.isEnabled():
            text_color.setAlpha(110)
        elif self._busy:
            text_color.setAlpha(205)
        icon_size = 15.0
        fm = QFontMetricsF(self._font)
        text = self.text()
        content_w = (icon_size + (7.0 if text else 0.0)) + fm.horizontalAdvance(text)
        start_x = (rect.width() - content_w) / 2.0
        icon_rect = QRectF(start_x, (rect.height() - icon_size) / 2.0, icon_size, icon_size)
        if self._icon or self._busy:
            if self._busy:
                pen = QPen(text_color, 1.8)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                r = QRectF(icon_rect.adjusted(0.6, 0.6, -0.6, -0.6))
                painter.drawArc(r, int(-self._angle * 16), int(-105 * 16))
            else:
                draw_icon(painter, self._icon or "", icon_rect, text_color, 1.65)
        if text:
            text_x = start_x + (icon_size + 7.0 if (self._icon or self._busy) else 0.0)
            text_rect = QRectF(text_x, 0, rect.width() - text_x, rect.height())
            draw_text(painter, text_rect, text, self._font, text_color)
        painter.end()


class WinButton(HoverButton):
    """Title-bar button: muted glyph, soft hover, red close hover."""

    def __init__(self, icon: str, close: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("", icon, "ghost", parent, height=30, icon_only=True)
        self._close = close
        self._danger = 0.0
        self._anim.setDuration(130)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._close and self._hover > 0:
            bg = QColor(T.DANGER)
            bg.setAlpha(int(220 * self._hover))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 8, 8)
        elif self._hover > 0:
            bg = QColor(255, 255, 255)
            bg.setAlpha(int(22 * self._hover))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 8, 8)
        color = mix("#a9aeb7", "#ffffff", self._hover)
        icon_rect = QRectF((rect.width() - 14.0) / 2.0, (rect.height() - 14.0) / 2.0, 14.0, 14.0)
        draw_icon(painter, self._icon, icon_rect, color, 1.45)
        painter.end()


class SegmentedControl(QWidget):
    changed = Signal(int)

    def __init__(self, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items = list(items)
        self._index = 0
        self._hover = -1
        self._pad = 3.0
        self._height = 34
        self._seg_width = 112.0
        self._font = make_font(11.5, 550)
        self._font_active = make_font(11.5, 610)
        fm = QFontMetricsF(self._font_active)
        widest = max((fm.horizontalAdvance(label) for label in self._items), default=80.0)
        self._seg_width = max(96.0, widest + 36.0)
        total_w = int(self._seg_width * len(items) + self._pad * 2)
        self.setFixedSize(total_w, self._height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._x = self._pad
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def index(self) -> int:
        return self._index

    def _on_anim(self, value: object) -> None:
        self._x = float(value)
        self.update()

    def set_index(self, index: int, emit: bool = False) -> None:
        index = max(0, min(len(self._items) - 1, index))
        if index == self._index:
            return
        self._index = index
        target_x = self._pad + index * self._seg_width
        self._anim.stop()
        self._anim.setStartValue(self._x)
        self._anim.setEndValue(target_x)
        self._anim.start()
        if emit:
            self.changed.emit(index)
        self.update()

    def _index_at(self, x: float) -> int:
        if x < self._pad or x > self._pad + self._seg_width * len(self._items):
            return -1
        return int((x - self._pad) / self._seg_width)

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._index_at(event.position().x())
            if idx >= 0 and idx != self._index:
                self.set_index(idx, emit=True)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        idx = self._index_at(event.position().x())
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        p.setBrush(QColor("#0b0c0e"))
        p.drawRoundedRect(rect, 10.0, 10.0)

        indicator = QRectF(self._x, self._pad, self._seg_width, rect.height() - self._pad * 2)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(QColor("#1d1f24"))
        p.drawRoundedRect(indicator, 7.5, 7.5)

        for i, label in enumerate(self._items):
            r = QRectF(self._pad + i * self._seg_width, self._pad, self._seg_width, rect.height() - self._pad * 2)
            if i == self._index:
                color = QColor(T.TEXT)
                font = self._font_active
            else:
                color = QColor("#cdd1d7" if i == self._hover else T.MUTED)
                font = self._font
            draw_text(p, r, label, font, color, Qt.AlignmentFlag.AlignCenter)
        p.end()


class StatusPill(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "idle"
        self._text = "Ready"
        self._font = make_font(10.0, 560, letter_spacing=0.15)
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self.setFixedHeight(22)

    def set_state(self, state: str, text: str) -> None:
        self._state = state
        self._text = text
        if state == "busy":
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
        self.updateGeometry()
        self.update()

    def _tick(self) -> None:
        self._t = (self._t + 0.085) % (math.pi * 2)
        self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(self._font)
        return QSize(int(fm.horizontalAdvance(self._text) + 34), 22)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._state == "ready":
            color = QColor(T.SUCCESS)
            dot = QColor(T.SUCCESS)
        elif self._state == "error":
            color = QColor(T.DANGER)
            dot = QColor(T.DANGER)
        elif self._state == "busy":
            color = QColor(T.ACCENT)
            dot = QColor(T.ACCENT)
        else:
            color = QColor(T.FAINT)
            dot = QColor(T.FAINT)
        bg = QColor(color)
        bg.setAlpha(19 if self._state != "idle" else 14)
        p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 46), 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)

        pulse = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(self._t)) if self._state == "busy" else 1.0
        cy = rect.center().y()
        glow = QColor(dot)
        glow.setAlpha(int(50 * pulse))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(14.0, cy), 5.5, 5.5)
        dot.setAlpha(int(255 * pulse))
        p.setBrush(dot)
        p.drawEllipse(QPointF(14.0, cy), 2.5, 2.5)

        text_color = mix(color, "#ffffff", 0.45)
        draw_text(p, QRectF(23.0, 0, rect.width() - 28.0, rect.height()), self._text, self._font, text_color)
        p.end()


class DropZone(QFrame):
    clicked = Signal()
    dropped = Signal(str)

    IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hover = 0.0
        self._drag = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setFixedHeight(104)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Import a lens diagram · PNG or JPG")

    def _on_anim(self, value: object) -> None:
        self._hover = float(value)
        self.update()

    def _animate(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._animate(0.0)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        md = event.mimeData()
        if md.hasUrls() and any(u.toLocalFile().lower().endswith(self.IMAGE_SUFFIXES) for u in md.urls()):
            self._drag = True
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._drag = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        md = event.mimeData()
        if md.hasUrls():
            for u in md.urls():
                path = u.toLocalFile()
                if path.lower().endswith(self.IMAGE_SUFFIXES):
                    self._drag = False
                    self.update()
                    event.acceptProposedAction()
                    self.dropped.emit(path)
                    return
        event.ignore()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        active = max(self._hover, 1.0 if self._drag else 0.0)
        bg = QColor(255, 255, 255, int(6 + 4 * active))
        if self._drag:
            bg = QColor(255, 179, 92, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 12.0, 12.0)
        border = mix("#3a3d43", "#8c6a3f", active)
        if self._drag:
            border = QColor(T.ACCENT)
        pen = QPen(border, 1.1)
        pen.setStyle(Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([4.0, 3.2])
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 12.0, 12.0)

        icon_bg = QRectF(16.0, (rect.height() - 38.0) / 2.0, 38.0, 38.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 12))
        p.drawRoundedRect(icon_bg, 11.0, 11.0)
        icon_rect = QRectF(icon_bg.x() + 10.0, icon_bg.y() + 10.0, 18.0, 18.0)
        draw_icon(p, "import", icon_rect, mix("#c9cdd4", T.ACCENT, active), 1.7)

        draw_text(p, QRectF(68.0, 24.0, rect.width() - 132.0, 20.0), "Drop a lens diagram", make_font(12.5, 600), T.TEXT)
        draw_text(p, QRectF(68.0, 44.0, rect.width() - 128.0, 20.0), "PNG or JPG · OCR reads the prescription table", make_font(10.5, 450), T.MUTED, elide=True)
        draw_text(p, QRectF(rect.width() - 76.0, 0, 62.0, rect.height()), "Browse", make_font(11.0, 600), mix(T.MUTED, T.ACCENT, active), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        p.end()


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

class MetricTile(QWidget):
    def __init__(self, label: str, value: str = "—", unit: str = "", accent: str = T.ACCENT, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label.upper()
        self._value = value
        self._unit = unit
        self._accent = QColor(accent)
        self._pulse = 0.0
        self._label_font = make_font(9.0, 620, letter_spacing=0.75)
        self._value_font = make_font(22.0, 600, letter_spacing=-0.5)
        self._unit_font = make_font(10.5, 500)
        self.setMinimumHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(78)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(620)
        self._anim.setKeyValueAt(0.0, 0.0)
        self._anim.setKeyValueAt(0.18, 1.0)
        self._anim.setKeyValueAt(1.0, 0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_pulse)

    def _on_pulse(self, value: object) -> None:
        self._pulse = float(value)
        self.update()

    def set_value(self, value: str, unit: str | None = None, *, pulse: bool = True) -> None:
        changed = value != self._value or (unit is not None and unit != self._unit)
        self._value = value
        if unit is not None:
            self._unit = unit
        if changed and pulse:
            self._anim.stop()
            self._anim.start()
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, QColor("#111215"))
        grad.setColorAt(1.0, QColor("#0d0e10"))
        p.setPen(QPen(QColor(255, 255, 255, 15), 1.0))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 13.0, 13.0)

        if self._pulse > 0.001:
            glow = QColor(self._accent)
            glow.setAlpha(int(15 * self._pulse))
            p.setPen(QPen(QColor(self._accent.red(), self._accent.green(), self._accent.blue(), int(85 * self._pulse)), 1.0))
            p.setBrush(glow)
            p.drawRoundedRect(rect, 13.0, 13.0)

        dot = QColor(self._accent)
        dot.setAlpha(215)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QPointF(15.0, 17.0), 2.3, 2.3)
        draw_text(p, QRectF(23.0, 6.0, rect.width() - 34.0, 22.0), self._label, self._label_font, "#7f858e", elide=True)

        value_color = QColor(T.TEXT)
        fm = QFontMetricsF(self._value_font)
        draw_text(p, QRectF(14.0, 27.0, rect.width() - 24.0, rect.height() - 31.0), self._value, self._value_font, value_color)
        if self._unit:
            vx = 14.0 + fm.horizontalAdvance(self._value) + 5.0
            unit_rect = QRectF(vx, 37.0, max(0.0, rect.width() - vx - 10.0), 26.0)
            draw_text(p, unit_rect, self._unit, self._unit_font, T.MUTED)
        p.end()


# ---------------------------------------------------------------------------
# Ghost cards and gallery
# ---------------------------------------------------------------------------

CARD_W = 158
CARD_H = 148
CARD_GAP = 10


class GhostCard(QWidget):
    clicked = Signal(object)

    def __init__(self, ghost: dict, run_dir: str, max_brightness: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ghost = ghost
        self._run_dir = run_dir
        self._rel = 0.0
        if max_brightness > 0:
            self._rel = max(0.0, min(1.0, float(ghost.get("brightness", 0.0)) / max_brightness))
        self._gain = 0.28 + 0.72 * (self._rel ** 0.55) if max_brightness > 0 else 0.35
        self._hover = 0.0
        self._sprite = self._build_sprite()
        self._tint = QColor(ghost.get("tint_hex", "#ffffff"))
        self._pair = str(ghost.get("pair", "—"))
        self._gid = str(ghost.get("id", ""))
        self._s = float(ghost.get("s", 0.0))
        self._size = float(ghost.get("size_deg", 0.0))
        self._fill = float(ghost.get("fill_fraction", 0.0))
        self._fonts = {
            "pair": make_font(12.5, 620, letter_spacing=-0.15),
            "gid": make_font(9.0, 560, mono=True),
            "data": make_font(9.8, 480, mono=True),
            "gain": make_font(10.5, 560, mono=True),
            "hex": make_font(9.3, 500, mono=True),
        }
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(self._tooltip())
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def _tooltip(self) -> str:
        g = self.ghost
        return (
            f"Ghost {g.get('id', '')} · surfaces {g.get('pair', '')}\n"
            f"Displacement s = {self._s:+.3f} · angular size {self._size:.2f}°\n"
            f"Brightness {g.get('brightness', 0.0):.3e} (relative energy {self._rel * 100:.1f}%)\n"
            f"Pupil fill {self._fill * 100:.0f}% · tint {g.get('tint_hex', '')}\n"
            "Click to copy the ghost JSON"
        )

    def _build_sprite(self) -> QPixmap:
        rel = str(self.ghost.get("sprite", ""))
        path = os.path.join(self._run_dir, rel) if self._run_dir and rel else ""
        base = QPixmap(path) if path else QPixmap()
        if base.isNull():
            base = QPixmap(96, 96)
            base.fill(Qt.GlobalColor.transparent)
            p = QPainter(base)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QColor(255, 255, 255, 210), 4.0))
            p.setBrush(QColor(255, 255, 255, 30))
            p.drawEllipse(QRectF(18, 18, 60, 60))
            p.end()
        tinted = QPixmap(base.size())
        tinted.fill(Qt.GlobalColor.transparent)
        p = QPainter(tinted)
        p.drawPixmap(0, 0, base)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(tinted.rect(), QColor(self.ghost.get("tint_hex", "#ffffff")))
        p.end()
        return tinted

    def _on_anim(self, value: object) -> None:
        self._hover = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.ghost)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        lift = -2.0 * self._hover
        p.translate(0.0, lift)
        rect = QRectF(0.5, 0.5, CARD_W - 1.0, CARD_H - 1.0)

        if self._hover > 0.01:
            shadow = QColor(0, 0, 0, int(70 * self._hover))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shadow)
            p.drawRoundedRect(rect.translated(0.0, 3.0).adjusted(-0.5, 0.0, 0.5, 2.0), 15.0, 15.0)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        top = mix("#121316", "#191b1f", self._hover)
        bottom = mix("#0e0f11", "#121418", self._hover)
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        p.setPen(QPen(QColor(255, 255, 255, int(17 + 25 * self._hover)), 1.0))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 14.0, 14.0)

        # a warm hairline highlight on hover
        if self._hover > 0.01:
            hl = QLinearGradient(rect.topLeft(), rect.topRight())
            hl.setColorAt(0.0, QColor(255, 179, 92, 0))
            hl.setColorAt(0.5, QColor(255, 179, 92, int(90 * self._hover)))
            hl.setColorAt(1.0, QColor(255, 179, 92, 0))
            p.setPen(QPen(QBrush(hl), 1.1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(rect.left() + 18.0, rect.top() + 0.6), QPointF(rect.right() - 18.0, rect.top() + 0.6))

        cx = CARD_W / 2.0
        sprite_size = 54.0
        sy = 10.0
        # soft colored halo behind the sprite
        glow = QColor(self._tint)
        glow.setAlpha(int((26 + 26 * self._hover) * self._gain))
        radial = QRadialGradient(QPointF(cx, sy + sprite_size / 2.0), 39.0)
        radial.setColorAt(0.0, glow)
        radial.setColorAt(1.0, QColor(glow.red(), glow.green(), glow.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(radial)
        p.drawEllipse(QPointF(cx, sy + sprite_size / 2.0), 42.0, 42.0)

        p.setOpacity(self._gain)
        target = QRectF(cx - sprite_size / 2.0, sy, sprite_size, sprite_size)
        p.drawPixmap(target, self._sprite, QRectF(self._sprite.rect()))
        p.setOpacity(1.0)

        draw_text(p, QRectF(12.0, 70.0, 92.0, 18.0), self._pair, self._fonts["pair"], T.TEXT)
        draw_text(p, QRectF(104.0, 71.0, CARD_W - 116.0, 16.0), self._gid, self._fonts["gid"], T.FAINT, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        s_text = f"s {self._s:+.3f}".replace("+", "＋").replace("-", "−")
        draw_text(p, QRectF(12.0, 89.0, 92.0, 14.0), s_text, self._fonts["data"], T.MUTED)
        draw_text(p, QRectF(96.0, 89.0, CARD_W - 108.0, 14.0), f"{self._size:.2f}°", self._fonts["data"], T.MUTED, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        gain_text = f"×{self._rel:.2f}" if self._rel >= 0.005 else "×0.00"
        draw_text(p, QRectF(12.0, 105.0, 54.0, 15.0), gain_text, self._fonts["gain"], T.TEXT_SOFT)
        dot_color = QColor(self._tint)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_color)
        p.drawEllipse(QPointF(CARD_W - 78.0, 112.5), 2.8, 2.8)
        draw_text(p, QRectF(CARD_W - 71.0, 105.0, 61.0, 15.0), str(self.ghost.get("tint_hex", "#ffffff")).upper(), self._fonts["hex"], T.MUTED, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # relative energy bar
        bar_bg = QRectF(12.0, CARD_H - 15.0, CARD_W - 24.0, 3.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 16))
        p.drawRoundedRect(bar_bg, 1.5, 1.5)
        if self._rel > 0:
            fill_w = max(3.0, bar_bg.width() * max(0.035, self._rel))
            bar = QRectF(bar_bg.x(), bar_bg.y(), min(bar_bg.width(), fill_w), bar_bg.height())
            bar_grad = QLinearGradient(bar.topLeft(), bar.topRight())
            bar_grad.setColorAt(0.0, QColor(T.ACCENT))
            bar_grad.setColorAt(1.0, self._tint)
            p.setBrush(bar_grad)
            p.drawRoundedRect(bar, 1.5, 1.5)
        p.end()


class EmptyGhosts(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 11), 1.0))
        p.setBrush(QColor(255, 255, 255, 3))
        p.drawRoundedRect(rect, 12.0, 12.0)
        cx = rect.center().x()
        cy = rect.center().y() - 18.0
        p.setPen(QPen(QColor(255, 179, 92, 90), 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), 15.0, 15.0)
        p.setPen(QPen(QColor(255, 179, 92, 46), 1.2))
        p.drawEllipse(QPointF(cx, cy), 25.0, 25.0)
        p.setPen(QPen(QColor(255, 179, 92, 20), 1.0))
        p.drawEllipse(QPointF(cx, cy), 34.0, 34.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 179, 92, 190))
        p.drawEllipse(QPointF(cx, cy), 3.0, 3.0)
        draw_text(p, QRectF(rect.left(), cy + 44.0, rect.width(), 20.0), "No ghosts yet", make_font(12.5, 600), T.TEXT_SOFT, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        draw_text(p, QRectF(rect.left(), cy + 64.0, rect.width(), 18.0), "Run a trace to reveal the reflections inside this lens.", make_font(10.5, 450), T.MUTED, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        p.end()


class GhostGallery(QScrollArea):
    ghost_clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.viewport().setStyleSheet("background: transparent;")
        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._grid = QGridLayout(self._container)
        self._grid.setContentsMargins(0, 0, 4, 2)
        self._grid.setHorizontalSpacing(CARD_GAP)
        self._grid.setVerticalSpacing(CARD_GAP)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.setWidget(self._container)
        self._cards: list[GhostCard] = []
        self._cols = 0
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def clear(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._cards.clear()
        self._cols = 0

    def set_ghosts(self, ghosts: list[dict], run_dir: str) -> None:
        self.clear()
        max_b = max((float(g.get("brightness", 0.0)) for g in ghosts), default=0.0)
        for ghost in ghosts:
            card = GhostCard(ghost, run_dir, max_b, self._container)
            card.clicked.connect(self.ghost_clicked.emit)
            self._cards.append(card)
        self._reflow(force=True)
        self.verticalScrollBar().setValue(0)

    def _column_count(self) -> int:
        width = self.viewport().width()
        if width < CARD_W + 8:
            parent = self.parentWidget()
            width = (parent.width() if parent is not None else 0) - 12
        if width < CARD_W + 8:
            width = 640
        return max(1, (width - 4 + CARD_GAP) // (CARD_W + CARD_GAP))

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        QTimer.singleShot(0, self._reflow)

    def _reflow(self, force: bool = False) -> None:
        if not self._cards:
            self._grid.setColumnStretch(0, 1)
            self._container.adjustSize()
            return
        cols = self._column_count()
        if cols == self._cols and not force:
            return
        for card in self._cards:
            self._grid.removeWidget(card)
        for c in range(max(cols, self._cols) + 1):
            self._grid.setColumnStretch(c, 0)
        for idx, card in enumerate(self._cards):
            r, c = divmod(idx, cols)
            self._grid.addWidget(card, r, c, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        rows = math.ceil(len(self._cards) / cols)
        self._container.setMinimumHeight(rows * CARD_H + max(0, rows - 1) * CARD_GAP + 2)
        self._grid.setColumnStretch(max(0, cols), 1)
        self._cols = cols
        self._container.adjustSize()

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        QTimer.singleShot(0, self._reflow)


# ---------------------------------------------------------------------------
# Preview canvas
# ---------------------------------------------------------------------------

class PreviewCanvas(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._old: QPixmap | None = None
        self._new: QPixmap | None = None
        self._scaled_old: QPixmap | None = None
        self._scaled_new: QPixmap | None = None
        self._fade = 1.0
        self._busy = False
        self._angle = 0.0
        self._mode = "layout"
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._anim = QPropertyAnimation(self, b"fade", self)
        self._anim.setDuration(280)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_fade_done)
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def get_fade(self) -> float:
        return self._fade

    def set_fade(self, value: float) -> None:
        self._fade = float(value)
        self.update()

    fade = Property(float, get_fade, set_fade)

    def _tick(self) -> None:
        self._angle = (self._angle + 14.0) % 360.0
        self.update()

    def set_busy(self, flag: bool) -> None:
        self._busy = flag
        if flag:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def set_placeholder(self) -> None:
        self._anim.stop()
        self._old = None
        self._new = None
        self._scaled_old = None
        self._scaled_new = None
        self._fade = 1.0
        self.update()

    def current_pixmap(self) -> QPixmap | None:
        return self._new

    def set_pixmap(self, pixmap: QPixmap, animate: bool = True) -> None:
        if pixmap is None or pixmap.isNull():
            return
        self._anim.stop()
        if animate and self._new is not None:
            self._old = self._new
            self._scaled_old = self._scaled_new
            self._new = pixmap
            self._scaled_new = None
            self._fade = 0.0
            self._rescale_new()
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._old = None
            self._scaled_old = None
            self._new = pixmap
            self._scaled_new = None
            self._fade = 1.0
            self._rescale_new()
        self.update()

    def _on_fade_done(self) -> None:
        self._old = None
        self._scaled_old = None
        self._fade = 1.0
        self.update()

    def _target_rect(self) -> QRectF:
        return QRectF(0.0, 0.0, max(1, self.width()), max(1, self.height()))

    def _scale_for(self, pm: QPixmap) -> QPixmap:
        dpr = self.devicePixelRatioF()
        target = self._target_rect()
        w = max(1, int(round(target.width() * dpr)))
        h = max(1, int(round(target.height() * dpr)))
        scaled = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        return scaled

    def _rescale_new(self) -> None:
        if self._new is not None:
            self._scaled_new = self._scale_for(self._new)
        else:
            self._scaled_new = None

    def _rescale_all(self) -> None:
        self._rescale_new()
        self._scaled_old = self._scale_for(self._old) if self._old is not None else None

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self._rescale_all()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())
        path = _clip_round(p, rect, 11.0)
        p.setClipPath(path)
        p.fillRect(rect, QColor("#0a0b0d"))

        if self._new is None:
            self._paint_placeholder(p, rect)
        else:
            if self._scaled_new is None:
                self._rescale_all()
            if self._scaled_old is not None and self._fade < 0.999:
                self._draw_scaled(p, rect, self._scaled_old, 1.0)
            self._draw_scaled(p, rect, self._scaled_new, self._fade)

        if self._busy:
            overlay = QColor(8, 9, 10, 110)
            p.fillRect(rect, overlay)
            c = rect.center()
            pen = QPen(QColor(T.ACCENT), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(c.x() - 13.0, c.y() - 13.0, 26.0, 26.0), int(-self._angle * 16), int(-110 * 16))

        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 11.0, 11.0)
        p.end()

    def _draw_scaled(self, p: QPainter, rect: QRectF, pm: QPixmap, opacity: float) -> None:
        if opacity <= 0.001:
            return
        dpr = pm.devicePixelRatio() or 1.0
        width = pm.width() / dpr
        height = pm.height() / dpr
        x = rect.center().x() - width / 2.0
        y = rect.center().y() - height / 2.0
        p.setOpacity(max(0.0, min(1.0, opacity)))
        p.drawPixmap(QPointF(x, y), pm)
        p.setOpacity(1.0)

    def _paint_placeholder(self, p: QPainter, rect: QRectF) -> None:
        # faint engineering grid
        p.setPen(QPen(QColor(255, 255, 255, 9), 1.0))
        step = 28
        x = rect.left() + step
        while x < rect.right():
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        y = rect.top() + step
        while y < rect.bottom():
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step
        c = rect.center()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 179, 92, 60), 1.3))
        p.drawEllipse(QPointF(c.x(), c.y() - 12.0), 30.0, 30.0)
        p.setPen(QPen(QColor(255, 179, 92, 30), 1.1))
        p.drawEllipse(QPointF(c.x(), c.y() - 12.0), 48.0, 48.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 179, 92, 170))
        p.drawEllipse(QPointF(c.x(), c.y() - 12.0), 4.0, 4.0)
        draw_text(p, QRectF(rect.left(), c.y() + 50.0, rect.width(), 20.0), "Awaiting first trace", make_font(13.0, 600), T.TEXT_SOFT, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        draw_text(p, QRectF(rect.left(), c.y() + 72.0, rect.width(), 18.0), "Adjust the lens or press Run trace  ·  Ctrl R", make_font(10.5, 450), T.MUTED, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)


# ---------------------------------------------------------------------------
# Title bar, logo and toast
# ---------------------------------------------------------------------------

class Logo(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, 27.0, 27.0)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor("#24252a"))
        grad.setColorAt(1.0, QColor("#111216"))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 8.0, 8.0)
        c = QPointF(14.0, 14.0)
        arc_pen = QPen(QColor(T.ACCENT), 1.65)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(arc_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(7.0, 7.0, 14.0, 14.0), 30 * 16, 250 * 16)
        p.setPen(QPen(QColor("#ffd9a8"), 1.65))
        p.drawArc(QRectF(10.2, 10.2, 7.6, 7.6), 30 * 16, 160 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffe6c7"))
        p.drawEllipse(c + QPointF(2.2, -0.4), 1.5, 1.5)
        p.end()


class TitleBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(56)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 0, 16, 0)
        layout.setSpacing(10)

        logo = Logo(self)
        layout.addWidget(logo)
        word = QLabel("Flaregen", self)
        word.setFont(make_font(13.0, 640, letter_spacing=-0.1))
        word.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        word.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(word)
        badge = QLabel("STUDIO", self)
        badge.setFont(make_font(8.5, 650, letter_spacing=1.2))
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedHeight(19)
        badge.setStyleSheet(
            "color: #a9aeb7; background-color: rgba(255,255,255,0.055); border: 1px solid rgba(255,255,255,0.075);"
            "border-radius: 6px; padding: 0px 6px;"
        )
        badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(badge)
        layout.addStretch(1)

        hint = QLabel("lens ghost studio", self)
        hint.setFont(make_font(10.5, 480, letter_spacing=0.1))
        hint.setStyleSheet(f"color: #5e646c; background: transparent; padding-right: 8px;")
        hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(hint)

        self._min_btn = WinButton("minus", parent=self)
        self._max_btn = WinButton("maximize", parent=self)
        self._close_btn = WinButton("close", close=True, parent=self)
        for btn in (self._min_btn, self._max_btn, self._close_btn):
            layout.addWidget(btn)
        self._min_btn.setToolTip("Minimise")
        self._max_btn.setToolTip("Maximise")
        self._close_btn.setToolTip("Close")

    def set_maximized(self, maximized: bool) -> None:
        self._max_btn._icon = "restore" if maximized else "maximize"
        self._max_btn.update()

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            self._system_moving = False
            handle = self.window().windowHandle()
            if handle is not None:
                try:
                    self._system_moving = bool(handle.startSystemMove())
                except Exception:
                    self._system_moving = False
            if self._system_moving:
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.buttons() & Qt.MouseButton.LeftButton and not getattr(self, "_system_moving", False):
            offset = getattr(self, "_drag_offset", QPoint(0, 0))
            self.window().move(event.globalPosition().toPoint() - offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win.isMaximized():
                win.showNormal()
            else:
                win.showMaximized()
            event.accept()
        super().mouseDoubleClickEvent(event)


class Toast(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._text = ""
        self._kind = "info"
        self._opacity = 0.0
        self._font = make_font(11.0, 520)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.hide()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(230)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._max_w = 560

    def _on_anim(self, value: object) -> None:
        self._opacity = float(value)
        self.update()

    def _text_for_width(self) -> str:
        fm = QFontMetricsF(self._font)
        return fm.elidedText(self._text, Qt.TextElideMode.ElideMiddle, self._max_w - 64)

    def show_message(self, text: str, kind: str = "info", ms: int = 3400) -> None:
        self._text = text
        self._kind = kind
        fm = QFontMetricsF(self._font)
        width = min(self._max_w, int(fm.horizontalAdvance(self._text_for_width()) + 66))
        self.setFixedSize(max(220, width), 40)
        self._reposition()
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(ms)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(0.0)
        self._anim.start()
        QTimer.singleShot(250, self._maybe_hide)

    def _maybe_hide(self) -> None:
        if self._opacity <= 0.01:
            self.hide()

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = int((parent.width() - self.width()) / 2)
        y = int(parent.height() - self.height() - 28)
        self.move(max(12, x), max(12, y))

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(max(0.0, min(1.0, self._opacity)))
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(QColor("#191a1f"))
        p.drawRoundedRect(rect, 12.0, 12.0)
        if self._kind == "error":
            color = QColor(T.DANGER)
            icon = "alert"
        elif self._kind == "success":
            color = QColor(T.SUCCESS)
            icon = "check"
        else:
            color = QColor(T.ACCENT)
            icon = "sparkle"
        icon_rect = QRectF(14.0, (rect.height() - 15.0) / 2.0, 15.0, 15.0)
        draw_icon(p, icon, icon_rect, color, 1.6)
        draw_text(p, QRectF(38.0, 0, rect.width() - 50.0, rect.height()), self._text_for_width(), self._font, "#e9ebef", elide=False)
        p.end()
