"""macOS Dark Mode visual language for the Flaregen desktop studio."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

CANVAS_BG = "#18181a"
WINDOW_BG = "#18181a"
SIDEBAR_BG = "#202023"
TOOLBAR_BG = "#252528"
CARD_BG = "#232326"
CARD_BG_ALT = "#2c2c2f"
CONTROL_BG = "#2c2c2e"
CONTROL_HOVER = "#3a3a3d"
INSET_BG = "#141416"
PLATE = "#0b0b0d"
BORDER = "#3a3a3c"
BORDER_SOFT = "#2f2f32"
BORDER_STRONG = "#48484a"
TEXT = "#f5f5f7"
TEXT_SOFT = "#d1d1d6"
MUTED = "#a1a1a6"
FAINT = "#7c7c82"
ACCENT = "#0a84ff"
ACCENT_HOVER = "#3b9cff"
ACCENT_DEEP = "#0071e3"
VIOLET = TEXT_SOFT
CYAN = MUTED
SUCCESS = "#30d158"
DANGER = "#ff453a"
WARNING = "#ffd60a"
HAIRLINE = BORDER
PAPER = "#f5f5f7"
PLACEHOLDER = "#6e6e73"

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
    family: str = "SF Pro Text",
    letter_spacing: float = 0.0,
    mono: bool = False,
) -> QFont:
    font = QFont("JetBrains Mono" if mono else family)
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
        QPalette.ColorRole.Base: INSET_BG,
        QPalette.ColorRole.AlternateBase: CARD_BG_ALT,
        QPalette.ColorRole.ToolTipBase: CARD_BG_ALT,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: CONTROL_BG,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: PAPER,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.PlaceholderText: PLACEHOLDER,
        QPalette.ColorRole.Link: ACCENT,
        QPalette.ColorRole.LinkVisited: ACCENT,
        QPalette.ColorRole.Mid: BORDER,
        QPalette.ColorRole.Dark: "#111113",
        QPalette.ColorRole.Light: "#5a5a5e",
        QPalette.ColorRole.Midlight: BORDER_STRONG,
        QPalette.ColorRole.Shadow: "#000000",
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
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#1b1b1d"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#242427"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor("#48484a"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, QColor(MUTED))
    return palette


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    app.setStyleSheet(APP_STYLESHEET)
    app.setFont(make_font(10.5, 480))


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
}}
QLabel#appBadge {{
    color: {MUTED};
    background-color: transparent;
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 1px 6px;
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
    color: {MUTED};
    background-color: {INSET_BG};
    border: 1px solid {BORDER_SOFT};
    border-radius: 8px;
    padding: 10px;
}}
QToolTip {{
    background-color: {CARD_BG_ALT};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 11px;
}}
QFrame#sidebar {{
    background-color: {SIDEBAR_BG};
    border: none;
    border-bottom-left-radius: 12px;
}}
QFrame#workspace {{
    background-color: {CANVAS_BG};
    border: none;
    border-bottom-right-radius: 12px;
}}
QFrame#metricDivider {{
    background-color: {BORDER_SOFT};
    border: none;
}}
QFrame#toolbarSeparator {{
    background-color: {BORDER};
    border: none;
}}
QFrame#card {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER_SOFT};
    border-radius: 10px;
}}
QFrame#subcard {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER_SOFT};
    border-radius: 8px;
}}
QLineEdit {{
    background-color: {CONTROL_BG};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 3px 8px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QLineEdit:hover {{
    background-color: {CONTROL_HOVER};
}}
QLineEdit:focus {{
    background-color: #1b1b1e;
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
    border-radius: 5px;
    padding: 2px 5px;
}}
QLineEdit[cell="true"]:hover {{
    background-color: {rgba("#ffffff", 0.055)};
}}
QLineEdit[cell="true"]:focus {{
    background-color: #161618;
    border: 1px solid {ACCENT};
}}
QLineEdit[invalid="true"] {{
    border: 1px solid {DANGER};
    color: {DANGER};
}}
QComboBox {{
    background-color: {CONTROL_BG};
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 24px 2px 8px;
    color: {TEXT};
    min-height: 18px;
}}
QComboBox:hover {{
    background-color: {CONTROL_HOVER};
}}
QComboBox:focus, QComboBox:on {{
    background-color: #1b1b1e;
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
    border-radius: 5px;
    padding: 2px 18px 2px 5px;
}}
QComboBox[cell="true"]:hover {{
    background-color: {rgba("#ffffff", 0.055)};
}}
QComboBox[cell="true"]:focus, QComboBox[cell="true"]:on {{
    background-color: #161618;
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{_CHEVRON_DOWN}");
    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView {{
    background-color: {CARD_BG_ALT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 4px;
    outline: 0px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #ffffff;
}}
QComboBox QAbstractItemView::item {{
    min-height: 26px;
    padding: 3px 8px;
    border-radius: 5px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {rgba("#ffffff", 0.07)};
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
    border-bottom: 1px solid {rgba("#ffffff", 0.065)};
    padding: 0px;
}}
QTableWidget::item:selected {{
    background-color: {rgba("#ffffff", 0.08)};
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
    padding: 4px 3px 7px 3px;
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
    width: 8px;
    margin: 2px 0px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG};
    min-height: 36px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #6e6e73;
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
    height: 0px;
    background: transparent;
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
    background-color: {CARD_BG_ALT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 5px 18px 5px 10px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {ACCENT};
    color: #ffffff;
}}
QCheckBox {{
    color: {MUTED};
    spacing: 7px;
    background: transparent;
}}
QCheckBox:disabled {{
    color: {FAINT};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid #5a5a5e;
    border-radius: 4px;
    background-color: {CONTROL_BG};
}}
QCheckBox::indicator:hover {{
    border-color: #8e8e93;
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
