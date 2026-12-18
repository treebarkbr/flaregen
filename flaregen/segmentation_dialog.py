"""Modal dialog for running the optional RF-DETR-Seg lens-element model."""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QThread, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .analysis import default_export_root
from .segmentation import (
    DEFAULT_CHECKPOINT,
    SegmentationError,
    load_segmenter,
    predict_image,
    refine_element_masks,
    render_overlay,
)
from .theme import make_font
from .widgets import HoverButton

THRESHOLD_CHOICES = ["0.20", "0.30", "0.40", "0.50"]
DEFAULT_THRESHOLD = 0.30

Runner = Callable[..., dict[str, Any]]
_MODEL_CACHE: dict[str, Any] = {}


def checkpoint_path() -> Path:
    override = os.environ.get("FLAREGEN_SEG_CHECKPOINT")
    return Path(override).expanduser() if override else DEFAULT_CHECKPOINT


def _cached_segmenter(checkpoint: Path):
    key = str(checkpoint.expanduser().resolve())
    model = _MODEL_CACHE.get(key)
    if model is None:
        model = load_segmenter(checkpoint)
        _MODEL_CACHE[key] = model
    return model


def _runner_accepts_aspherical(runner: Callable[..., Any]) -> bool:
    try:
        parameters = inspect.signature(runner).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        p.name == "aspherical" or p.kind == inspect.Parameter.VAR_KEYWORD
        for p in parameters
    )


def run_segmentation(
    image_path: Path,
    threshold: float,
    out_dir: Path,
    checkpoint: Path,
    *,
    aspherical: bool = False,
) -> dict[str, Any]:
    """Default runner: load checkpoint, predict, refine surfaces, write overlay/JSON."""
    model = _cached_segmenter(checkpoint)
    summary, masks = predict_image(model, image_path, checkpoint=checkpoint, threshold=threshold)
    refined_masks, refinement = refine_element_masks(image_path, masks, aspherical=aspherical)
    summary["refinement"] = refinement
    out_dir.mkdir(parents=True, exist_ok=True)
    overlay_path = render_overlay(
        image_path,
        refined_masks,
        summary,
        out_dir / f"{image_path.stem}_elements.jpg",
        fits=refinement.get("elements"),
    )
    json_path = out_dir / f"{image_path.stem}_elements.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return {
        "summary": summary,
        "overlay_path": str(overlay_path),
        "json_path": str(json_path),
        "out_dir": str(out_dir),
    }


class SegmentWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        image_path: Path,
        threshold: float,
        out_dir: Path,
        checkpoint: Path,
        runner: Optional[Runner] = None,
        parent: QWidget | None = None,
        *,
        aspherical: bool = False,
    ) -> None:
        super().__init__(parent)
        self._image_path = image_path
        self._threshold = threshold
        self._out_dir = out_dir
        self._checkpoint = checkpoint
        self._runner = runner or run_segmentation
        self._aspherical = bool(aspherical)

    def run(self) -> None:
        try:
            if _runner_accepts_aspherical(self._runner):
                result = self._runner(
                    self._image_path,
                    self._threshold,
                    self._out_dir,
                    self._checkpoint,
                    aspherical=self._aspherical,
                )
            else:
                result = self._runner(self._image_path, self._threshold, self._out_dir, self._checkpoint)
        except Exception as exc:  # noqa: BLE001 - surface a concise message in the dialog
            if os.environ.get("FLAREGEN_DEBUG"):
                import traceback

                traceback.print_exc()
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(result)


