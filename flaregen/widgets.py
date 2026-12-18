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
    QSplitter,
    QSplitterHandle,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .theme import make_font, mix, qc


def _clip_round(painter: QPainter, rect: QRectF, radius: float) -> QPainterPath:
    del painter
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
        painter.drawRect(QRectF(6.0, 6.0, 12.0, 12.0))
    elif name == "restore":
        painter.drawRect(QRectF(5.2, 8.2, 10.6, 10.6))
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
        painter.drawRect(QRectF(3.8, 5.0, 16.4, 14.0))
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
        painter.drawRect(QRectF(8.4, 8.4, 11.0, 11.0))
        line((5.6, 15.4), (5.6, 5.8), (7.0, 4.6), (15.6, 4.6))
    elif name == "arrow-right":
        line((4.8, 12), (18.8, 12))
        line((13.4, 6.6), (18.8, 12), (13.4, 17.4))
    elif name == "layout":
        painter.drawRect(QRectF(3.8, 5.2, 16.4, 13.6))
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
    elif name == "chevron-right":
        line((9.2, 6.4), (14.8, 12.0), (9.2, 17.6))
    elif name == "chevron-down":
        line((6.4, 9.2), (12.0, 14.8), (17.6, 9.2))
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

_BUTTON_KINDS = ("primary", "secondary", "ghost", "outline", "amber", "danger")


class HoverButton(QPushButton):
    def __init__(
        self,
        text: str = "",
        icon: str | None = None,
        kind: str = "secondary",
        parent: QWidget | None = None,
        *,
        height: int = 32,
        pill: bool = False,
        icon_only: bool = False,
        min_width: int = 0,
        font_size: float = 12.0,
    ) -> None:
        super().__init__(text, parent)
        self._icon = icon
        self._kind = kind if kind in _BUTTON_KINDS else "secondary"
        self._pill = pill
        self._icon_only = icon_only
        self._height = height
        self._hover = 0.0
        self._pressed = False
        self._busy = False
        self._angle = 0.0
        self._min_width = min_width
        self._font = make_font(font_size, 590 if self._kind in ("primary", "amber") else 500)
        self.setFont(self._font)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(height)
        if icon_only:
            self.setFixedWidth(height)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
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
        pad = 24.0
        if self._icon:
            pad = 12.0 + 14.0 + (6.0 if self.text() else 0.0) + 12.0
        width = max(self._min_width, int(math.ceil(text_w + pad)))
        return QSize(width, self._height)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = 7.0
        border: QColor | None = None
        pressed = QColor(0, 0, 0, 46 if self._pressed else 0)

        if self._kind in ("primary", "amber"):
            bg = mix(T.ACCENT, T.ACCENT_HOVER, self._hover)
            if self._pressed:
                bg = mix(bg, T.ACCENT_DEEP, 0.55)
            border = QColor(255, 255, 255, 28)
            text_color = QColor("#ffffff")
        elif self._kind == "danger":
            base = QColor(T.DANGER)
            base.setAlpha(0)
            hover = QColor(T.DANGER)
            hover.setAlpha(220)
            bg = mix(base, hover, self._hover)
            if self._pressed:
                bg = mix(bg, QColor("#c9342c"), 0.4)
            border = QColor(T.DANGER)
            border.setAlpha(135)
            text_color = mix(T.DANGER, "#ffffff", self._hover)
        elif self._kind in ("secondary", "outline"):
            bg = mix(T.CONTROL_BG, T.CONTROL_HOVER, self._hover)
            if self._pressed:
                bg = mix(bg, "#1f1f22", 0.35)
            border = QColor(255, 255, 255, 26)
            text_color = QColor(T.TEXT)
        else:
            alpha = int(26 * self._hover + (14 if self._pressed else 0))
            bg = QColor(255, 255, 255, alpha)
            text_color = QColor(T.TEXT)

        if not self.isEnabled():
            if self._kind in ("primary", "amber"):
                bg.setAlpha(105)
                text_color.setAlpha(175)
            else:
                bg.setAlpha(0 if self._kind == "ghost" else 70)
                text_color = QColor(T.FAINT)
        elif self._busy:
            text_color.setAlpha(235)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)
        if self._pressed and self._kind not in ("ghost", "danger"):
            painter.setBrush(pressed)
            painter.drawRoundedRect(rect, radius, radius)

        if border is not None and border.alpha() > 0:
            pen = QPen(border, 1.0)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, radius, radius)

        if self.hasFocus():
            ring = QColor(T.ACCENT) if self._kind not in ("primary", "amber") else QColor("#7db8ff")
            painter.setPen(QPen(ring, 1.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1.4, 1.4, -1.4, -1.4), max(2.0, radius - 1.0), max(2.0, radius - 1.0))

        icon_size = 14.0
        fm = QFontMetricsF(self._font)
        text = self.text()
        content_w = (icon_size + (6.0 if text else 0.0)) + fm.horizontalAdvance(text)
        start_x = (rect.width() - content_w) / 2.0
        icon_rect = QRectF(start_x, (rect.height() - icon_size) / 2.0, icon_size, icon_size)
        if self._icon or self._busy:
            if self._busy:
                pen = QPen(text_color, 1.8)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                r = QRectF(icon_rect.adjusted(0.4, 0.4, -0.4, -0.4))
                painter.drawArc(r, int(-self._angle * 16), int(-110 * 16))
            else:
                draw_icon(painter, self._icon or "", icon_rect, text_color, 1.7)
        if text:
            text_x = start_x + (icon_size + 6.0 if (self._icon or self._busy) else 0.0)
            text_rect = QRectF(text_x, 0, rect.width() - text_x, rect.height())
            draw_text(painter, text_rect, text, self._font, text_color)
        painter.end()


