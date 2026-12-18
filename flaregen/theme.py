"""Flat technical-instrument visual language for the Flaregen desktop studio."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

CANVAS_BG = "#f8f7f3"
WINDOW_BG = "#f5f3ee"
SIDEBAR_BG = "#f1efe9"
TOOLBAR_BG = "#f5f3ee"
CARD_BG = "#fdfcfa"
CARD_BG_ALT = "#f0eee8"
CONTROL_BG = "#eae7e0"
CONTROL_HOVER = "#e1ddd4"
INSET_BG = "#f0eee8"
PLATE = "#131312"
PLATE_EDGE = "#2b2a27"
BORDER = "#d4d0c6"
BORDER_SOFT = "#e2ded5"
BORDER_STRONG = "#b9b4a8"
TEXT = "#1a1917"
TEXT_SOFT = "#3c3a35"
MUTED = "#6f6b62"
FAINT = "#9a958a"
ACCENT = "#d63a22"
ACCENT_HOVER = "#e04a31"
ACCENT_DEEP = "#b32e1a"
VIOLET = TEXT_SOFT
CYAN = MUTED
SUCCESS = "#2f7d4f"
DANGER = "#bf3b2b"
WARNING = "#a8721a"
HAIRLINE = BORDER
PAPER = "#fbfaf6"
PLACEHOLDER = "#9a958a"

_ASSETS = Path(__file__).resolve().parent / "assets"
_CHEVRON_DOWN = (_ASSETS / "chevron-down.svg").as_posix()
_CHECK = (_ASSETS / "check.svg").as_posix()


def qc(value: str, alpha: int | None = None) -> QColor:
    color = QColor(value)
    if alpha is not None:
        color.setAlpha(alpha)
    return color


def mix(a: str | QColor, b: str | QColor, t: float) -> QColor:
    ca = QColor(a)
    cb = QColor(b)
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(ca.red() + (cb.red() - ca.red()) * t)),
        int(round(ca.green() + (cb.green() - ca.green()) * t)),
        int(round(ca.blue() + (cb.blue() - ca.blue()) * t)),
        int(round(ca.alpha() + (cb.alpha() - ca.alpha()) * t)),
    )


def rgba(hex_color: str, alpha: float) -> str:
    color = QColor(hex_color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha:.3f})"


def make_font(
    size: float,
    weight: int = 500,
    *,
    family: str | None = None,
    letter_spacing: float = 0.0,
    mono: bool = False,
) -> QFont:
    font = QFont()
    if mono:
        font.setFamilies(["JetBrains Mono", "Menlo", "DejaVu Sans Mono", "monospace"])
    else:
        font.setFamilies(
            [family, "Inter", "Inter Variable", "SF Pro Text", "Helvetica Neue", "Segoe UI", "DejaVu Sans"]
            if family
            else ["Inter", "Inter Variable", "SF Pro Text", "Helvetica Neue", "Segoe UI", "DejaVu Sans"]
        )
    font.setPointSizeF(size)
    font.setWeight(QFont.Weight(int(weight)))
    if letter_spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, letter_spacing)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def set_tone(widget: QWidget, tone: str) -> None:
    """Apply a semantic text tone through the global stylesheet."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def build_palette() -> QPalette:
    palette = QPalette()
    pairs = {
        QPalette.ColorRole.Window: CANVAS_BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: CARD_BG,
        QPalette.ColorRole.AlternateBase: CARD_BG_ALT,
        QPalette.ColorRole.ToolTipBase: TEXT,
        QPalette.ColorRole.ToolTipText: PAPER,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: CONTROL_BG,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.PlaceholderText: PLACEHOLDER,
        QPalette.ColorRole.Link: ACCENT,
        QPalette.ColorRole.LinkVisited: ACCENT,
        QPalette.ColorRole.Mid: BORDER,
        QPalette.ColorRole.Dark: BORDER_STRONG,
        QPalette.ColorRole.Light: "#ffffff",
        QPalette.ColorRole.Midlight: BORDER_SOFT,
        QPalette.ColorRole.Shadow: "#8f8a80",
    }
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role, value in pairs.items():
            palette.setColor(group, role, QColor(value))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(FAINT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor(CARD_BG_ALT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor(CARD_BG_ALT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor(BORDER_STRONG))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, QColor(FAINT))
    return palette


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    app.setStyleSheet(APP_STYLESHEET)
    app.setFont(make_font(10.4, 480))


APP_STYLESHEET = f"""
QWidget {{
    color: {TEXT};
}}
QMainWindow, QDialog {{
    background-color: {WINDOW_BG};
}}
QLabel {{
    background: transparent;
}}
QLabel[tone="soft"] {{
    color: {TEXT_SOFT};
}}
QLabel[tone="muted"] {{
    color: {MUTED};
}}
QLabel[tone="faint"] {{
    color: {FAINT};
}}
QLabel[tone="strong"] {{
    color: {TEXT};
}}
QLabel[tone="danger"] {{
    color: {DANGER};
}}
QLabel[tone="success"] {{
    color: {SUCCESS};
}}
QLabel[tone="accent"] {{
    color: {ACCENT};
}}
QStackedWidget {{
    background: transparent;
    border: none;
}}
QLabel#appWord {{
    color: {TEXT};
    letter-spacing: 1.6px;
}}
QLabel#appBadge {{
    color: {MUTED};
    background-color: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 3px;
    padding: 1px 5px;
}}
QLabel#toolbarHint {{
    color: {FAINT};
    padding-right: 4px;
}}
QLabel#previewMeta {{
    color: {FAINT};
    padding-right: 4px;
}}
QLabel#previewSurface {{
    color: #b9b5aa;
    background-color: {PLATE};
    border: 1px solid {PLATE_EDGE};
    border-radius: 4px;
    padding: 10px;
}}
QToolTip {{
    background-color: {TEXT};
    color: {PAPER};
    border: none;
    border-radius: 3px;
    padding: 4px 7px;
    font-size: 11px;
}}
QFrame#sidebar {{
    background-color: {SIDEBAR_BG};
    border: none;
    border-bottom-left-radius: 8px;
}}
QFrame#workspace {{
    background-color: {CANVAS_BG};
    border: none;
    border-bottom-right-radius: 8px;
}}
QFrame#section {{
    background-color: transparent;
    border: none;
}}
QFrame#sectionRule {{
    background-color: {BORDER};
    border: none;
}}
QFrame#metricsStrip {{
    background-color: transparent;
    border: none;
    border-top: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
}}
QFrame#metricDivider {{
    background-color: {BORDER};
    border: none;
}}
QFrame#toolbarSeparator {{
    background-color: {BORDER};
    border: none;
}}
QFrame#card, QFrame#gallerySection {{
    background-color: transparent;
    border: none;
}}
QFrame#subcard {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 5px;
}}
QLineEdit {{
    background-color: {CONTROL_BG};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 3px 7px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QLineEdit:hover {{
    background-color: {CONTROL_HOVER};
}}
QLineEdit:focus {{
    background-color: #ffffff;
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled {{
    color: {FAINT};
    background-color: transparent;
    border-color: transparent;
}}
QLineEdit[cell="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 2px 4px;
}}
QLineEdit[cell="true"]:hover {{
    background-color: {rgba("#1a1917", 0.045)};
}}
QLineEdit[cell="true"]:focus {{
    background-color: #ffffff;
    border: 1px solid {ACCENT};
}}
QLineEdit[invalid="true"] {{
    border: 1px solid {DANGER};
    color: {DANGER};
}}
QComboBox {{
    background-color: {CONTROL_BG};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 2px 22px 2px 7px;
    color: {TEXT};
    min-height: 18px;
}}
QComboBox:hover {{
    background-color: {CONTROL_HOVER};
}}
QComboBox:focus, QComboBox:on {{
    background-color: #ffffff;
    border: 1px solid {ACCENT};
}}
QComboBox:disabled {{
    color: {FAINT};
    background-color: transparent;
    border-color: transparent;
}}
QComboBox[cell="true"] {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 2px 18px 2px 4px;
}}
QComboBox[cell="true"]:hover {{
    background-color: {rgba("#1a1917", 0.045)};
}}
QComboBox[cell="true"]:focus, QComboBox[cell="true"]:on {{
    background-color: #ffffff;
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 20px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{_CHEVRON_DOWN}");
    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    padding: 3px;
    outline: 0px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QComboBox QAbstractItemView::item {{
    min-height: 25px;
    padding: 3px 8px;
    border-radius: 3px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {rgba("#1a1917", 0.055)};
}}
QTableWidget {{
    background: transparent;
    border: none;
    gridline-color: transparent;
    outline: 0px;
    color: {TEXT};
    selection-background-color: transparent;
}}
QTableWidget::item {{
    border-bottom: 1px solid {rgba("#1a1917", 0.075)};
    padding: 0px;
}}
QTableWidget::item:selected {{
    background-color: {rgba("#1a1917", 0.045)};
    color: {TEXT};
}}
QHeaderView {{
    background: transparent;
    border: none;
}}
QHeaderView::section {{
    background: transparent;
    color: {MUTED};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 4px 4px 6px 4px;
}}
QTableCornerButton::section {{
    background: transparent;
    border: none;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px 1px;
}}
QScrollBar::handle:vertical {{
    background: #cbc6ba;
    min-height: 36px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #a9a498;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: none;
    border: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 1px 2px;
}}
QScrollBar::handle:horizontal {{
    background: #cbc6ba;
    min-width: 36px;
    border-radius: 4px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: none;
    border: none;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
}}
QSplitter {{
    background: transparent;
}}
QSplitter::handle {{
    background: transparent;
}}
QSizeGrip {{
    background: transparent;
    width: 14px;
    height: 14px;
}}
QMenu {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    padding: 3px;
}}
QMenu::item {{
    padding: 5px 18px 5px 10px;
    border-radius: 3px;
}}
QMenu::item:selected {{
    background-color: {ACCENT};
    color: #ffffff;
}}
QCheckBox {{
    color: {TEXT_SOFT};
    spacing: 7px;
    background: transparent;
}}
QCheckBox:disabled {{
    color: {FAINT};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 3px;
    background-color: #ffffff;
}}
QCheckBox::indicator:hover {{
    border-color: {MUTED};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    image: url("{_CHECK}");
}}
QCheckBox::indicator:disabled {{
    background-color: transparent;
    border-color: {BORDER_SOFT};
}}
"""