class SegmentationDialog(QDialog):
    """Fits the model on a diagram chosen from the import card and previews masks."""

    def __init__(
        self,
        image_path: str | Path,
        parent: QWidget | None = None,
        *,
        auto_start: bool = True,
        runner: Optional[Runner] = None,
        out_dir: str | Path | None = None,
        checkpoint: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Lens element segmentation")
        self.setModal(True)
        self.resize(980, 760)
        self.setMinimumSize(820, 620)
        self.setStyleSheet(f"QDialog {{ background-color: {T.CARD_BG}; }}")

        self._image_path = Path(image_path)
        self._threshold = DEFAULT_THRESHOLD
        self._runner = runner
        self._out_dir = Path(out_dir) if out_dir else default_export_root() / "segmentation"
        self._checkpoint = Path(checkpoint) if checkpoint else checkpoint_path()
        self._worker: SegmentWorker | None = None
        self._last_result: dict[str, Any] | None = None
        self._pixmap: QPixmap | None = None
        self._closing = False
        self._auto_start = bool(auto_start)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        title = QLabel("Lens element segmentation", self)
        title.setFont(make_font(20.0, 630, letter_spacing=-0.35))
        title.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        outer.addWidget(title)

        subtitle = QLabel(
            "RF-DETR-Seg isolates each lens element in a patent diagram. Runs locally on CPU or GPU and writes an overlay + JSON into exports/segmentation.",
            self,
        )
        subtitle.setFont(make_font(10.8, 450))
        subtitle.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        subtitle.setWordWrap(True)
        outer.addWidget(subtitle)

        path_row = QHBoxLayout()
        path_row.setContentsMargins(0, 0, 0, 0)
        path_row.setSpacing(10)
        file_label = QLabel(self._image_path.name, self)
        file_label.setFont(make_font(10.6, 500, mono=True))
        file_label.setStyleSheet(f"color: {T.TEXT_SOFT}; background: transparent;")
        file_label.setToolTip(str(self._image_path))
        path_row.addWidget(file_label, 1)
        threshold_label = QLabel("Threshold", self)
        threshold_label.setFont(make_font(9.8, 500))
        threshold_label.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        path_row.addWidget(threshold_label)
        self.threshold_combo = QComboBox(self)
        self.threshold_combo.setFont(make_font(10.4, 500))
        self.threshold_combo.setFixedHeight(28)
        self.threshold_combo.setFixedWidth(78)
        self.threshold_combo.addItems(THRESHOLD_CHOICES)
        self.threshold_combo.setCurrentText(f"{DEFAULT_THRESHOLD:.2f}")
        self.threshold_combo.setToolTip("Confidence threshold for keeping a detected element")
        self.threshold_combo.currentTextChanged.connect(self._on_threshold_changed)
        path_row.addWidget(self.threshold_combo)
        self.aspherical_check = QCheckBox("Aspherical fit (k + r⁴)", self)
        self.aspherical_check.setFont(make_font(10.0, 500))
        self.aspherical_check.setStyleSheet(
            f"QCheckBox {{ color: {T.MUTED}; background: transparent; spacing: 6px; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px; }}"
        )
        self.aspherical_check.setToolTip(
            "For elements marked aspherical, add a conic constant k and an r^4 term to the fitted circle."
        )
        self.aspherical_check.toggled.connect(self._on_aspherical_changed)
        path_row.addWidget(self.aspherical_check)
        outer.addLayout(path_row)

        preview_frame = QFrame(self)
        preview_frame.setObjectName("subcard")
        preview_layout = QVBoxLayout(preview_frame)
        preview_layout.setContentsMargins(10, 10, 10, 10)
        preview_layout.setSpacing(0)
        self.preview_label = QLabel("Run segmentation to preview detected lens elements.", preview_frame)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setFont(make_font(10.8, 460))
        self.preview_label.setStyleSheet(
            f"color: {T.MUTED}; background-color: {T.INSET_BG}; border-radius: 10px; padding: 10px;"
        )
        self.preview_label.setMinimumHeight(300)
        self.preview_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        preview_layout.addWidget(self.preview_label, 1)
        outer.addWidget(preview_frame, 1)

        result_frame = QFrame(self)
        result_frame.setObjectName("subcard")
        result_layout = QVBoxLayout(result_frame)
        result_layout.setContentsMargins(14, 11, 14, 12)
        result_layout.setSpacing(4)
        self.result_label = QLabel("Waiting to run", result_frame)
        self.result_label.setFont(make_font(12.0, 580))
        self.result_label.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        self.result_label.setWordWrap(True)
        result_layout.addWidget(self.result_label)
        self.detections_label = QLabel("The model returns one instance mask per lens element.", result_frame)
        self.detections_label.setFont(make_font(9.6, 450, mono=True))
        self.detections_label.setStyleSheet(f"color: {T.MUTED}; background: transparent;")
        self.detections_label.setWordWrap(True)
        result_layout.addWidget(self.detections_label)
        outer.addWidget(result_frame)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        self.open_btn = HoverButton("Open output folder", None, "ghost", self, height=34)
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_output_folder)
        footer.addWidget(self.open_btn)
        footer.addStretch(1)
        self.close_btn = HoverButton("Close", None, "ghost", self, height=34)
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.close_btn)
        self.run_btn = HoverButton("Run segmentation", "aperture", "primary", self, height=34, min_width=154)
        self.run_btn.clicked.connect(self.start_segmentation)
        footer.addWidget(self.run_btn)
        outer.addLayout(footer)

        self._update_pixmap()

    # -------------------------------------------------------------- behavior

    def threshold(self) -> float:
        try:
            return float(self.threshold_combo.currentText())
        except ValueError:
            return DEFAULT_THRESHOLD

    def _on_threshold_changed(self, _text: str) -> None:
        self._threshold = self.threshold()
        if self._last_result is not None and not self.is_running:
            self.result_label.setText("Threshold changed — run again to refresh the prediction.")
            self.result_label.setStyleSheet(f"color: {T.MUTED}; background: transparent;")

    def aspherical(self) -> bool:
        return bool(self.aspherical_check.isChecked())

    def _on_aspherical_changed(self, _checked: bool) -> None:
        if self._last_result is not None and not self.is_running:
            self.result_label.setText("Aspherical fit changed — run again to refresh the prediction.")
            self.result_label.setStyleSheet(f"color: {T.MUTED}; background: transparent;")

    @property
    def is_running(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def showEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().showEvent(event)
        if self._auto_start:
            self._auto_start = False
            self.start_segmentation()

    def start_segmentation(self) -> None:
        if self.is_running or self._closing:
            return
        if not self._image_path.is_file():
            self._on_failed(f"Image not found: {self._image_path}")
            return
        self._threshold = self.threshold()
        self._last_result = None
        self.open_btn.setEnabled(False)
        self.run_btn.set_busy(True)
        self.run_btn.setEnabled(False)
        self.threshold_combo.setEnabled(False)
        self.aspherical_check.setEnabled(False)
        self.result_label.setText("Segmenting lens elements…")
        self.result_label.setStyleSheet(f"color: {T.TEXT_SOFT}; background: transparent;")
        self.detections_label.setText("Loading checkpoint and running RF-DETR-Seg. First run can take a few seconds.")
        self.preview_label.setPixmap(QPixmap())
        self._pixmap = None
        self.preview_label.setText("Segmenting…")

        worker = SegmentWorker(
            self._image_path,
            self._threshold,
            self._out_dir,
            self._checkpoint,
            self._runner,
            self,
            aspherical=self.aspherical(),
        )
        self._worker = worker
        worker.done.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_finished)
        worker.start()

    def _on_done(self, result: dict[str, Any]) -> None:
        self._last_result = result
        summary = result.get("summary") or {}
        count = int(summary.get("count") or 0)
        detections = summary.get("detections") or []
        avg_conf = sum(float(d.get("confidence") or 0.0) for d in detections) / len(detections) if detections else 0.0
        self.result_label.setText(
            f"{count} lens element{'s' if count != 1 else ''} found"
            + (f" · avg confidence {avg_conf:.2f}" if count else "")
        )
        self.result_label.setStyleSheet(f"color: {T.TEXT}; background: transparent;")
        if detections:
            rows = [
                f"#{i + 1}  conf {float(d.get('confidence') or 0.0):.2f}  bbox {[round(float(v)) for v in d.get('bbox_xyxy', [])]}"
                for i, d in enumerate(detections[:8])
            ]
            if len(detections) > 8:
                rows.append(f"… and {len(detections) - 8} more")
            self.detections_label.setText("\n".join(rows))
        else:
            self.detections_label.setText("No elements above the confidence threshold. Try lowering the threshold.")
        overlay = result.get("overlay_path")
        self._pixmap = QPixmap(str(overlay)) if overlay and Path(str(overlay)).is_file() else None
        if self._pixmap is None or self._pixmap.isNull():
            self._pixmap = None
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText("Overlay image could not be loaded.")
        else:
            self.preview_label.setText("")
            self._update_pixmap()
        self.open_btn.setEnabled(bool(result.get("out_dir")))

    def _on_failed(self, message: str) -> None:
        self._last_result = None
        self.result_label.setText("Segmentation did not run")
        self.result_label.setStyleSheet(f"color: {T.DANGER}; background: transparent;")
        self.detections_label.setText(str(message))
        self.preview_label.setPixmap(QPixmap())
        self._pixmap = None
        self.preview_label.setText("Segmentation unavailable — see the message below.")

    def _on_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()
        if self._closing:
            return
        self.run_btn.set_busy(False)
        self.run_btn.setEnabled(True)
        self.threshold_combo.setEnabled(True)
        self.aspherical_check.setEnabled(True)

    def _update_pixmap(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        area = self.preview_label.size()
        if area.width() < 20 or area.height() < 20:
            return
        scaled = self._pixmap.scaled(
            max(20, area.width() - 12),
            max(20, area.height() - 12),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        super().resizeEvent(event)
        self._update_pixmap()

    def _open_output_folder(self) -> None:
        out_dir = (self._last_result or {}).get("out_dir") or str(self._out_dir)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self._closing = True
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(12000)
        event.accept()
