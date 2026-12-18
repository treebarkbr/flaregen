"""Flaregen native desktop studio (PySide6)."""

from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time
import traceback
from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QThread,
    QTimer,
    QUrl,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStackedWidget,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .analysis import analyze, default_export_root
from .coatings import COATING_PRESETS
from .optics import (
    SCHOTT_CATALOG,
    LensError,
    normalize_config,
    normalize_coating_stack,
    normalize_radius,
)
from .lens_library_dialog import LensLibraryDialog
from .segmentation_dialog import SegmentationDialog
from .opticalbench import OpticalBenchError, load_entry
from .parser import ParseError, parse_diagram
from .presets import get_preset, get_presets
from .theme import make_font
from .widgets import (
    DropZone,
    EmptyGhosts,
    GhostGallery,
    HoverButton,
    Logo,
    MetricTile,
    PreviewCanvas,
    SegmentedControl,
    StatusPill,
    TitleBar,
    Toast,
    WinButton,
    draw_icon,
)

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
COATING_CHOICES = [
    ("Default", ""),
    ("Uncoated", "uncoated"),
    ("MgF₂", "mgf2"),
    ("SiO₂", "sio2"),
    ("Broadband AR", "ar_stack"),
    ("Custom stack", "custom"),
]
TABLE_COATING_CHOICES = [
    ("Default", ""),
    ("Uncoated", "uncoated"),
    ("MgF₂", "mgf2"),
    ("SiO₂", "sio2"),
    ("AR stack", "ar_stack"),
    ("Custom", "custom"),
]

COATING_SHORT = {
    "uncoated": "Uncoated",
    "mgf2": "MgF₂ single layer",
    "sio2": "SiO₂ single layer",
    "ar_stack": "Broadband AR",
    "custom": "Custom stack",
}
GLASS_DETAIL_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class _GlassItemDelegate(QStyledItemDelegate):
    """Show glass name only in the closed field, with nd/Vd in the popup."""

    def initStyleOption(self, option, index) -> None:  # type: ignore[no-untyped-def]
        super().initStyleOption(option, index)
        detail = index.data(GLASS_DETAIL_ROLE)
        if detail:
            option.text = str(detail)


IRIS_KEYS = ("blades", "rotation_deg", "roundness", "edge_softness")


def _fmt_config(value: Any) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(f):
        return str(value)
    if f == int(f):
        return str(int(f))
    return f"{f:.4g}"


def _fmt_model(value: float | None) -> str:
    if value is None:
        return "∞"
    f = float(value)
    if not math.isfinite(f):
        return "∞"
    if f == 0:
        return "0"
    text = f"{f:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _parse_number(text: str) -> float:
    cleaned = text.strip().replace("−", "-").replace("–", "-").replace(",", ".")
    if not cleaned:
        raise ValueError("Enter a number")
    value = float(cleaned)
    if not math.isfinite(value):
        raise ValueError("Enter a finite number")
    return value


class RootFrame(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._radius = 18.0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)

    def set_radius(self, radius: float) -> None:
        self._radius = radius
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        path = QPainterPath()
        if self._radius > 0.5:
            path.addRoundedRect(rect, self._radius, self._radius)
        else:
            path.addRect(rect)
        p.setClipPath(path)

        base = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        base.setColorAt(0.0, QColor("#0c0d10"))
        base.setColorAt(0.45, QColor("#090a0c"))
        base.setColorAt(1.0, QColor("#070809"))
        p.fillRect(rect, base)

        # quiet warm light spilling from the top-right, like a lens catching a lamp
        glow = QRadialGradient(QPointF(rect.width() * 0.80, -rect.height() * 0.18), rect.width() * 0.62)
        glow.setColorAt(0.0, QColor(255, 179, 92, 26))
        glow.setColorAt(0.45, QColor(255, 143, 92, 8))
        glow.setColorAt(1.0, QColor(255, 143, 92, 0))
        p.fillRect(rect, glow)

        cool = QRadialGradient(QPointF(rect.width() * 0.08, rect.height() * 1.08), rect.width() * 0.48)
        cool.setColorAt(0.0, QColor(95, 212, 255, 10))
        cool.setColorAt(1.0, QColor(95, 212, 255, 0))
        p.fillRect(rect, cool)

        # hairline top highlight inside the border
        highlight = QLinearGradient(rect.topLeft(), rect.topRight())
        highlight.setColorAt(0.0, QColor(255, 255, 255, 0))
        highlight.setColorAt(0.35, QColor(255, 255, 255, 34))
        highlight.setColorAt(0.65, QColor(255, 255, 255, 22))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(highlight, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(rect.left() + 18.0, rect.top() + 0.6, rect.right() - 18.0, rect.top() + 0.6)

        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._radius > 0.5:
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius)
        else:
            p.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        p.end()