class WinButton(HoverButton):
    """macOS traffic-light window control."""

    def __init__(self, icon: str, close: bool = False, parent: QWidget | None = None) -> None:
        super().__init__("", icon, "ghost", parent, height=28, icon_only=True)
        self._close = close
        self._danger = 0.0
        self.setFixedSize(22, 28)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._anim.setDuration(120)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        radius = 6.0
        if self._icon == "close":
            base = QColor("#ff5f57")
        elif self._icon == "minus":
            base = QColor("#febc2e")
        else:
            base = QColor("#28c840")
        if self._hover > 0.01:
            base = mix(base, "#ffffff", 0.16 * self._hover)
        painter.setPen(QPen(QColor(0, 0, 0, 70), 0.8))
        painter.setBrush(base)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        if self._hover > 0.05:
            glyph = QColor("#1c1c1e")
            glyph.setAlpha(int(235 * min(1.0, self._hover)))
            icon_rect = QRectF(cx - 5.0, cy - 5.0, 10.0, 10.0)
            draw_icon(painter, self._icon or "", icon_rect, glyph, 2.4)
        painter.end()


class _HairlineHandle(QSplitterHandle):
    def __init__(self, orientation: Qt.Orientation, parent: QSplitter) -> None:
        super().__init__(orientation, parent)
        self._hover = False
        self.setMouseTracking(True)

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        painter = QPainter(self)
        color = mix(T.BORDER, "#6e6e73", 0.55 if self._hover else 0.0)
        painter.fillRect(self.rect(), QColor(T.CANVAS_BG if self.orientation() == Qt.Orientation.Horizontal else T.CANVAS_BG))
        inset = int(getattr(self.parent(), "_inset", 0))
        if self.orientation() == Qt.Orientation.Horizontal:
            x = (self.width() - 1) // 2
            painter.fillRect(QRect(x, 0, 1, self.height()), color)
        else:
            y = (self.height() - 1) // 2
            painter.fillRect(QRect(inset, y, max(1, self.width() - inset * 2), 1), color)
        painter.end()


class HairlineSplitter(QSplitter):
    def __init__(
        self,
        orientation: Qt.Orientation,
        parent: QWidget | None = None,
        *,
        handle_width: int = 1,
        inset: int = 0,
    ) -> None:
        super().__init__(orientation, parent)
        self._inset = inset
        self._handle_width = handle_width
        self.setHandleWidth(handle_width)
        self.setChildrenCollapsible(False)

    def createHandle(self) -> QSplitterHandle:  # type: ignore[override]
        return _HairlineHandle(self.orientation(), self)


