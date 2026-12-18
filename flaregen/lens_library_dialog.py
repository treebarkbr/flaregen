"""Searchable OpticalBench lens library dialog."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .opticalbench import (
    entry_path,
    index_entries,
    parse_and_convert,
    search_entries,
)
from .theme import make_font
from .widgets import HoverButton

MAX_VISIBLE_RESULTS = 300


class LensLibraryDialog(QDialog):
    """Lists the bundled OpticalBench index and returns the chosen file name."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("OpticalBench lens library")
        self.setModal(True)
        self.resize(820, 680)
        self.setMinimumSize(680, 520)
        self.setStyleSheet(f"QDialog {{ background-color: {T.CARD_BG}; }}")

        self._total = len(index_entries())
        self._selected_file: str | None = None
        self._selected_title: str | None = None
        self._rows: list[dict[str, str]] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        title = QLabel("Free lens profiles", self)
        title.setFont(make_font(20.0, 630, letter_spacing=-0.35))
        title.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        outer.addWidget(title)

        subtitle = QLabel(
            "Patent lens prescriptions from OpticalBench. Pick a profile to load its surfaces, glasses and f-number into FlareGen.",
            self,
        )
        subtitle.setFont(make_font(10.8, 450))
        subtitle.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        subtitle.setWordWrap(True)
        outer.addWidget(subtitle)

        self.search_edit = QLineEdit(self)
        self.search_edit.setFixedHeight(36)
        self.search_edit.setFont(make_font(11.5, 490))
        self.search_edit.setPlaceholderText("Search 1,417 lenses by name, patent or example…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_rows)
        self.search_edit.returnPressed.connect(self._on_search_enter)
        outer.addWidget(self.search_edit)

        panel = QFrame(self)
        panel.setObjectName("subcard")
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(8, 8, 8, 8)
        panel_lay.setSpacing(6)

        self.table = QTableWidget(0, 3, panel)
        self.table.setFont(make_font(11.0, 480))
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setFixedHeight(28)
        self.table.horizontalHeader().setFont(make_font(9.4, 620, letter_spacing=0.5))
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionsClickable(False)
        self.table.setCornerButtonEnabled(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        headers = ["Lens", "Source file", "Cache"]
        for col, text in enumerate(headers):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setHorizontalHeaderItem(col, item)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        head.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 250)
        self.table.setColumnWidth(2, 62)
        self.table.verticalHeader().setDefaultSectionSize(35)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(lambda _item: self._accept_selection())
        panel_lay.addWidget(self.table, 1)
        outer.addWidget(panel, 1)

        self.count_label = QLabel("", self)
        self.count_label.setFont(make_font(9.6, 480))
        self.count_label.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        outer.addWidget(self.count_label)

        details = QFrame(self)
        details.setObjectName("subcard")
        detail_lay = QVBoxLayout(details)
        detail_lay.setContentsMargins(14, 11, 14, 12)
        detail_lay.setSpacing(4)
        self.detail_title = QLabel("Select a lens", details)
        self.detail_title.setFont(make_font(12.6, 600))
        self.detail_title.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        detail_lay.addWidget(self.detail_title)
        self.detail_meta = QLabel("Search or browse the list, then load a prescription.", details)
        self.detail_meta.setFont(make_font(10.4, 470))
        self.detail_meta.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        self.detail_meta.setWordWrap(True)
        detail_lay.addWidget(self.detail_meta)
        self.detail_source = QLabel("", details)
        self.detail_source.setFont(make_font(9.3, 450, mono=True))
        self.detail_source.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        self.detail_source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_lay.addWidget(self.detail_source)
        outer.addWidget(details)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        attribution = QLabel(
            "Source: OpticalBench · William J. Claff / PhotonsToPhotos.net. Patent prescriptions belong to their original authors.",
            self,
        )
        attribution.setFont(make_font(9.0, 430))
        attribution.setStyleSheet(f"color: {T.FAINT}; background: transparent;")
        attribution.setWordWrap(True)
        footer.addWidget(attribution, 1)
        self.cancel_btn = HoverButton("Cancel", None, "ghost", self, height=34)
        self.cancel_btn.clicked.connect(self.reject)
        self.load_btn = HoverButton("Load lens", "aperture", "primary", self, height=34, min_width=112)
        self.load_btn.setEnabled(False)
        self.load_btn.clicked.connect(self._accept_selection)
        footer.addWidget(self.cancel_btn, 0, Qt.AlignmentFlag.AlignBottom)
        footer.addWidget(self.load_btn, 0, Qt.AlignmentFlag.AlignBottom)
        outer.addLayout(footer)

        self._refresh_rows()

    @property
    def selected_entry(self) -> dict[str, str] | None:
        if not self._selected_file:
            return None
        return {"file": self._selected_file, "title": self._selected_title or self._selected_file}

    def _refresh_rows(self) -> None:
        query = self.search_edit.text().strip()
        all_matches = search_entries(query)
        matches = all_matches[:MAX_VISIBLE_RESULTS]
        self._rows = matches
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(matches))
        for row, entry in enumerate(matches):
            title_item = QTableWidgetItem(entry["title"])
            title_item.setData(Qt.ItemDataRole.UserRole, entry["file"])
            title_item.setToolTip(f"{entry['title']}\n{entry['file']}")
            title_item.setFont(make_font(11.0, 490))
            self.table.setItem(row, 0, title_item)
            file_item = QTableWidgetItem(entry["file"])
            file_item.setFont(make_font(9.5, 450, mono=True))
            file_item.setForeground(QColor(T.FAINT))
            file_item.setToolTip(entry["file"])
            self.table.setItem(row, 1, file_item)
            cached = entry_path(entry["file"]).exists()
            cache_item = QTableWidgetItem("cached" if cached else "online")
            cache_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            cache_item.setFont(make_font(9.0, 500, mono=True))
            cache_item.setForeground(QColor(T.SUCCESS if cached else T.FAINT))
            self.table.setItem(row, 2, cache_item)
        self.table.blockSignals(False)
        self.table.clearSelection()
        self._selected_file = None
        self._selected_title = None
        self.load_btn.setEnabled(False)
        self.detail_title.setText("Select a lens")
        self.detail_meta.setText("Search or browse the list, then load a prescription.")
        self.detail_source.setText("")
        total = len(index_entries())
        if not total:
            self.count_label.setText("The bundled OpticalBench index is missing.")
        elif not matches:
            self.count_label.setText(f"No lenses match \u201c{query}\u201d across {total:,} entries.")
        elif len(all_matches) > MAX_VISIBLE_RESULTS:
            self.count_label.setText(
                f"Showing the first {len(matches):,} of {len(all_matches):,} lenses — type to narrow the list."
            )
        else:
            self.count_label.setText(f"{len(all_matches):,} lens{'es' if len(all_matches) != 1 else ''} of {total:,}.")
        if matches:
            self.table.selectRow(0)

    def _on_search_enter(self) -> None:
        if self.table.rowCount() == 1:
            self._accept_selection()
        elif self.table.rowCount() > 0:
            self.table.setFocus()
            self.table.selectRow(0)

    def _on_selection_changed(self) -> None:
        items = self.table.selectedItems()
        if not items:
            self._selected_file = None
            self._selected_title = None
            self.load_btn.setEnabled(False)
            return
        row = items[0].row()
        title_item = self.table.item(row, 0)
        if title_item is None:
            return
        filename = str(title_item.data(Qt.ItemDataRole.UserRole) or "")
        title = title_item.text()
        self._selected_file = filename
        self._selected_title = title
        self.load_btn.setEnabled(bool(filename))
        self.detail_title.setText(title)
        self.detail_source.setText(filename)
        path = entry_path(filename)
        if not path.exists():
            self.detail_meta.setText("Not cached yet — FlareGen will fetch this small text prescription when you load it.")
            return
        try:
            entry = parse_and_convert(path.read_text(encoding="utf-8", errors="replace"), filename, title)
        except Exception as exc:  # noqa: BLE001 - show the concrete conversion message
            self.detail_meta.setText(f"Cached, but not importable yet: {exc}")
            return
        meta: dict[str, Any] = entry["meta"]
        parts: list[str] = []
        if meta.get("focal_length"):
            parts.append(f"{meta['focal_length']:g} mm")
        parts.append(f"f/{meta['f_number']:g}")
        parts.append(f"{meta['element_count']} element{'s' if meta['element_count'] != 1 else ''}")
        parts.append(f"{meta['surface_count']} surfaces")
        if meta.get("has_asphere"):
            parts.append("aspheric · base spheres only")
        if meta.get("stop_source") == "F-number":
            parts.append("synthetic front stop")
        self.detail_meta.setText(" · ".join(parts))

    def _accept_selection(self) -> None:
        if self._selected_file:
            self.accept()