class StopToggle(QWidget):
    toggled = Signal()

    def __init__(self, checked: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._hover = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Aperture stop · exactly one surface defines the iris")

    def enterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.toggled.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        if self._checked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(c, 7.5, 7.5)
            p.setBrush(QColor("#15100a"))
            p.drawEllipse(c, 2.9, 2.9)
        else:
            p.setBrush(QColor(255, 255, 255, 10 if self._hover else 4))
            p.setPen(QPen(QColor(255, 255, 255, 72 if self._hover else 38), 1.25))
            p.drawEllipse(c, 6.6, 6.6)
        p.end()


class FieldRow(QWidget):
    def __init__(self, label: str, widget: QWidget, label_width: int = 90, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        lab = QLabel(label, self)
        lab.setFont(make_font(10.5, 480))
        lab.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        lab.setFixedWidth(label_width)
        lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(lab)
        layout.addWidget(widget, 1)


class AnalysisWorker(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, lens: dict[str, Any], config: dict[str, Any], out_root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lens = lens
        self._config = config
        self._out_root = out_root

    def run(self) -> None:
        try:
            result = analyze(self._lens, self._config, out_root=self._out_root, progress=self.progress.emit)
        except Exception as exc:  # noqa: BLE001
            if os.environ.get("FLAREGEN_DEBUG"):
                traceback.print_exc()
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(result)


class ParseWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = path

    def run(self) -> None:
        try:
            parsed = parse_diagram(self._path)
        except Exception as exc:  # noqa: BLE001
            if os.environ.get("FLAREGEN_DEBUG"):
                traceback.print_exc()
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(parsed)


class LibraryLoadWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, filename: str, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._filename = filename
        self._title = title

    def run(self) -> None:
        try:
            entry = load_entry(self._filename, self._title)
        except Exception as exc:  # noqa: BLE001
            if os.environ.get("FLAREGEN_DEBUG"):
                traceback.print_exc()
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(entry)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)
        self.setMinimumSize(1100, 700)

        self.lens: dict[str, Any] = {}
        self.config: dict[str, Any] = {}
        self.rev = 0
        self._preset_id: str | None = "double-gauss-f5"
        self._custom_preset_label: str | None = None
        self._building_table = False
        self._syncing_controls = False
        self._busy_run = False
        self._parsing = False
        self._restart_requested = False
        self._closing = False
        self._run_thread: AnalysisWorker | None = None
        self._parse_thread: ParseWorker | None = None
        self._library_thread: LibraryLoadWorker | None = None
        self._loading_library = False
        self._last_outcome: tuple[str, Any, int] | None = None
        self._last_parse: dict[str, Any] | None = None
        self._last_library: tuple[str, Any, str] | None = None
        self._run_started_at = 0.0
        self._run_started_rev = 0
        self._last_error_toast = ""
        self._current_result: dict[str, Any] | None = None
        self._pixmaps: dict[str, QPixmap | None] = {"layout": None, "sheet": None}
        self._mode = "layout"
        self._export_dir: Path | None = None

        self._outer_layout: QVBoxLayout
        self._build_ui()
        self._connect_shortcuts()
        self._load_preset("double-gauss-f5", auto_run=False)
        self._run_timer = QTimer(self)
        self._run_timer.setSingleShot(True)
        self._run_timer.timeout.connect(self._on_run_timer)

        self._toast = Toast(self.root)
        self._grip = QSizeGrip(self.root)
        self._grip.setFixedSize(18, 18)
        self._grip.setStyleSheet("QSizeGrip { background: transparent; border: none; width: 18px; height: 18px; }")
        self._grip.setToolTip("Drag to resize")

        self.set_maximized_state(False)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("central")
        central.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(0)
        self._outer_layout = outer

        self.root = RootFrame(central)
        outer.addWidget(self.root)
        self._shadow = QGraphicsDropShadowEffect(self.root)
        self._shadow.setBlurRadius(38.0)
        self._shadow.setOffset(0.0, 9.0)
        self._shadow.setColor(QColor(0, 0, 0, 205))
        self.root.setGraphicsEffect(self._shadow)

        root_layout = QVBoxLayout(self.root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.titlebar = TitleBar(self.root)
        root_layout.addWidget(self.titlebar)
        self.titlebar._min_btn.clicked.connect(self.showMinimized)
        self.titlebar._max_btn.clicked.connect(self._toggle_max)
        self.titlebar._close_btn.clicked.connect(self.close)

        content = QWidget(self.root)
        content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        root_layout.addWidget(content, 1)
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(20, 4, 20, 20)
        content_layout.setSpacing(16)

        content_layout.addWidget(self._build_sidebar(content), 0)
        content_layout.addWidget(self._build_main_column(content), 1)

    def _build_sidebar(self, parent: QWidget) -> QWidget:
        scroll = QScrollArea(parent)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFixedWidth(534)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")

        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 8, 4)
        layout.setSpacing(14)
        scroll.setWidget(inner)

        layout.addWidget(self._build_prescription_card(inner))
        layout.addWidget(self._build_controls_card(inner))
        layout.addWidget(self._build_import_card(inner))
        layout.addStretch(1)
        return scroll

    def _card(self, parent: QWidget) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(parent)
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(12)
        return card, lay

    def _card_header(self, title: str, subtitle: str, parent: QWidget, right: QWidget | None = None) -> QWidget:
        wrap = QWidget(parent)
        wrap.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        h = QHBoxLayout(wrap)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        t = QLabel(title, wrap)
        t.setFont(make_font(14.5, 625, letter_spacing=-0.15))
        t.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        s = QLabel(subtitle, wrap)
        s.setFont(make_font(10.5, 450))
        s.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        s.setMinimumWidth(10)
        col.addWidget(t)
        col.addWidget(s)
        h.addLayout(col, 1)
        if right is not None:
            h.addWidget(right, 0, Qt.AlignmentFlag.AlignTop)
        return wrap

    def _build_prescription_card(self, parent: QWidget) -> QWidget:
        card, lay = self._card(parent)

        self.preset_combo = QComboBox(card)
        self.preset_combo.setFixedWidth(260)
        self.preset_combo.setFixedHeight(30)
        self.preset_combo.setFont(make_font(10.5, 520))
        self.preset_combo.setToolTip("Built-in lens starting points")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        lay.addWidget(self._card_header("Prescription", "S1–S11 · click any cell to edit", card, self.preset_combo))

        self.table = QTableWidget(0, 8, card)
        self.table.setFont(make_font(11.5, 480))
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setFixedHeight(27)
        self.table.horizontalHeader().setFont(make_font(9.4, 620, letter_spacing=0.5))
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionsClickable(False)
        self.table.setCornerButtonEnabled(False)
        self.table.setWordWrap(False)
        self.table.setMouseTracking(False)
        headers = ["#", "R", "T", "Glass", "Ø", "Stop", "Coating", ""]
        for col, text in enumerate(headers):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setHorizontalHeaderItem(col, item)
        widths = [24, 68, 54, -1, 46, 34, 100, 26]
        head = self.table.horizontalHeader()
        head.setMinimumSectionSize(24)
        for col, width in enumerate(widths):
            if width < 0:
                head.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                head.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(col, width)
        self.table.verticalHeader().setDefaultSectionSize(35)
        lay.addWidget(self.table)

        footer = QWidget(card)
        footer.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        fh = QHBoxLayout(footer)
        fh.setContentsMargins(0, 0, 0, 0)
        fh.setSpacing(8)
        self.lens_library_btn = HoverButton("Lens library", "aperture", "ghost", footer, height=30)
        self.lens_library_btn.setToolTip("Browse free patent lens profiles from OpticalBench")
        self.lens_library_btn.clicked.connect(self._browse_lens_library)
        fh.addWidget(self.lens_library_btn)
        self.add_surface_btn = HoverButton("Add surface", "plus", "ghost", footer, height=30)
        self.add_surface_btn.clicked.connect(self._add_surface)
        fh.addWidget(self.add_surface_btn)
        fh.addStretch(1)
        self.table_hint = QLabel("Stop = aperture · Ø semi-diameter mm", footer)
        self.table_hint.setFont(make_font(9.8, 460))
        self.table_hint.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        fh.addWidget(self.table_hint)
        lay.addWidget(footer)
        return card

    def _build_controls_card(self, parent: QWidget) -> QWidget:
        card, lay = self._card(parent)
        lay.addWidget(self._card_header("Aperture & rendering", "Iris shape, spectrum and ghost display", card))

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self._fields: dict[str, QLineEdit] = {}
        self._field_labels: dict[str, str] = {}

        def add_edit(key: str, label: str, iris: bool = False) -> QLineEdit:
            edit = QLineEdit(card)
            edit.setFixedHeight(28)
            edit.setFont(make_font(11.0, 490))
            edit.setProperty("iris", iris)  # type: ignore[arg-type]
            edit.editingFinished.connect(lambda k=key, e=edit, i=iris: self._commit_config_field(k, e, i))
            self._fields[key] = edit
            self._field_labels[key] = label
            return edit

        def place_pair(left_key: str, right: str | QWidget, right_label: str = "") -> None:
            row = grid.rowCount()
            grid.addWidget(FieldRow(self._field_labels[left_key], self._fields[left_key], parent=card), row, 0)
            if isinstance(right, str):
                grid.addWidget(FieldRow(self._field_labels[right], self._fields[right], parent=card), row, 1)
            else:
                grid.addWidget(FieldRow(right_label, right, parent=card), row, 1)

        add_edit("f_number", "f-number")
        add_edit("field_angle_deg", "Field angle °")
        place_pair("f_number", "field_angle_deg")

        iris_specs = [
            ("blades", "Iris blades", "rotation_deg", "Blade rotation °"),
            ("roundness", "Roundness", "edge_softness", "Edge softness"),
        ]
        for left_key, left_label, right_key, right_label in iris_specs:
            self._make_iris_edit(left_key, card)
            self._field_labels[left_key] = left_label
            self._make_iris_edit(right_key, card)
            self._field_labels[right_key] = right_label
            place_pair(left_key, right_key)

        add_edit("wavelength_min_nm", "λ min nm")
        add_edit("wavelength_max_nm", "λ max nm")
        place_pair("wavelength_min_nm", "wavelength_max_nm")

        self.default_coat_combo = QComboBox(card)
        self.default_coat_combo.setFixedHeight(28)
        self.default_coat_combo.setFont(make_font(10.5, 490))
        for key, label in COATING_SHORT.items():
            self.default_coat_combo.addItem(label, key)
        self.default_coat_combo.currentIndexChanged.connect(self._on_default_coating_changed)
        add_edit("wavelength_samples", "Samples")
        place_pair("wavelength_samples", self.default_coat_combo, "Default coat")

        add_edit("absorption", "Absorption")
        add_edit("tint_saturation", "Tint saturation")
        place_pair("absorption", "tint_saturation")

        add_edit("sprite_size", "Sprite px")
        add_edit("max_ghosts", "Max ghosts")
        place_pair("sprite_size", "max_ghosts")

        self.custom_stack_edit = QLineEdit(card)
        self.custom_stack_edit.setFixedHeight(28)
        self.custom_stack_edit.setFont(make_font(10.5, 490))
        self.custom_stack_edit.setPlaceholderText("1.38 100; 2.35 120   (n thickness_nm)")
        self.custom_stack_edit.setToolTip("Custom coating layers, separated by semicolons:\nrefractive index and thickness in nm, e.g. 1.38 100; 2.35 120")
        self.custom_stack_edit.editingFinished.connect(lambda: self._commit_config_field("custom_coating", self.custom_stack_edit, False))
        grid.addWidget(FieldRow("Custom stack", self.custom_stack_edit, label_width=90, parent=card), grid.rowCount(), 0, 1, 2)

        lay.addLayout(grid)
        return card

    def _make_iris_edit(self, key: str, card: QWidget) -> QLineEdit:
        edit = QLineEdit(card)
        edit.setFixedHeight(28)
        edit.setFont(make_font(11.0, 490))
        edit.editingFinished.connect(lambda k=key, e=edit: self._commit_config_field(k, e, True))
        self._fields[key] = edit
        return edit

    def _build_import_card(self, parent: QWidget) -> QWidget:
        card, lay = self._card(parent)
        lay.addWidget(self._card_header("Diagram import", "Read a lens table with OCR or isolate elements with RF-DETR-Seg", card))
        self.drop_zone = DropZone(card)
        self.drop_zone.clicked.connect(self._choose_image)
        self.drop_zone.dropped.connect(self._import_path)
        lay.addWidget(self.drop_zone)
        segment_row = QWidget(card)
        segment_row.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        sr = QHBoxLayout(segment_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(8)
        self.segment_btn = HoverButton("Segment elements", "aperture", "ghost", segment_row, height=30)
        self.segment_btn.setToolTip("Isolate each lens element with the local RF-DETR-Seg model")
        self.segment_btn.clicked.connect(self._segment_diagram)
        sr.addWidget(self.segment_btn)
        sr.addStretch(1)
        self.segment_hint = QLabel("RF-DETR-Seg · local model", segment_row)
        self.segment_hint.setFont(make_font(9.4, 450))
        self.segment_hint.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        sr.addWidget(self.segment_hint)
        lay.addWidget(segment_row)
        note = QLabel("OCR runs locally with Tesseract · optional vision model when OPENAI_API_KEY is set", card)
        note.setFont(make_font(9.6, 450))
        note.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        note.setWordWrap(True)
        lay.addWidget(note)
        return card

    def _build_main_column(self, parent: QWidget) -> QWidget:
        col = QWidget(parent)
        col.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QVBoxLayout(col)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # header row -------------------------------------------------------
        header = QWidget(col)
        header.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        hh = QHBoxLayout(header)
        hh.setContentsMargins(2, 0, 2, 0)
        hh.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(3)
        self.title_label = QLabel("", header)
        self.title_label.setFont(make_font(25.0, 625, letter_spacing=-0.65))
        self.title_label.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        title_col.addWidget(self.title_label)
        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(9)
        self.subtitle_label = QLabel("", header)
        self.subtitle_label.setFont(make_font(11.0, 460))
        self.subtitle_label.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        self.status_pill = StatusPill(header)
        sub_row.addWidget(self.subtitle_label)
        sub_row.addWidget(self.status_pill)
        sub_row.addStretch(1)
        title_col.addLayout(sub_row)
        hh.addLayout(title_col, 1)

        self.import_btn = HoverButton("Import diagram", "import", "secondary", header, height=34)
        self.import_btn.setToolTip("Import a lens diagram · Ctrl+O")
        self.import_btn.clicked.connect(self._choose_image)
        self.export_btn = HoverButton("Export pack", "export", "secondary", header, height=34)
        self.export_btn.setToolTip("Export the current flare pack as a ZIP · Ctrl+E")
        self.export_btn.clicked.connect(self._export_pack)
        self.run_btn = HoverButton("Run trace", "play", "primary", header, height=34, min_width=118)
        self.run_btn.setToolTip("Trace all ghost paths · Ctrl+R")
        self.run_btn.clicked.connect(self._manual_run)
        hh.addWidget(self.import_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        hh.addWidget(self.export_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        hh.addWidget(self.run_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(header)

        # preview ----------------------------------------------------------
        preview_card = QFrame(col)
        preview_card.setObjectName("card")
        pv = QVBoxLayout(preview_card)
        pv.setContentsMargins(12, 10, 12, 12)
        pv.setSpacing(10)
        toolbar = QWidget(preview_card)
        toolbar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        th = QHBoxLayout(toolbar)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(8)
        self.segment = SegmentedControl(["Ray layout", "Ghost sheet"], toolbar)
        self.segment.changed.connect(self._on_mode_changed)
        th.addWidget(self.segment)
        th.addStretch(1)
        self.preview_meta = QLabel("", toolbar)
        self.preview_meta.setFont(make_font(9.4, 500, mono=True, letter_spacing=0.2))
        self.preview_meta.setStyleSheet(f"color: {T.FAINT}; background: transparent; padding-right: 4px;")
        th.addWidget(self.preview_meta)
        self.open_image_btn = HoverButton("Open image", "image", "ghost", toolbar, height=28, font_size=10.5)
        self.open_image_btn.setToolTip("Open the current preview in your image viewer")
        self.open_image_btn.clicked.connect(self._open_current_image)
        th.addWidget(self.open_image_btn)
        pv.addWidget(toolbar)
        self.preview = PreviewCanvas(preview_card)
        pv.addWidget(self.preview, 1)
        lay.addWidget(preview_card, 4)

        # metrics ----------------------------------------------------------
        metrics = QWidget(col)
        metrics.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        mh = QHBoxLayout(metrics)
        mh.setContentsMargins(0, 0, 0, 0)
        mh.setSpacing(10)
        self.metric_efl = MetricTile("Effective focal length", "—", "", T.ACCENT, metrics)
        self.metric_bfl = MetricTile("Back focus", "—", "", T.CYAN, metrics)
        self.metric_stop = MetricTile("Stop diameter", "—", "", T.VIOLET, metrics)
        self.metric_focus = MetricTile("Focus shift", "—", "", T.SUCCESS, metrics)
        for tile in (self.metric_efl, self.metric_bfl, self.metric_stop, self.metric_focus):
            mh.addWidget(tile, 1)
        lay.addWidget(metrics, 0)

        # gallery ----------------------------------------------------------
        gallery_card = QFrame(col)
        gallery_card.setObjectName("card")
        gl = QVBoxLayout(gallery_card)
        gl.setContentsMargins(14, 12, 14, 10)
        gl.setSpacing(10)
        gh = QHBoxLayout()
        gh.setContentsMargins(4, 0, 4, 0)
        gh.setSpacing(10)
        gcol = QVBoxLayout()
        gcol.setContentsMargins(0, 0, 0, 0)
        gcol.setSpacing(1)
        gtitle = QLabel("Ghost gallery", gallery_card)
        gtitle.setFont(make_font(13.5, 625, letter_spacing=-0.1))
        gtitle.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        gsub = QLabel("Ranked by luminous energy · click a card to copy its JSON", gallery_card)
        gsub.setFont(make_font(10.3, 450))
        gsub.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        gcol.addWidget(gtitle)
        gcol.addWidget(gsub)
        gh.addLayout(gcol, 1)
        self.gallery_count = QLabel("0 ghosts", gallery_card)
        self.gallery_count.setFont(make_font(9.6, 520, mono=True, letter_spacing=0.2))
        self.gallery_count.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        gh.addWidget(self.gallery_count, 0, Qt.AlignmentFlag.AlignBottom)
        gl.addLayout(gh)

        self.gallery_stack = QStackedWidget(gallery_card)
        self.gallery_stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        self.empty_ghosts = EmptyGhosts(self.gallery_stack)
        self.gallery = GhostGallery(self.gallery_stack)
        self.gallery.ghost_clicked.connect(self._copy_ghost)
        self.gallery_stack.addWidget(self.empty_ghosts)
        self.gallery_stack.addWidget(self.gallery)
        self.gallery_stack.setCurrentIndex(0)
        gl.addWidget(self.gallery_stack, 1)
        lay.addWidget(gallery_card, 5)

        return col

    def _connect_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self._manual_run)
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self._export_pack)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._choose_image)

    # ------------------------------------------------------------ header/UI

    def _coating_caption(self) -> str:
        keys: set[str] = set()
        default = self.config.get("default_coating", "uncoated")
        for surface in self.lens.get("surfaces", []):
            if surface.get("is_stop"):
                continue
            keys.add((surface.get("coating") or default or "uncoated").lower())
        if not keys:
            return "No glass"
        if len(keys) == 1:
            key = next(iter(keys))
            caption = COATING_SHORT.get(key, key.title())
            if key == "mgf2":
                return "MgF₂"
            if key == "sio2":
                return "SiO₂"
            return caption
        return "Mixed coatings"

    def _refresh_header(self) -> None:
        surfaces = self.lens.get("surfaces", [])
        glasses = {s.get("glass") for s in surfaces if not s.get("is_stop") and s.get("glass") not in ("", "AIR", None)}
        self.title_label.setText(self.lens.get("name", "Untitled lens"))
        parts = [f"{len(surfaces)} surfaces", f"{len(glasses)} glasses" if glasses else "", self._coating_caption()]
        parts = [p for p in parts if p]
        parts.append(f"f/{_fmt_config(self.config.get('f_number', 5.0))}")
        parts.append(f"{_fmt_config(self.config.get('field_angle_deg', 3.0))}° field")
        self.subtitle_label.setText("  ·  ".join(parts))

    def _sync_config_controls(self) -> None:
        self._syncing_controls = True
        try:
            for key, edit in self._fields.items():
                if key in IRIS_KEYS:
                    value = self.config.get("iris", {}).get(key, "")
                else:
                    value = self.config.get(key, "")
                edit.setText(_fmt_config(value))
            layers = self.config.get("custom_coating") or []
            self.custom_stack_edit.setText("; ".join(f"{float(l['n']):g} {float(l['thickness_nm']):g}" for l in layers))
            idx = self.default_coat_combo.findData(self.config.get("default_coating", "uncoated"))
            if idx >= 0:
                self.default_coat_combo.setCurrentIndex(idx)
        finally:
            self._syncing_controls = False

    def _update_metrics(self, metrics: dict[str, Any] | None) -> None:
        if not metrics:
            for tile in (self.metric_efl, self.metric_bfl, self.metric_stop, self.metric_focus):
                tile.set_value("—", "", pulse=False)
            return
        efl = float(metrics.get("efl_mm", 0.0))
        bfl = float(metrics.get("bfl_mm", 0.0))
        stop_d = 2.0 * float(metrics.get("stop_radius_mm", 0.0))
        focus_um = float(metrics.get("focus_shift_mm", 0.0)) * 1000.0
        focus_text = f"{focus_um:+.1f}".replace("-", "−")
        self.metric_efl.set_value(f"{efl:.2f}", "mm")
        self.metric_bfl.set_value(f"{bfl:.2f}", "mm")
        self.metric_stop.set_value(f"{stop_d:.2f}", "mm")
        self.metric_focus.set_value(focus_text, "µm")

    def _set_status(self, state: str, text: str) -> None:
        self.status_pill.set_state(state, text)

    # ----------------------------------------------------------- model edits

    def _build_preset_combo(self, current_id: str | None, custom_label: str | None = None) -> None:
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        presets = get_presets()
        if current_id is None:
            self.preset_combo.addItem(custom_label or "Imported prescription", "__custom__")
            self.preset_combo.insertSeparator(self.preset_combo.count())
            self.preset_combo.addItem("Presets", None)
            for preset in presets:
                self.preset_combo.addItem(preset["name"], preset["id"])
            self.preset_combo.setCurrentIndex(0)
        else:
            for preset in presets:
                self.preset_combo.addItem(preset["name"], preset["id"])
            idx = self.preset_combo.findData(current_id)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
        self.preset_combo.blockSignals(False)

    def _load_preset(self, preset_id: str, auto_run: bool = True) -> None:
        try:
            preset = get_preset(preset_id)
        except KeyError:
            return
        self._preset_id = preset_id
        self._custom_preset_label = None
        self._run_timer_stop_safe()
        self._reset_outputs()
        self.lens = deepcopy(preset["lens"])
        self.config = deepcopy(preset["config"])
        self.rev += 1
        self._build_preset_combo(preset_id)
        self._rebuild_table()
        self._sync_config_controls()
        self._refresh_header()
        self._set_status("idle", "Ready")
        if auto_run:
            self._run_timer.start(50)

    def _run_timer_stop_safe(self) -> None:
        timer = getattr(self, "_run_timer", None)
        if timer is not None:
            timer.stop()

    def _on_preset_selected(self, index: int) -> None:
        data = self.preset_combo.itemData(index)
        if isinstance(data, str) and data in {p["id"] for p in get_presets()}:
            if data == self._preset_id:
                return
            self._load_preset(data, auto_run=True)

    def _cell_wrap(self, widget: QWidget) -> QWidget:
        holder = QWidget(self.table)
        holder.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(0)
        lay.addWidget(widget)
        return holder

    def _rebuild_table(self) -> None:
        self._building_table = True
        try:
            surfaces = self.lens.get("surfaces", [])
            self.table.setRowCount(0)
            self.table.setRowCount(len(surfaces))
            for row, raw in enumerate(surfaces):
                is_stop = bool(raw.get("is_stop"))
                # index
                idx_label = QLabel(str(row + 1), self.table)
                idx_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                idx_label.setFont(make_font(9.6, 540, mono=True))
                idx_label.setStyleSheet(f"color: {'#c9a06a' if is_stop else T.FAINT}; background: transparent;")
                self.table.setCellWidget(row, 0, idx_label)

                # radius
                r_edit = QLineEdit(self.table)
                r_edit.setProperty("cell", True)
                r_edit.setFont(make_font(10.3, 480))
                r_edit.setFixedHeight(27)
                r_edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                r_edit.setText("—" if is_stop else _fmt_model(raw.get("radius")))
                r_edit.setEnabled(not is_stop)
                r_edit.setToolTip("Radius of curvature in mm · ∞ or 0 for a plane" if not is_stop else "The stop is a plane")
                if not is_stop:
                    r_edit.editingFinished.connect(lambda r=row, e=r_edit: self._on_radius_commit(r, e))
                self.table.setCellWidget(row, 1, self._cell_wrap(r_edit))

                # thickness
                t_edit = QLineEdit(self.table)
                t_edit.setProperty("cell", True)
                t_edit.setFont(make_font(10.3, 480))
                t_edit.setFixedHeight(27)
                t_edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                t_edit.setText(_fmt_model(raw.get("thickness")))
                t_edit.setToolTip("Distance to the next surface in mm" + (" · last row = back focal distance to image plane" if row == len(surfaces) - 1 else ""))
                t_edit.editingFinished.connect(lambda r=row, e=t_edit: self._on_thickness_commit(r, e))
                self.table.setCellWidget(row, 2, self._cell_wrap(t_edit))

                # glass
                if is_stop:
                    stop_label = QLabel("STOP", self.table)
                    stop_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    stop_label.setFont(make_font(8.8, 650, mono=True, letter_spacing=0.7))
                    stop_label.setStyleSheet(f"color: {T.ACCENT}; background: transparent;")
                    self.table.setCellWidget(row, 3, stop_label)
                else:
                    combo = self._make_glass_combo(str(raw.get("glass") or "AIR"))
                    combo.currentIndexChanged.connect(lambda _i, r=row, c=combo: self._on_glass_changed(r, c))
                    self.table.setCellWidget(row, 3, self._cell_wrap(combo))

                # semi-diameter
                s_edit = QLineEdit(self.table)
                s_edit.setProperty("cell", True)
                s_edit.setFont(make_font(10.3, 480))
                s_edit.setFixedHeight(27)
                s_edit.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                s_edit.setText("—" if is_stop else _fmt_model(raw.get("semi_diameter")))
                s_edit.setEnabled(not is_stop)
                s_edit.setToolTip("Clear semi-diameter in mm (rays outside are blocked)" if not is_stop else "Stop radius comes from the f-number")
                if not is_stop:
                    s_edit.editingFinished.connect(lambda r=row, e=s_edit: self._on_semi_commit(r, e))
                self.table.setCellWidget(row, 4, self._cell_wrap(s_edit))

                # stop toggle
                toggle = StopToggle(is_stop, self.table)
                toggle.toggled.connect(lambda r=row: self._on_stop_toggled(r))
                holder = QWidget(self.table)
                holder.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                hl = QHBoxLayout(holder)
                hl.setContentsMargins(0, 0, 0, 0)
                hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                hl.addWidget(toggle)
                self.table.setCellWidget(row, 5, holder)

                # coating
                c_combo = QComboBox(self.table)
                c_combo.setProperty("cell", True)
                c_combo.setFixedHeight(27)
                c_combo.setFont(make_font(10.5, 480))
                for label, value in TABLE_COATING_CHOICES:
                    c_combo.addItem(label, value)
                current_coat = "" if is_stop else str(raw.get("coating") or "").lower()
                ci = c_combo.findData(current_coat)
                if ci < 0:
                    c_combo.addItem(current_coat.title(), current_coat)
                    ci = c_combo.count() - 1
                c_combo.setCurrentIndex(ci)
                if is_stop:
                    c_combo.setEnabled(False)
                    c_combo.setToolTip("The stop does not reflect; coating is ignored")
                else:
                    c_combo.setToolTip("Thin-film coating on this surface · 'Default' inherits the global coating")
                    c_combo.currentIndexChanged.connect(lambda _i, r=row, c=c_combo: self._on_coating_changed(r, c))
                self.table.setCellWidget(row, 6, self._cell_wrap(c_combo))

                # delete
                del_btn = HoverButton("", "close", "ghost", self.table, height=24, icon_only=True)
                del_btn.setToolTip("Remove this surface")
                del_btn.clicked.connect(lambda _checked=False, r=row: self._delete_surface(r))
                del_holder = QWidget(self.table)
                del_holder.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                dl = QHBoxLayout(del_holder)
                dl.setContentsMargins(0, 0, 0, 0)
                dl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                dl.addWidget(del_btn)
                self.table.setCellWidget(row, 7, del_holder)

            self.table.setFixedHeight(min(27 + max(1, len(surfaces)) * 35 + 2, 424))
            hint = f"Stop = aperture · Ø semi-diameter mm"
            if len(surfaces) > 11:
                hint = f"{len(surfaces)} surfaces · scroll the table · Ø semi-diameter mm"
            self.table_hint.setText(hint)
        finally:
            self._building_table = False

    def _make_glass_combo(self, current: str) -> QComboBox:
        combo = QComboBox(self.table)
        combo.setProperty("cell", True)
        combo.setFixedHeight(27)
        combo.setFont(make_font(9.4, 480))
        combo.setMaxVisibleItems(14)
        combo.setItemDelegate(_GlassItemDelegate(combo))
        combo.addItem("AIR", "AIR")
        combo.setItemData(0, "AIR   n = 1.000", GLASS_DETAIL_ROLE)
        known = set()
        for name in sorted(k for k in self.lens.get("glasses", {}) if k != "AIR"):
            entry = self.lens["glasses"].get(name)
            if not isinstance(entry, dict):
                continue
            nd = float(entry.get("nd", 1.5))
            vd = float(entry.get("vd", 50.0))
            combo.addItem(name, name)
            combo.setItemData(combo.count() - 1, f"{name}   nd {nd:.3f}  ·  Vd {vd:.1f}", GLASS_DETAIL_ROLE)
            known.add(name)
        for name in sorted(SCHOTT_CATALOG):
            if name in known or name == current and name not in self.lens.get("glasses", {}):
                continue
            nd, vd = SCHOTT_CATALOG[name]
            combo.addItem(name, name)
            combo.setItemData(combo.count() - 1, f"{name}   nd {nd:.3f}  ·  Vd {vd:.1f}", GLASS_DETAIL_ROLE)
        idx = combo.findData(current)
        if idx < 0:
            combo.addItem(current, current)
            combo.setItemData(combo.count() - 1, current, GLASS_DETAIL_ROLE)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)
        combo.setToolTip("Glass: AIR, imported custom melt, or Schott catalog glass")
        combo.view().setMinimumWidth(238)
        return combo

    def _reject(self, edit: QLineEdit, text: str, message: str) -> None:
        edit.setText(text)
        self._toast_message(message, "error")

    def _toast_message(self, text: str, kind: str = "info", ms: int = 3400) -> None:
        toast = getattr(self, "_toast", None)
        if toast is not None:
            toast.show_message(text, kind, ms)

    def _on_radius_commit(self, row: int, edit: QLineEdit) -> None:
        if self._building_table:
            return
        raw = self.lens["surfaces"][row]
        old = raw.get("radius")
        old_text = _fmt_model(old)
        text = edit.text().strip()
        if text == old_text:
            return
        try:
            value = normalize_radius(text)
        except LensError:
            self._reject(edit, old_text, "Radius needs a number in mm, or ∞ for a plane")
            return
        raw["radius"] = value
        edit.setText(_fmt_model(value))
        self._after_table_edit()

    def _on_thickness_commit(self, row: int, edit: QLineEdit) -> None:
        if self._building_table:
            return
        raw = self.lens["surfaces"][row]
        old_text = _fmt_model(raw.get("thickness"))
        text = edit.text().strip()
        if text == old_text:
            return
        try:
            value = _parse_number(text)
        except ValueError:
            self._reject(edit, old_text, "Thickness needs a non-negative distance in mm")
            return
        if value < 0.0:
            self._reject(edit, old_text, "Thickness cannot be negative")
            return
        raw["thickness"] = value
        edit.setText(_fmt_model(value))
        self._after_table_edit()

    def _on_semi_commit(self, row: int, edit: QLineEdit) -> None:
        if self._building_table:
            return
        raw = self.lens["surfaces"][row]
        old_text = _fmt_model(raw.get("semi_diameter"))
        text = edit.text().strip()
        if text == old_text:
            return
        try:
            value = _parse_number(text)
        except ValueError:
            self._reject(edit, old_text, "Semi-diameter needs a positive number in mm")
            return
        if value <= 0.0:
            self._reject(edit, old_text, "Semi-diameter must be greater than zero")
            return
        raw["semi_diameter"] = value
        edit.setText(_fmt_model(value))
        self._after_table_edit()

    def _on_glass_changed(self, row: int, combo: QComboBox) -> None:
        if self._building_table:
            return
        name = str(combo.currentData() or "AIR")
        raw = self.lens["surfaces"][row]
        if str(raw.get("glass") or "AIR") == name:
            return
        raw["glass"] = name
        if name != "AIR" and name not in self.lens.get("glasses", {}) and name in SCHOTT_CATALOG:
            nd, vd = SCHOTT_CATALOG[name]
            self.lens.setdefault("glasses", {})[name] = {"nd": nd, "vd": vd}
        self._after_table_edit()

    def _on_coating_changed(self, row: int, combo: QComboBox) -> None:
        if self._building_table:
            return
        value = str(combo.currentData() if combo.currentData() is not None else "")
        raw = self.lens["surfaces"][row]
        if str(raw.get("coating") or "").lower() == value:
            return
        raw["coating"] = value
        self._after_table_edit()

    def _on_stop_toggled(self, row: int) -> None:
        if self._building_table:
            return
        surfaces = self.lens.get("surfaces", [])
        if row < 0 or row >= len(surfaces) or surfaces[row].get("is_stop"):
            return
        for idx, raw in enumerate(surfaces):
            if raw.get("is_stop"):
                raw["is_stop"] = False
                raw["glass"] = "AIR"
                raw["semi_diameter"] = 20.0
                raw["coating"] = ""
            elif idx == row:
                raw["is_stop"] = True
                raw["glass"] = ""
                raw["semi_diameter"] = 0.0
                raw["coating"] = ""
        self._rebuild_table()
        self._after_table_edit()

    def _delete_surface(self, row: int) -> None:
        surfaces = self.lens.get("surfaces", [])
        if len(surfaces) <= 2:
            self._toast_message("A lens needs at least two surfaces", "error")
            return
        if row < 0 or row >= len(surfaces):
            return
        removed = surfaces.pop(row)
        if removed.get("is_stop"):
            self._toast_message("Stop removed · mark a surface as the aperture stop to trace", "info", 4200)
        self._rebuild_table()
        self._after_table_edit()

    def _add_surface(self) -> None:
        surfaces = self.lens.get("surfaces", [])
        surfaces.append(
            {
                "radius": -50.0,
                "thickness": 25.0,
                "glass": "AIR",
                "semi_diameter": 18.0,
                "is_stop": False,
                "coating": "",
            }
        )
        self._rebuild_table()
        self.table.verticalScrollBar().setValue(self.table.verticalScrollBar().maximum())
        self._after_table_edit()

    def _after_table_edit(self) -> None:
        self._refresh_header()
        self._mark_changed()

    def _commit_config_field(self, key: str, edit: QLineEdit, iris: bool) -> None:
        if self._syncing_controls or self._building_table:
            return
        old = deepcopy(self.config)
        if key == "custom_coating":
            old_layers = old.get("custom_coating") or []
            old_display = "; ".join(f"{float(l['n']):g} {float(l['thickness_nm']):g}" for l in old_layers)
        elif iris:
            old_display = _fmt_config(old.get("iris", {}).get(key, ""))
        else:
            old_display = _fmt_config(old.get(key, ""))
        tentative = deepcopy(self.config)
        if key == "custom_coating":
            text = edit.text().strip()
            try:
                parts = [part.strip() for part in text.replace("\n", ";").split(";") if part.strip()]
                layers = normalize_coating_stack(parts) if parts else []
            except (LensError, ValueError) as exc:
                self._reject(edit, old_display, str(exc))
                return
            tentative["custom_coating"] = layers
        else:
            value = edit.text().strip()
            if iris:
                tentative.setdefault("iris", {})[key] = value
            else:
                tentative[key] = value
        try:
            norm = normalize_config(tentative)
        except LensError as exc:
            self._reject(edit, old_display, str(exc))
            return
        if norm == old:
            # snap display back to canonical form without triggering a trace
            self.config = norm
            self._sync_config_controls()
            return
        self.config = norm
        self._sync_config_controls()
        self._refresh_header()
        self._mark_changed()

    def _on_default_coating_changed(self, index: int) -> None:
        if self._syncing_controls:
            return
        key = str(self.default_coat_combo.itemData(index) or "uncoated")
        if key == self.config.get("default_coating"):
            return
        tentative = deepcopy(self.config)
        tentative["default_coating"] = key
        try:
            norm = normalize_config(tentative)
        except LensError as exc:
            self._toast_message(str(exc), "error")
            self._sync_config_controls()
            return
        self.config = norm
        self._refresh_header()
        self._mark_changed()

    def _mark_changed(self) -> None:
        self.rev += 1
        self._refresh_header()
        if self._parsing:
            return
        if self._busy_run:
            self._restart_requested = True
            return
        self._run_timer.start(520)

    # -------------------------------------------------------------- tracing

    def _on_run_timer(self) -> None:
        if self._parsing:
            return
        if self._busy_run:
            self._restart_requested = True
            return
        self._start_run()

    def _manual_run(self) -> None:
        if self._parsing:
            self._toast_message("Still reading the diagram…", "info")
            return
        if self._loading_library:
            self._toast_message("Still fetching the lens from the library…", "info")
            return
        self._run_timer.stop()
        if self._busy_run:
            self._restart_requested = True
            self._set_status("busy", "Tracing again…")
            return
        self._start_run()

    def _start_run(self) -> None:
        if self._busy_run or self._parsing or self._loading_library:
            return
        if not self.lens or not self.config:
            return
        self._busy_run = True
        self._restart_requested = False
        self._last_outcome = None
        self._run_started_at = time.perf_counter()
        self._run_started_rev = self.rev
        self._set_status("busy", "Tracing…")
        self.run_btn.set_busy(True)
        self.import_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.preview.set_busy(True)
        snapshot_lens = deepcopy(self.lens)
        snapshot_config = deepcopy(self.config)
        rev = self.rev
        worker = AnalysisWorker(snapshot_lens, snapshot_config, default_export_root(), self)
        self._run_thread = worker
        worker.progress.connect(self._on_progress)
        worker.done.connect(lambda result, r=rev: self._on_run_done(result, r))
        worker.failed.connect(lambda message, r=rev: self._on_run_failed(message, r))
        worker.finished.connect(self._on_run_finished)
        worker.start()

    def _on_progress(self, message: str) -> None:
        if not self._busy_run:
            return
        short = {
            "Building optical model…": "Building model…",
            "Tracing ghost bundles…": "Tracing ghosts…",
            "Rendering sprites…": "Rendering sprites…",
            "Rendering contact sheet…": "Rendering sheet…",
            "Rendering layout…": "Rendering layout…",
            "Writing export pack…": "Writing pack…",
        }
        self._set_status("busy", short.get(message, message))

    def _on_run_done(self, result: dict[str, Any], rev: int) -> None:
        self._last_outcome = ("done", result, rev)

    def _on_run_failed(self, message: str, rev: int) -> None:
        self._last_outcome = ("error", message, rev)

    def _on_run_finished(self) -> None:
        worker = self._run_thread
        self._run_thread = None
        if worker is not None:
            worker.deleteLater()
        self._busy_run = False
        outcome = self._last_outcome
        self._last_outcome = None
        if self._closing:
            if outcome is not None and outcome[0] == "done":
                self._cleanup_run(outcome[1])
            return
        if outcome is None:
            self.run_btn.set_busy(False)
            self.preview.set_busy(False)
            self.import_btn.setEnabled(True)
            if self._current_result is not None:
                self.export_btn.setEnabled(True)
            self._set_status("error", "Needs attention")
            return

        kind, payload, rev = outcome
        stale = rev != self.rev or self._restart_requested
        if stale:
            if kind == "done":
                self._cleanup_run(payload)
            self._restart_requested = False
            self._start_run()
            return

        self.run_btn.set_busy(False)
        self.preview.set_busy(False)
        self.import_btn.setEnabled(True)
        if kind == "done":
            elapsed = max(0.0, time.perf_counter() - self._run_started_at)
            self._display_result(payload, elapsed)
            self.export_btn.setEnabled(True)
            warnings = payload.get("warnings") or []
            if warnings:
                self._toast_message(f"Trace ready · {warnings[0]}", "info", 4200)
        else:
            if self._current_result is not None:
                self.export_btn.setEnabled(True)
            self._set_status("error", "Needs attention")
            self._set_status_error(payload)
            message = str(payload) or "Trace failed"
            if message != self._last_error_toast:
                self._toast_message(message, "error", 4800)
                self._last_error_toast = message

    def _set_status_error(self, message: str) -> None:
        if message:
            self.status_pill.setToolTip(message)

    def _display_result(self, result: dict[str, Any], elapsed: float) -> None:
        previous = self._current_result
        self._current_result = result
        if previous is not None and previous is not result:
            self._cleanup_run(previous)
        run_dir = Path(result.get("run_dir", ""))
        for key, name in (("layout", result.get("layout_image", "layout.png")), ("sheet", result.get("ghost_sheet", "ghost_sheet.png"))):
            path = run_dir / name
            pm = QPixmap(str(path)) if path.exists() else QPixmap()
            self._pixmaps[key] = pm if not pm.isNull() else None
        self.preview.set_busy(False)
        pm = self._pixmaps.get(self._mode)
        if pm is not None:
            self.preview.set_pixmap(pm, animate=True)
            self.preview_meta.setText(f"{pm.width()} × {pm.height()}")
        else:
            self.preview.set_placeholder()
            self.preview_meta.setText("—")
        self._update_metrics(result.get("metrics"))
        ghosts = result.get("ghosts") or []
        self.gallery.set_ghosts(ghosts, str(run_dir))
        self.gallery_stack.setCurrentIndex(1 if ghosts else 0)
        QTimer.singleShot(0, self.gallery._reflow)
        count = len(ghosts)
        self.gallery_count.setText(f"{count} ghost" + ("s" if count != 1 else ""))
        self._last_error_toast = ""
        self.status_pill.setToolTip("")
        self._set_status("ready", f"Traced in {elapsed:.1f} s")

    def _cleanup_run(self, result: dict[str, Any] | None) -> None:
        if not result:
            return
        if result is self._current_result:
            return
        try:
            exports_root = default_export_root().resolve()
            run_dir = Path(str(result.get("run_dir", ""))).resolve()
            zip_path = Path(str(result.get("zip_path", str(run_dir) + ".zip"))).resolve()
        except Exception:  # noqa: BLE001
            return
        if not run_dir.exists() and not zip_path.exists():
            return
        try:
            run_dir.relative_to(exports_root)
            zip_path.relative_to(exports_root)
        except ValueError:
            return
        if run_dir.name in ("", ".", ".."):
            return
        shutil.rmtree(run_dir, ignore_errors=True)
        try:
            zip_path.unlink(missing_ok=True)
        except OSError:
            pass

    def _reset_outputs(self) -> None:
        if self._current_result is not None:
            result = self._current_result
            self._current_result = None
            self._cleanup_run(result)
        self._pixmaps = {"layout": None, "sheet": None}
        self.preview.set_placeholder()
        self.preview_meta.setText("")
        self._update_metrics(None)
        self.gallery.clear()
        self.gallery_stack.setCurrentIndex(0)
        self.gallery_count.setText("0 ghosts")
        self.export_btn.setEnabled(False)

    def _on_mode_changed(self, index: int) -> None:
        self._mode = "layout" if index == 0 else "sheet"
        pm = self._pixmaps.get(self._mode)
        if pm is not None:
            self.preview.set_pixmap(pm, animate=True)
            self.preview_meta.setText(f"{pm.width()} × {pm.height()}")
        else:
            self.preview.set_placeholder()
            self.preview_meta.setText("")

    def _open_current_image(self) -> None:
        if self._current_result is None:
            self._toast_message("Run a trace first", "info")
            return
        name = self._current_result.get("layout_image" if self._mode == "layout" else "ghost_sheet", "")
        path = Path(self._current_result.get("run_dir", "")) / name
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self._toast_message("Preview image is not available", "error")

    def _copy_ghost(self, ghost: dict[str, Any]) -> None:
        text = json.dumps(ghost, indent=2)
        QApplication.clipboard().setText(text)
        gid = ghost.get("id", "")
        pair = ghost.get("pair", "")
        self._toast_message(f"Copied ghost {gid} · surfaces {pair} JSON", "success", 2600)

    # --------------------------------------------------------------- import

    # ------------------------------------------------------------ lens library

    def _browse_lens_library(self) -> None:
        if self._busy_run or self._parsing or self._loading_library:
            self._toast_message("Wait for the current operation to finish first", "info")
            return
        dialog = LensLibraryDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        entry = dialog.selected_entry
        if not entry:
            return
        self._start_library_load(entry["file"], entry.get("title") or entry["file"])

    def _start_library_load(self, filename: str, title: str) -> None:
        self._loading_library = True
        self._set_status("busy", "Fetching lens…")
        self.lens_library_btn.set_busy(True)
        self.run_btn.setEnabled(False)
        self.import_btn.setEnabled(False)
        self._last_library = None
        worker = LibraryLoadWorker(filename, title, self)
        self._library_thread = worker
        worker.done.connect(lambda entry, f=filename: self._on_library_done(entry, f))
        worker.failed.connect(lambda message, f=filename: self._on_library_failed(message, f))
        worker.finished.connect(self._on_library_finished)
        worker.start()

    def _on_library_done(self, entry: dict[str, Any], filename: str) -> None:
        self._last_library = ("done", entry, filename)

    def _on_library_failed(self, message: str, filename: str) -> None:
        self._last_library = ("error", message, filename)

    def _on_library_finished(self) -> None:
        worker = self._library_thread
        self._library_thread = None
        if worker is not None:
            worker.deleteLater()
        outcome = self._last_library
        self._last_library = None
        self._loading_library = False
        self.lens_library_btn.set_busy(False)
        self.run_btn.setEnabled(True)
        self.import_btn.setEnabled(True)
        if self._closing:
            return
        if outcome is None:
            self._set_status("error", "Lens library failed")
            return
        kind, payload, filename = outcome
        if kind == "error":
            self._set_status("idle", "Ready")
            self._toast_message(f"Could not load {filename}: {payload}", "error", 5200)
            return
        entry = payload
        lens = entry.get("lens")
        config = entry.get("config")
        if not isinstance(lens, dict) or not isinstance(config, dict):
            self._set_status("error", "Lens library failed")
            self._toast_message("The library returned an empty prescription", "error")
            return
        title = str(entry.get("title") or lens.get("name") or filename)
        short = title if len(title) <= 34 else title[:31].rstrip() + "…"
        self._run_timer.stop()
        self._reset_outputs()
        self.lens = deepcopy(lens)
        self.lens.setdefault("glasses", {})
        self.config = deepcopy(config)
        self._preset_id = None
        self._custom_preset_label = f"OpticalBench · {short}"
        self.rev += 1
        self._build_preset_combo(None, self._custom_preset_label)
        self._rebuild_table()
        self._sync_config_controls()
        self._refresh_header()
        self.preset_combo.setToolTip(title)
        meta = entry.get("meta") or {}
        surfaces = len(self.lens.get("surfaces", []))
        self._set_status("idle", f"Loaded {surfaces} surfaces")
        self._toast_message(f"Loaded {short} from OpticalBench", "success", 3200)
        warnings = [str(w) for w in (entry.get("warnings") or [])]
        if warnings:
            message = warnings[0]
            if len(warnings) > 1:
                message += f" (+{len(warnings) - 1} more note{'s' if len(warnings) > 2 else ''})"
            QTimer.singleShot(450, lambda m=message: self._toast_message(m, "info", 5200))
        self._run_timer.start(140)

    def _choose_image(self) -> None:
        start = self._last_import_dir() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Import lens diagram", start, "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if path:
            self._import_path(path)

    def _segment_diagram(self) -> None:
        if self._closing:
            return
        start = self._last_import_dir() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Choose diagram to segment", start, "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if not path:
            return
        p = Path(path)
        if not p.is_file():
            self._toast_message("That file does not exist", "error")
            return
        self._import_dir = str(p.parent)
        dialog = SegmentationDialog(p, self)
        dialog.exec()

    def _last_import_dir(self) -> str | None:
        return getattr(self, "_import_dir", None)

    def _import_path(self, path: str) -> None:
        if not path:
            return
        p = Path(path)
        if not p.exists():
            self._toast_message("That file does not exist", "error")
            return
        if not str(p).lower().endswith(IMAGE_SUFFIXES):
            self._toast_message("Use a PNG, JPG, WEBP or TIFF lens diagram", "error")
            return
        if self._busy_run or self._parsing or self._loading_library:
            self._toast_message("Wait for the current trace to finish first", "info")
            return
        self._import_dir = str(p.parent)
        self._parsing = True
        self._set_status("busy", "Reading diagram…")
        self.import_btn.set_busy(True)
        self.run_btn.setEnabled(False)
        self.run_btn.set_busy(False)
        worker = ParseWorker(str(p), self)
        self._parse_thread = worker
        worker.done.connect(lambda parsed, name=p.name: self._on_parse_done(parsed, name))
        worker.failed.connect(lambda message: self._on_parse_failed(message))
        worker.finished.connect(self._on_parse_finished)
        worker.start()

    def _on_parse_done(self, parsed: dict[str, Any], filename: str) -> None:
        self._last_parse = ("done", parsed, filename)

    def _on_parse_failed(self, message: str) -> None:
        self._last_parse = ("error", message, "")

    def _on_parse_finished(self) -> None:
        worker = self._parse_thread
        self._parse_thread = None
        if worker is not None:
            worker.deleteLater()
        outcome = getattr(self, "_last_parse", None)
        self._last_parse = None
        self._parsing = False
        self.import_btn.set_busy(False)
        self.run_btn.setEnabled(True)
        if self._closing:
            return
        if outcome is None:
            self._set_status("error", "Could not read diagram")
            return
        kind, payload, filename = outcome
        if kind == "error":
            self._set_status("error", "Could not read diagram")
            self._toast_message(str(payload), "error", 5000)
            if self._current_result is not None:
                self.export_btn.setEnabled(True)
            return
        parsed = payload
        lens = parsed.get("lens")
        if not isinstance(lens, dict):
            self._set_status("error", "Could not read diagram")
            self._toast_message("The parser did not return a prescription", "error")
            return
        self._run_timer.stop()
        self._reset_outputs()
        self.lens = deepcopy(lens)
        self.lens.setdefault("glasses", {})
        self._preset_id = None
        self._custom_preset_label = "Imported diagram"
        self.rev += 1
        self._build_preset_combo(None, self._custom_preset_label)
        self._rebuild_table()
        self._sync_config_controls()
        self._refresh_header()
        surfaces = self.lens.get("surfaces", [])
        self._set_status("idle", f"Imported {len(surfaces)} surfaces")
        self._toast_message(f"Imported {len(surfaces)} surfaces from {filename}", "success", 3000)
        warnings = parsed.get("warnings") or []
        if warnings:
            QTimer.singleShot(450, lambda w=warnings[0]: self._toast_message(str(w), "info", 4200))
        self._run_timer.start(120)

    # --------------------------------------------------------------- export

    def _export_pack(self) -> None:
        if self._busy_run or self._parsing or self._loading_library:
            self._toast_message("Wait for the current trace to finish", "info")
            return
        result = self._current_result
        if result is None:
            self._toast_message("Run a trace first, then export its flare pack", "info")
            return
        zip_src = Path(str(result.get("zip_path", "")))
        if not zip_src.exists():
            self._toast_message("The pack ZIP is missing — run the trace again", "error")
            return
        base_dir = self._export_dir
        if base_dir is None:
            desktop = Path.home() / "Desktop"
            base_dir = desktop if desktop.exists() else Path.home()
        suggested = str(base_dir / zip_src.name)
        dialog = QFileDialog(self, "Export flare pack", suggested, "Zip archive (*.zip)")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("zip")
        dialog.selectFile(zip_src.name)
        if dialog.exec() != QFileDialog.DialogCode.Accepted:
            return
        files = dialog.selectedFiles()
        if not files:
            return
        dest = Path(files[0])
        if dest.suffix.lower() != ".zip":
            dest = dest.with_suffix(".zip")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(zip_src, dest)
        except OSError as exc:
            self._toast_message(f"Could not export: {exc}", "error", 4200)
            return
        self._export_dir = dest.parent
        self._toast_message(f"Exported {dest.name} → {dest.parent}", "success", 3600)

    # ------------------------------------------------------------- windowing

    def set_maximized_state(self, maximized: bool) -> None:
        self.root.set_radius(0.0 if maximized else 18.0)
        self._shadow.setEnabled(not maximized)
        margins = 0 if maximized else 12
        self._outer_layout.setContentsMargins(margins, margins, margins, margins)
        self.titlebar.set_maximized(maximized)
        self._grip.setVisible(not maximized)
        QTimer.singleShot(0, self._place_overlays)

    def _toggle_max(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.type() == QEvent.Type.WindowStateChange:
            QTimer.singleShot(0, lambda: self.set_maximized_state(self.isMaximized()))
        super().changeEvent(event)

    def _place_overlays(self) -> None:
        if hasattr(self, "_grip"):
            self._grip.move(max(0, self.root.width() - 20), max(0, self.root.height() - 20))
            self._grip.raise_()
        if hasattr(self, "_toast"):
            self._toast._reposition()
            if self._toast.isVisible():
                self._toast.raise_()

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self._place_overlays()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        md = event.mimeData()
        if md.hasUrls() and any(u.toLocalFile().lower().endswith(IMAGE_SUFFIXES) for u in md.urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        md = event.mimeData()
        if md.hasUrls():
            for u in md.urls():
                path = u.toLocalFile()
                if path.lower().endswith(IMAGE_SUFFIXES):
                    event.acceptProposedAction()
                    self._import_path(path)
                    return
        event.ignore()

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._closing = True
        self._run_timer.stop()
        for worker in (self._run_thread, self._parse_thread, self._library_thread):
            if worker is not None and worker.isRunning():
                worker.wait(6000)
        event.accept()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Flaregen")
    app.setApplicationDisplayName("Flaregen")
    app.setOrganizationName("Flaregen")
    app.setStyleSheet(T.APP_STYLESHEET)
    app.setFont(make_font(10.5, 500))
    window = MainWindow()
    screen = app.primaryScreen().availableGeometry() if app.primaryScreen() is not None else None
    if screen is not None:
        forced = os.environ.get("FLAREGEN_WINDOW_SIZE")
        if forced and "x" in forced:
            try:
                w_s, h_s = forced.lower().split("x", 1)
                width, height = int(w_s), int(h_s)
            except ValueError:
                width, height = 1460, 920
        else:
            width = min(1480, max(1100, screen.width() - 64))
            height = min(980, max(720, screen.height() - 76))
        x = screen.x() + max(0, (screen.width() - width) // 2)
        y = screen.y() + max(0, (screen.height() - height) // 2)
        window.setGeometry(x, y, width, height)
    window.show()
    window.raise_()
    window.activateWindow()
    # a soft fade-in for the shell
    if os.environ.get("FLAREGEN_NO_FADE") != "1":
        window.setWindowOpacity(0.0)
        anim = QPropertyAnimation(window, b"windowOpacity", window)
        anim.setDuration(240)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        window._fade_anim = anim  # type: ignore[attr-defined]
    QTimer.singleShot(180, window._start_run)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
