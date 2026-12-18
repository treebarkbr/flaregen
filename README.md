# FlareGen

Native PySide6 desktop studio for turning lens prescriptions and patent diagrams into physically traced ghost-flare sprites and color data for Roblox lens flares.

## Features

- **Prescription editor**: edit radius, thickness, glass, semi-diameter, stop and coating per surface with live re-tracing.
- **Ghost analysis**: traces multi-bounce ghosts, ranks them and exports sprite sheets, layout images, JSON data and ZIP packs.
- **OpticalBench lens library**: search 1,417 free patent-lens entries from [OpticalBench / PhotonsToPhotos](https://photonstophotos.net/GeneralTopics/Lenses/OpticalBench/OpticalBench.htm), then load surfaces, glasses, f-number and field angle into the editor. Prescriptions are fetched on demand and cached locally in `~/.cache/flaregen/opticalbench`; the repo bundles only the title/file index.
- **Diagram import**: OCR table parsing (Tesseract) plus optional OpenAI vision parsing when `OPENAI_API_KEY` is set.
- **Lens-element segmentation**: optional local RF-DETR-Seg model that isolates each lens element in a diagram, refines each surface with subpixel edge-centroid circle fitting (optional aspherical conic `k` + `r⁴` terms), and writes a clean overlay image + JSON. Launch it from **Diagram import → Segment elements**.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# system dependency for OCR import:
#   Debian/Ubuntu: sudo apt install tesseract-ocr
.venv/bin/python run.py
```

For lens-element segmentation, an optional checkpoint is required at:

```
data/models/lens-element-seg-rfdetr-small-576/flaregen_lens_seg_rfdetr_small_576_best.pth
```

The checkpoint is not committed (130 MB). Install inference dependencies and run the CLI or the UI action:

```bash
.venv/bin/pip install -r requirements-segmentation.txt
.venv/bin/python scripts/predict_elements.py path/to/diagram.png --out-dir exports/segmentation
# optional: disable refinement / mark aspherical elements (1-based indices)
.venv/bin/python scripts/predict_elements.py path/to/diagram.png --out-dir exports/segmentation --no-refine
.venv/bin/python scripts/predict_elements.py path/to/diagram.png --out-dir exports/segmentation --aspherical --aspherical-indices 2,4
```

See [`training/README.md`](training/README.md) for model metrics, training setup and how to download the checkpoint from the private Kaggle kernel.

## Data availability

- **Included in the repo**: OpticalBench title/file index (`flaregen/data/opticalbench_index.json`) and the app's presets/glass catalogs.
- **Fetched on demand**: individual OpticalBench `.txt` patent prescriptions, cached under `~/.cache/flaregen/opticalbench` (set `FLAREGEN_OPTICALBENCH_DIR` to override).
- **Not in the desktop app**: original patent figure images from PhotonsToPhotos are not downloaded or shown by the lens library; the app renders its own ray layout. The 100 source diagrams under `data/dataset/source_images/` were downloaded only to build the segmentation dataset and are git-ignored.
- **Dataset/checkpoint artifacts**: stored under git-ignored `data/`. The Kaggle dataset is private because OpticalBench has no explicit redistribution license; the training notebook and model card are in `training/`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The suite covers OpticalBench parsing/conversion, the lens library dialog, segmentation utilities/dialog, and offline UI interactions. Environment variables: `QT_QPA_PLATFORM=offscreen` for headless runs, `FLAREGEN_OPTICALBENCH_DIR` for an alternate prescription cache, `FLAREGEN_SEG_CHECKPOINT` for an alternate segmentation checkpoint.

## Project layout

```
flaregen/            desktop app, optics, rendering, parsing, OpticalBench, segmentation and surface-fit modules
scripts/             dataset builder and segmentation CLI
training/            Kaggle RF-DETR-Seg notebook, kernel metadata and model card
tests/               unittest suite
run.py               desktop app entry point
requirements.txt     desktop app dependencies
requirements-segmentation.txt   optional model inference dependencies
```
