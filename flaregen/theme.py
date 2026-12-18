"""Visual language for the Flaregen desktop studio."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont

WINDOW_BG = "#08090a"
CARD_BG = "#0f1011"
CARD_BG_ALT = "#101113"
INSET_BG = "#0b0c0e"
BORDER = "rgba(255, 255, 255, 0.07)"
BORDER_STRONG = "rgba(255, 255, 255, 0.12)"
TEXT = "#f7f8f8"
TEXT_SOFT = "#d6d9de"
MUTED = "#8a8f98"
FAINT = "#626870"
ACCENT = "#ffb35c"
ACCENT_HOVER = "#ffc27a"
ACCENT_DEEP = "#ff8f5c"
VIOLET = "#b58cff"
CYAN = "#5fd4ff"
SUCCESS = "#5bd6a0"
DANGER = "#ff6b6b"
WARNING = "#ffb35c"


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
    family: str = "Inter",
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


APP_STYLESHEET = f"""
QWidget {{
    color: {TEXT};
}}
QToolTip {{
    background-color: #17181c;
    color: #e9ebef;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 11px;
}}
QFrame#card {{
    background-color: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QFrame#subcard {{
    background-color: rgba(255, 255, 255, 0.024);
    border: 1px solid rgba(255, 255, 255, 0.055);
    border-radius: 12px;
}}
QLineEdit {{
    background-color: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 8px;
    padding: 2px 8px;
    color: {TEXT};
    selection-background-color: #3a3d45;
    selection-color: #ffffff;
}}
QLineEdit:hover {{
    background-color: rgba(255, 255, 255, 0.052);
    border-color: rgba(255, 255, 255, 0.11);
}}
QLineEdit:focus {{
    background-color: #131418;
    border: 1px solid rgba(255, 179, 92, 0.62);
}}
QLineEdit:disabled {{
    color: {FAINT};
    background-color: transparent;
    border-color: transparent;
}}
QLineEdit[cell="true"] {{
    padding: 2px 5px;
}}
QLineEdit[invalid="true"] {{
    border: 1px solid rgba(255, 107, 107, 0.72);
}}
QComboBox {{
    background-color: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 8px;
    padding: 2px 22px 2px 8px;
    color: {TEXT};
    min-height: 18px;
}}
QComboBox:hover {{
    background-color: rgba(255, 255, 255, 0.052);
    border-color: rgba(255, 255, 255, 0.11);
}}
QComboBox:focus {{
    border: 1px solid rgba(255, 179, 92, 0.62);
}}
QComboBox:disabled {{
    color: {FAINT};
    background-color: transparent;
    border-color: transparent;
}}
QComboBox[cell="true"] {{
    padding: 2px 16px 2px 5px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {MUTED};
    margin-right: 7px;
}}
QComboBox QAbstractItemView {{
    background-color: #141519;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    padding: 6px;
    outline: 0px;
    color: #e8eaee;
    selection-background-color: rgba(255, 255, 255, 0.085);
    selection-color: #ffffff;
}}
QComboBox QAbstractItemView::item {{
    min-height: 26px;
    padding: 3px 8px;
    border-radius: 6px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: rgba(255, 255, 255, 0.055);
}}
QTableWidget {{
    background: transparent;
    border: none;
    gridline-color: transparent;
    outline: 0px;
    selection-background-color: transparent;
}}
QTableWidget::item {{
    border-bottom: 1px solid rgba(255, 255, 255, 0.04);
    padding: 0px;
}}
QHeaderView {{
    background: transparent;
    border: none;
}}
QHeaderView::section {{
    background: transparent;
    color: #70767f;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
    padding: 4px 4px 7px 4px;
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
    background: rgba(255, 255, 255, 0.13);
    min-height: 36px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(255, 255, 255, 0.24);
}}
QScrollBar::add-line:vertical {{
    height: 0px;
    background: none;
    border: none;
}}
QScrollBar::sub-line:vertical {{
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
QSizeGrip {{
    background: transparent;
    width: 14px;
    height: 14px;
}}
QMenu {{
    background-color: #141519;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 10px;
    padding: 6px;
}}
"""
