# Lens-element segmentation model (RF-DETR-Seg)

Auto-labeled `lens_element` instance segmentation for optical patent/lens diagrams.

## Artifacts

The trained checkpoint is kept outside git because it is 130 MB:

```
data/models/lens-element-seg-rfdetr-small-576/
  flaregen_lens_seg_rfdetr_small_576_best.pth   # inference checkpoint (checkpoint_best_total)
  checkpoint_best_ema.pth                        # source EMA weights
  training_config.json
  training_summary.json
  metrics.csv
  test_prediction_summary.json
  test_predictions/                              # five test overlays
```

Download or regenerate it from the private Kaggle kernel:
`https://www.kaggle.com/code/gulugulup/flaregen-lens-element-segmentation-rf-detr`

```bash
kaggle kernels output gulugulup/flaregen-lens-element-segmentation-rf-detr -p /tmp/kaggle_output
mkdir -p data/models/lens-element-seg-rfdetr-small-576
cp /tmp/kaggle_output/artifacts/* data/models/lens-element-seg-rfdetr-small-576/
```

## Training setup

- Architecture: `RFDETRSegSmall`, `num_classes=1`, resolution 576 (`square_resize_div_64=true`)
- Data: `gulugulup/lens-element-segmentation-opticalbench` (100 images, 783 elements, splits 69/15/16)
- 50 epochs, batch 4, grad accumulation 2, LR 1e-4, EMA, seed 42, T4 GPU
- Training time: 873.7 s (~14.6 min)
- Notebook: `training/kaggle/train_lens_seg.ipynb`
- Kernel push: `training/kaggle/kernel-metadata.json`

## Metrics

Held-out test (16 images, 124 element ground truths):

| Metric | Value |
|---|---:|
| Box mAP@50 | 0.909 |
| Box mAP@50:95 | 0.584 |
| Mask mAP@50 | 0.831 |
| Mask mAP@50:95 | 0.457 |
| Precision / Recall / F1 | 0.781 / 0.806 / 0.794 |

Best validation EMA point: mask mAP@50 0.847, mask mAP@50:95 0.469, box mAP@50 0.920.
Five test overlays produced 3, 5, 6, 4, and 6 detections with average confidence 0.51–0.84.

The test set is small and auto-labeled from OpticalBench drawings, so metrics measure agreement with the QA-filtered automatic labels rather than human ground truth. Main known error modes are tiny elements, merged cemented groups, and unusual diagram styles.

## Run inference locally

Keep segmentation dependencies out of the desktop app environment:

```bash
python3 -m venv /tmp/seg_venv
/tmp/seg_venv/bin/pip install -r requirements-segmentation.txt
/tmp/seg_venv/bin/python scripts/predict_elements.py path/to/diagram.png --out-dir /tmp/seg_out
```

Outputs `<stem>_elements.jpg` (clean fitted outlines + boxes/confidences) and `<stem>_elements.json`. Add `--masks` for an `.npz` boolean mask array. On CPU (Ryzen 5 3400GE), model load took ~1.8 s and a 1412×906 test image took ~4.7 s.

### Surface refinement

Each predicted mask is cleaned on the original grayscale diagram:

1. **Subpixel edge extraction** (`flaregen/surface_fit.py`): for every row, find the left/right mask bounds, estimate paper and ink levels, and compute intensity-weighted centroids of dark anti-aliased ink within ±3 px of each bound.
2. **Optical-axis estimate**: when `y_axis` is not supplied, preliminary unconstrained circle fits over all element surfaces are pooled with a MAD-filtered weighted median; mask-bounding-box centres are only a fallback. This avoids bias from clipped/over-extended predicted masks.
3. **Circle fit**: 2-point RANSAC for `(x - x_c)² + (y - y_axis)² = R²` with 0.75 px inliers, then `scipy.optimize.least_squares` orthogonal residual refinement. The axis row stays fixed, so each surface has only `x_c` and `R`.
4. **Aspherical option**: `--aspherical` (or the UI checkbox) adds conic constant `k` and an `r⁴` term via a bounded least-squares fit centred on the same axis. Use `--aspherical-indices 2,4` (1-based) for selected elements, or `--no-refine` to keep raw masks.
5. **Mask rebuild and fallback**: fitted curves are supersampled and rasterized back to masks. A refined mask is accepted only when both surfaces fit, RMS ≤ 1 px, and IoU with the predicted mask ≥ 0.35 (dataset builder uses 0.50); otherwise the original mask is kept and the reason is stored in `refinement.elements[*].fallback_reason`.

`scripts/build_dataset.py` applies the same fitter to projected masks using the calibrated `figure_origin_y` axis, stores per-element fit records in `dataset_manifest.json`, and draws the fitted outlines in QA overlays.

## Data provenance / license

Labels and source figures derive from OpticalBench (`photonstophotos.net`). No explicit redistribution license was found on the site, so the Kaggle dataset is private and `data/` is git-ignored. Public redistribution of the images or derived annotations needs permission/attribution confirmation from the source. The RF-DETR-Seg code and pretrained base weights are Apache-2.0.