class SegmentedControl(QWidget):
    changed = Signal(int)

    def __init__(self, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items = list(items)
        self._index = 0
        self._hover = -1
        self._pad = 2.0
        self._height = 28
        self._font = make_font(10.6, 510)
        self._font_active = make_font(10.6, 630)
        fm = QFontMetricsF(self._font_active)
        widest = max((fm.horizontalAdvance(label) for label in self._items), default=80.0)
        self._seg_width = max(96.0, widest + 28.0)
        total_w = int(self._seg_width * len(items) + self._pad * 2)
        self.setFixedSize(total_w, self._height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._x = self._pad
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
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
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        idx = self._index_at(event.position().x())
        if idx != self._hover:
            self._hover = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(T.BORDER), 1.0))
        p.setBrush(QColor(T.INSET_BG))
        p.drawRoundedRect(rect, 8.0, 8.0)

        indicator = QRectF(self._x, self._pad, self._seg_width, rect.height() - 2.0 * self._pad)
        p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        p.setBrush(QColor("#4a4a4e"))
        p.drawRoundedRect(indicator.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)

        for i, label in enumerate(self._items):
            r = QRectF(self._pad + i * self._seg_width, 0.0, self._seg_width, rect.height())
            if i == self._index:
                color = QColor("#ffffff")
                font = self._font_active
            elif i == self._hover:
                color = QColor(T.TEXT_SOFT)
                font = self._font
            else:
                color = QColor(T.MUTED)
                font = self._font
            draw_text(p, r, label, font, color, Qt.AlignmentFlag.AlignCenter)
        p.end()


