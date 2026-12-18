#!/usr/bin/env python3
"""Run the fine-tuned RF-DETR-Seg lens-element model on diagram images.

Intentional separate environment: install requirements-segmentation.txt in a
venv with rfdetr before running this script.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from flaregen.segmentation import (  # noqa: E402
    DEFAULT_CHECKPOINT,
    SegmentationError,
    load_segmenter,
    predict_image,
    render_overlay,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Segment lens elements in patent/optical diagrams with RF-DETR-Seg.")
    parser.add_argument("images", nargs="+", help="Input image path(s)")
    parser.add_argument("--checkpoint", default=str(DEFAULT_CHECKPOINT), help="Fine-tuned checkpoint (.pth)")
    parser.add_argument("--threshold", type=float, default=0.3, help="Confidence threshold (default 0.3)")
    parser.add_argument("--out-dir", default=None, help="Output directory (default: alongside each image)")
    parser.add_argument("--masks", action="store_true", help="Also save boolean masks as .npz")
    args = parser.parse_args(argv)

    try:
        model = load_segmenter(args.checkpoint)
    except SegmentationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    failed = False
    for raw in args.images:
        image_path = Path(raw)
        out_dir = Path(args.out_dir) if args.out_dir else image_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            summary, masks = predict_image(model, image_path, checkpoint=args.checkpoint, threshold=args.threshold)
        except SegmentationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            failed = True
            continue
        stem = image_path.stem
        overlay = render_overlay(image_path, masks, summary, out_dir / f"{stem}_elements.jpg")
        (out_dir / f"{stem}_elements.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        if args.masks and masks is not None:
            import numpy as np

            np.savez_compressed(out_dir / f"{stem}_elements_masks.npz", masks=np.asarray(masks, dtype=bool))
        print(f"{image_path.name}: {summary['count']} element(s) -> {overlay}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
