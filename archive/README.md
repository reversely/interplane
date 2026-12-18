# Interplane

Interplane is a local microscopy workbench. Select an image, mark a region, specify a question and inspect how a serial reconstruction changes under virtual sectioning. Researchers and agents use the same operations and share a revision history.

## Run

Install uv, then run these commands from this directory.

```powershell
uv sync --locked
uv run --locked python -m interplane --open
```

On Windows, `interplane.cmd` starts the same application. The default address is [127.0.0.1:8788](http://127.0.0.1:8788/). Use `--port 0` for an available port or `--root PATH` for a separate investigation store. The service listens on loopback. Anyone with local access to the service can view and edit its records.

## Investigate

1. Choose a field in **Source** or a face under **Contours**. Drag on the image with **Region**. Switch the drawing and segmentation layers independently.
2. Select **Investigate in 3D**. Enter a question and select a serial face. Click the trace or type a station. Supply the scientific assumptions, including spacing, tilt, slab thickness, depth, ribbon width and registration. **Demo profile** offers an editable example through the same form.
3. Orbit the surface and move the section handles. **Save experiment** records the inputs and numerical results. Compare the section with the acquired field and inspect contributing pixels.
4. Use **Operations** to run individual tests. **Start agent** asks for a driver and turn limit. **Follow agent** switches to its observations and lets you return to your own view. Open an activity item for details, repeat a measurement or branch.
5. In **Contours**, propose a path or drag points with **Edit points**. Explain the correction and save it. The current and prior geometries are compared at a shared pose.
6. Use **Export** to download or replay the record. **Investigations** can verify an exported record with the same inputs and operator version. Use [/blind](http://127.0.0.1:8788/blind) for a fresh withheld observation protocol before opening the exploratory viewer.

## Drivers

The offline policy chooses among registered instruments using rules, current measurements and guidance. Codex uses a signed-in Codex CLI. For Claude, copy `.env.example` to `.env`, set `ANTHROPIC_API_KEY` and restart the service. The example specifies Claude Opus 5.5. Check model access with your provider.

Remote runs require explicit sharing consent. Selected image previews, geometry, measurements, research questions and notes may be sent to the model provider and may incur charges. Only use data you are authorized to share. The server validates each proposed operation and computes its result. Providers cannot accept contour edits. Keep `.env`, local records, downloads and recordings private.

## Evidence and limits

The bundled [released acquisition windows](https://nomad.physik.hu-berlin.de/projects/NE1mfyAZTMGXYMzBg_bhCQ) include TEM fields, serial faces, archived overlays and drawing-seeded traces. See `data/acquisitions.json` for provenance. The importer accepts matching local release files through `python -m interplane.source import --sem PATH --tem PATH`. Verify its returned identifier with `python -m interplane.source verify ID` and set `INTERPLANE_COLLECTION` before launch.

The TEM fields and serial stack lack spatial correspondence. Comparing their widths tests plausibility. The section engine supports geometric occupancy and approximate stain attenuation with declared detector assumptions. Its projections require independent physical calibration before experimental interpretation. A dropped face on a fitted surface is a sensitivity check. Blind tests freeze predictions before reveal.

## Verify

```powershell
uv run --locked python -m pytest -q
uv run --locked python tests/browser.py
```

The browser check uses Edge and Playwright, temporary state and the offline driver. Use `--channel chrome` to select installed Chrome. Screenshots and a WebM recording go to `test-results/browser`. No provider key is needed.