class StatusPill(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "idle"
        self._text = "Ready"
        self._font = make_font(9.6, 560, letter_spacing=0.1)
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
        p.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
        p.setBrush(QColor(255, 255, 255, 12))
        p.drawRoundedRect(rect, 11.0, 11.0)

        if self._state == "error":
            color = QColor(T.DANGER)
            dot = QColor(T.DANGER)
        elif self._state == "busy":
            color = QColor(T.TEXT)
            dot = QColor(T.TEXT_SOFT)
        else:
            color = QColor(T.MUTED)
            dot = QColor(T.MUTED)

        pulse = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(self._t)) if self._state == "busy" else 1.0
        dot.setAlpha(int(230 * pulse))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot)
        p.drawEllipse(QPointF(11.5, rect.center().y()), 2.8, 2.8)

        draw_text(p, QRectF(21.0, 0, rect.width() - 28.0, rect.height()), self._text, self._font, color, elide=True)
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
        self.setFixedHeight(92)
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
        bg = mix("#1d1d20", "#2a2a2e", active)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 9.0, 9.0)
        border = mix(T.BORDER, "#8e8e93", active) if not self._drag else QColor(T.TEXT_SOFT)
        pen = QPen(border, 1.0)
        pen.setStyle(Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([4.0, 3.2])
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 9.0, 9.0)

        icon_bg = QRectF(14.0, (rect.height() - 34.0) / 2.0, 34.0, 34.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, int(14 + 14 * active)))
        p.drawRoundedRect(icon_bg, 8.0, 8.0)
        icon_rect = QRectF(icon_bg.x() + 8.0, icon_bg.y() + 8.0, 18.0, 18.0)
        draw_icon(p, "import", icon_rect, mix(T.MUTED, T.TEXT, active), 1.7)

        draw_text(p, QRectF(60.0, 22.0, rect.width() - 128.0, 20.0), "Drop a lens diagram", make_font(11.8, 600), T.TEXT, elide=True)
        draw_text(p, QRectF(60.0, 43.0, rect.width() - 124.0, 20.0), "PNG or JPG · OCR reads the prescription table", make_font(9.8, 450), T.MUTED, elide=True)
        draw_text(p, QRectF(rect.width() - 64.0, 0, 54.0, rect.height()), "Browse", make_font(10.6, 590), mix(T.MUTED, T.TEXT, active), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        p.end()


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

class MetricTile(QWidget):
    def __init__(
        self,
        label: str,
        value: str = "—",
        unit: str = "",
        accent: str = T.ACCENT,
        parent: QWidget | None = None,
        *,
        flat: bool = False,
    ) -> None:
        super().__init__(parent)
        self._label = label.upper()
        self._value = value
        self._unit = unit
        self._accent = QColor(accent)
        self._flat = flat
        self._pulse = 0.0
        self._label_font = make_font(8.8, 590, letter_spacing=0.55)
        self._value_font = make_font(22.0, 610, letter_spacing=-0.45)
        self._unit_font = make_font(9.8, 480)
        self.setMinimumHeight(68)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(70)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(560)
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
        if not self._flat:
            p.setPen(QPen(QColor(mix(T.BORDER_SOFT, "#6e6e73", 0.8 * self._pulse)), 1.0))
            p.setBrush(QColor(mix(T.CARD_BG, T.CARD_BG_ALT, 0.35 * self._pulse)))
            p.drawRoundedRect(rect, 10.0, 10.0)
        elif self._pulse > 0.01:
            wash = QColor(255, 255, 255, int(14 * self._pulse))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(wash)
            path = QPainterPath()
            path.addRoundedRect(rect, 10.0, 10.0)
            p.drawPath(path)

        left = 16.0
        draw_text(p, QRectF(left, 8.0, rect.width() - left - 12.0, 17.0), self._label, self._label_font, T.MUTED, elide=True)
        draw_text(p, QRectF(left, 26.0, rect.width() - left - 8.0, rect.height() - 31.0), self._value, self._value_font, T.TEXT)
        if self._unit:
            fm = QFontMetricsF(self._value_font)
            vx = left + fm.horizontalAdvance(self._value) + 5.0
            unit_rect = QRectF(vx, 35.0, max(0.0, rect.width() - vx - 8.0), 24.0)
            draw_text(p, unit_rect, self._unit, self._unit_font, T.MUTED)
        p.end()


# ---------------------------------------------------------------------------
# Ghost cards and gallery
# ---------------------------------------------------------------------------

CARD_W = 164
CARD_H = 166
CARD_GAP = 8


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
            "pair": make_font(11.6, 620, letter_spacing=-0.15),
            "gid": make_font(8.2, 520, mono=True),
            "data": make_font(8.8, 450, mono=True),
            "gain": make_font(9.6, 610, mono=True),
            "hex": make_font(8.2, 450, mono=True),
        }
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(self._tooltip())
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(130)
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
            p.setPen(QPen(QColor(245, 245, 247, 210), 3.0))
            p.setBrush(QColor(245, 245, 247, 28))
            p.drawEllipse(QRectF(18, 18, 60, 60))
            p.end()
        return base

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
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(mix(T.BORDER_SOFT, "#6e6e73", self._hover)), 1.0))
        p.setBrush(QColor(mix(T.CARD_BG, T.CARD_BG_ALT, 0.55 * self._hover)))
        p.drawRoundedRect(rect, 10.0, 10.0)

        plate = QRectF(10.0, 10.0, CARD_W - 20.0, 64.0)
        p.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
        p.setBrush(QColor(T.PLATE))
        p.drawRoundedRect(plate.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)

        sprite_size = 52.0
        cx = plate.center().x()
        cy = plate.center().y()
        p.setOpacity(self._gain)
        target = QRectF(cx - sprite_size / 2.0, cy - sprite_size / 2.0, sprite_size, sprite_size)
        p.drawPixmap(target, self._sprite, QRectF(self._sprite.rect()))
        p.setOpacity(1.0)
        p.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(cx, plate.top() + 4.0), QPointF(cx, plate.bottom() - 4.0))
        p.drawLine(QPointF(plate.left() + 4.0, cy), QPointF(plate.right() - 4.0, cy))

        draw_text(p, QRectF(12.0, 82.0, 92.0, 18.0), self._pair, self._fonts["pair"], T.TEXT)
        draw_text(p, QRectF(102.0, 84.0, CARD_W - 114.0, 16.0), self._gid, self._fonts["gid"], T.FAINT, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        s_text = f"s {self._s:+.3f}".replace("+", "＋").replace("-", "−")
        draw_text(p, QRectF(12.0, 101.0, 92.0, 14.0), s_text, self._fonts["data"], T.MUTED)
        draw_text(p, QRectF(96.0, 101.0, CARD_W - 108.0, 14.0), f"{self._size:.2f}°", self._fonts["data"], T.MUTED, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        gain_text = f"×{self._rel:.2f}" if self._rel >= 0.005 else "×0.00"
        draw_text(p, QRectF(12.0, 117.0, 54.0, 15.0), gain_text, self._fonts["gain"], T.TEXT)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._tint)
        p.drawRoundedRect(QRectF(CARD_W - 80.0, 122.0, 7.0, 7.0), 2.0, 2.0)
        draw_text(p, QRectF(CARD_W - 69.0, 117.0, 57.0, 15.0), str(self.ghost.get("tint_hex", "#ffffff")).upper(), self._fonts["hex"], T.MUTED, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        p.drawLine(QPointF(12.0, CARD_H - 15.0), QPointF(CARD_W - 12.0, CARD_H - 15.0))
        if self._rel > 0:
            fill_w = max(3.0, (CARD_W - 24.0) * max(0.035, self._rel))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(209, 209, 214, 190))
            p.drawRoundedRect(QRectF(12.0, CARD_H - 13.0, min(CARD_W - 24.0, fill_w), 3.0), 1.5, 1.5)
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
        p.setPen(QPen(QColor(T.BORDER_SOFT), 1.0))
        p.setBrush(QColor(255, 255, 255, 4))
        p.drawRoundedRect(rect, 10.0, 10.0)
        cx = rect.center().x()
        cy = rect.center().y() - 20.0
        ring = QRectF(cx - 16.0, cy - 16.0, 32.0, 32.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.drawEllipse(ring)
        p.setPen(QPen(QColor(T.MUTED), 1.7))
        p.drawLine(QPointF(cx - 6.0, cy), QPointF(cx + 6.0, cy))
        p.drawLine(QPointF(cx, cy - 6.0), QPointF(cx, cy + 6.0))
        draw_text(p, QRectF(rect.left(), cy + 30.0, rect.width(), 22.0), "No ghosts yet", make_font(12.2, 610), T.TEXT_SOFT, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        draw_text(p, QRectF(rect.left(), cy + 53.0, rect.width(), 18.0), "Run a trace to reveal the reflections inside this lens.", make_font(10.0, 450), T.MUTED, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        p.end()


class GhostGallery(QScrollArea):
    ghost_clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.viewport().setAutoFillBackground(False)
        self._container = QWidget()
        self._container.setObjectName("ghostContainer")
        self._container.setAutoFillBackground(False)
        self._container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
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
        path = _clip_round(p, rect, 8.0)
        p.setClipPath(path)
        p.fillRect(rect, QColor(T.PLATE))

        if self._new is None:
            self._paint_placeholder(p, rect)
        else:
            if self._scaled_new is None:
                self._rescale_all()
            if self._scaled_old is not None and self._fade < 0.999:
                self._draw_scaled(p, rect, self._scaled_old, 1.0)
            self._draw_scaled(p, rect, self._scaled_new, self._fade)

        if self._busy:
            overlay = QColor(11, 11, 13, 185)
            p.fillRect(rect, overlay)
            c = rect.center()
            pen = QPen(QColor(T.TEXT), 2.0)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for i in range(4):
                alpha = 60 + int(185 * ((i - int(self._angle / 90.0)) % 4) / 3.0)
                pen.setColor(QColor(245, 245, 247, alpha))
                p.setPen(pen)
                ang = math.radians(self._angle + i * 90.0)
                p.drawLine(c + QPointF(8.0 * math.cos(ang), 8.0 * math.sin(ang)),
                           c + QPointF(15.0 * math.cos(ang), 15.0 * math.sin(ang)))

        p.setClipping(False)
        p.setPen(QPen(QColor(T.BORDER_SOFT), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 8.0, 8.0)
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
        p.setPen(QPen(QColor(255, 255, 255, 10), 1.0))
        step = 40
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
        p.setPen(QPen(QColor(245, 245, 247, 80), 1.0))
        p.drawEllipse(QPointF(c.x(), c.y() - 12.0), 24.0, 24.0)
        p.setPen(QPen(QColor(T.TEXT_SOFT), 1.8))
        p.drawLine(QPointF(c.x() - 34.0, c.y() - 12.0), QPointF(c.x() + 34.0, c.y() - 12.0))
        p.drawLine(QPointF(c.x(), c.y() - 46.0), QPointF(c.x(), c.y() + 22.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(T.TEXT))
        p.drawEllipse(QPointF(c.x(), c.y() - 12.0), 2.4, 2.4)
        draw_text(p, QRectF(rect.left(), c.y() + 32.0, rect.width(), 22.0), "Awaiting first trace", make_font(12.2, 610), T.TEXT_SOFT, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        draw_text(p, QRectF(rect.left(), c.y() + 55.0, rect.width(), 18.0), "Adjust the lens or press Run trace  ·  Ctrl R", make_font(10.0, 450), T.MUTED, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)


# ---------------------------------------------------------------------------
# Title bar, logo and toast
# ---------------------------------------------------------------------------

class ElidedLabel(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None, *, tone: str = "strong") -> None:
        super().__init__("", parent)
        self._full_text = ""
        self._tone = tone
        self.setProperty("tone", tone)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setText(text)

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = text
        super().setText(text)
        self.updateGeometry()
        self.update()

    def fullText(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:
        fm = QFontMetricsF(self.font())
        width = min(int(math.ceil(fm.horizontalAdvance(self._full_text))) + 2, 420)
        return QSize(width, int(math.ceil(fm.height())) + 2)

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetricsF(self.font())
        return QSize(40, int(math.ceil(fm.height())) + 2)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = {
            "soft": T.TEXT_SOFT,
            "muted": T.MUTED,
            "faint": T.FAINT,
            "danger": T.DANGER,
            "success": T.SUCCESS,
            "accent": T.ACCENT,
        }.get(self._tone, T.TEXT)
        draw_text(p, QRectF(self.rect()), self._full_text, self.font(), color, elide=True)
        p.end()


class _DisclosureGlyph(QWidget):
    def __init__(self, expanded: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._t = 1.0 if expanded else 0.0
        self.setFixedSize(16, 16)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(130)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def _on_anim(self, value: object) -> None:
        self._t = float(value)
        self.update()

    def set_expanded(self, expanded: bool, animate: bool = True) -> None:
        target = 1.0 if expanded else 0.0
        self._anim.stop()
        if not animate:
            self._t = target
            self.update()
            return
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(target)
        self._anim.start()


class SectionHeader(QWidget):
    """Clickable macOS-style inspector section header with a disclosure chevron."""

    toggled = Signal(bool)

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: QWidget | None = None,
        *,
        expanded: bool = True,
        right: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._expanded = expanded
        self._hover = False
        self._title = title
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAccessibleName(f"{title} section")
        self.setToolTip(f"{'Collapse' if expanded else 'Expand'} {title.lower()}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._glyph = _DisclosureGlyph(expanded, self)
        layout.addWidget(self._glyph, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        title_label = QLabel(title, self)
        title_label.setFont(make_font(12.8, 650, letter_spacing=-0.15))
        title_label.setProperty("tone", "strong")
        title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        subtitle_label = ElidedLabel(subtitle, self, tone="muted")
        subtitle_label.setFont(make_font(9.7, 450))
        title_label.setMinimumWidth(10)
        subtitle_label.setMinimumWidth(10)
        col.addWidget(title_label)
        col.addWidget(subtitle_label)
        layout.addLayout(col, 1)

        if right is not None:
            right.setParent(self)
            layout.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool, update_widgets: bool = True, animate: bool = True) -> None:
        expanded = bool(expanded)
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._glyph.set_expanded(expanded, animate=animate)
        self.setToolTip(f"{'Collapse' if expanded else 'Expand'} {self._title.lower()}")
        self.update()
        if update_widgets:
            self.toggled.emit(expanded)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.set_expanded(not self._expanded)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.set_expanded(not self._expanded)
            event.accept()
            return
        super().keyPressEvent(event)

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.0, 0.0, 0.0, 0.0)
        if self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 10))
            p.drawRoundedRect(rect.adjusted(-6.0, 0.0, 6.0, 0.0), 7.0, 7.0)
        if self.hasFocus():
            p.setPen(QPen(QColor(T.ACCENT), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-5.0, 0.5, 5.0, -0.5), 7.0, 7.0)
        p.end()


class Logo(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(24, 24)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, 23.0, 23.0)
        grad = QLinearGradient(0.0, 0.0, 0.0, 24.0)
        grad.setColorAt(0.0, QColor("#45454a"))
        grad.setColorAt(1.0, QColor("#26262a"))
        p.setBrush(grad)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.drawRoundedRect(rect, 6.0, 6.0)
        c = QPointF(12.0, 12.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(245, 245, 247, 236), 1.4))
        p.drawEllipse(c, 5.6, 5.6)
        p.setPen(QPen(QColor(245, 245, 247, 110), 1.0))
        p.drawLine(QPointF(4.2, 12.0), QPointF(19.8, 12.0))
        p.drawLine(QPointF(12.0, 4.2), QPointF(12.0, 19.8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(245, 245, 247, 240))
        p.drawEllipse(c, 1.7, 1.7)
        p.end()


class TitleBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(54)
        self._radius = 12.0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 12, 0)
        layout.setSpacing(6)

        self._close_btn = WinButton("close", close=True, parent=self)
        self._min_btn = WinButton("minus", parent=self)
        self._max_btn = WinButton("maximize", parent=self)
        for btn in (self._close_btn, self._min_btn, self._max_btn):
            layout.addWidget(btn)
        self._close_btn.setToolTip("Close")
        self._min_btn.setToolTip("Minimise")
        self._max_btn.setToolTip("Maximise")

        layout.addSpacing(10)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        self.title_label = ElidedLabel("Untitled lens", self, tone="strong")
        self.title_label.setFont(make_font(14.2, 650, letter_spacing=-0.2))
        title_col.addWidget(self.title_label)
        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(8)
        self.subtitle_label = ElidedLabel("Import a lens diagram to begin", self, tone="muted")
        self.subtitle_label.setFont(make_font(10.1, 450))
        self.status_pill = StatusPill(self)
        sub_row.addWidget(self.subtitle_label, 1)
        sub_row.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        title_col.addLayout(sub_row)
        layout.addLayout(title_col, 1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(4)
        layout.addLayout(self.actions_layout)

    def add_action(self, widget: QWidget) -> None:
        self.actions_layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        r = self._radius
        path = QPainterPath()
        path.moveTo(r, 0.0)
        path.lineTo(w - r, 0.0)
        path.quadTo(w, 0.0, w, r)
        path.lineTo(w, h)
        path.lineTo(0.0, h)
        path.lineTo(0.0, r)
        path.quadTo(0.0, 0.0, r, 0.0)
        path.closeSubpath()
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(T.TOOLBAR_BG))
        p.fillRect(QRect(0, 0, self.width(), 1), QColor(255, 255, 255, 12))
        p.fillRect(QRect(0, self.height() - 1, self.width(), 1), QColor(T.BORDER))
        p.end()

    def set_maximized(self, maximized: bool) -> None:
        self._radius = 0.0 if maximized else 12.0
        self._max_btn._icon = "restore" if maximized else "maximize"
        self._max_btn.update()
        self.update()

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
        self._max_w = 580

    def _on_anim(self, value: object) -> None:
        self._opacity = float(value)
        self.update()

    def _text_for_width(self) -> str:
        fm = QFontMetricsF(self._font)
        return fm.elidedText(self._text, Qt.TextElideMode.ElideMiddle, self._max_w - 58)

    def show_message(self, text: str, kind: str = "info", ms: int = 3400) -> None:
        self._text = text
        self._kind = kind
        fm = QFontMetricsF(self._font)
        width = min(self._max_w, int(fm.horizontalAdvance(self._text_for_width()) + 56))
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
        p.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        p.setBrush(QColor(44, 44, 46, 246))
        p.drawRoundedRect(rect, 10.0, 10.0)
        if self._kind == "error":
            color = QColor(T.DANGER)
            icon = "alert"
        elif self._kind == "success":
            color = QColor(T.SUCCESS)
            icon = "check"
        else:
            color = QColor(T.TEXT_SOFT)
            icon = "sparkle"
        icon_rect = QRectF(15.0, (rect.height() - 15.0) / 2.0, 15.0, 15.0)
        draw_icon(p, icon, icon_rect, color, 1.6)
        draw_text(p, QRectF(38.0, 0, rect.width() - 50.0, rect.height()), self._text_for_width(), self._font, T.TEXT, elide=False)
        p.end()
