# Handoff

Updated 2026-12-17. Scope is in [design/SCOPE.md](design/SCOPE.md), the harness
contract in [design/CONTRACT.md](design/CONTRACT.md) and the user's decisions in
[design/DECISIONS.md](design/DECISIONS.md).

## Verified (tested on this machine)

| What | Evidence |
|---|---|
| Source readers | All 13 manifest TEM fields: array SHA-256 and NeXus nm calibration. All 8 SBF-SEM files (0025–0031 plus the 0031 drawing): file SHA-256, 4068 × 4638 at 7 nm |
| Encoder | Final-block tokens bit-identical to the earlier cache (T05). Blocks 6 and 12 extracted in one pass on the stride-112 grid, about 90 s per field on CPU |
| W+E overlap heads | `python -m interplane reproduce linear`: all 9 fields match the recorded Dice exactly; five-region **43.5856%** |
| Joint centerline heads | `python -m interplane reproduce joint`: all 9 fields match exactly; five-region **48.8068%** (precision 54.61%, recall 53.23%) |
| Harness contract | `tests/test_harness.py`: roles, order, budgets, request → approve, dispute and discovery consultations, indeterminate closure, numeric-rule validation, freezing, ledger hash chain, MCP listing and errors |
| Triage | Runs on full fields with held-out joint segmentation; profiles at native pitch ([CONTRACT §8](design/CONTRACT.md) for results) |

## Not yet working or not yet verified

1. **Calibrating the classes (blocks actionable cases).** The uncalibrated
   criteria give mostly `multilaminated` or `unclassified` at fine pitch and
   `indeterminate` at coarse pitch. To fix this, scale the profile window and
   smoothing to the segmented membrane width in nm, then calibrate thresholds
   per pitch on training-region drawings.
2. **3D engine:** SBF-SEM plane registration (traces drift 10–20 px per plane),
   SBF segmentation, counterpart search and a seeded ridge tracker checked
   against the 0031 drawing. `counterparts` and `step` currently return *not
   available*.
3. **Rule application and evaluation:** rules are validated and frozen, but
   applying a tracer prior, label rule or flag and scoring it against the
   control (same model, rule off, held-out region) is not built.
4. **46-field TEM manifest:** extend `config/nomad_inputs.json` with the 33
   unannotated fields (hash and calibration checked) and run the held-out heads
   on them.
5. **`refit joint`** is implemented, but it has not been run end to end
   against the reference.
6. **MCP server:** dispatch is unit-tested; a live Claude Code session through
   `.mcp.json` has not been exercised.
7. **UI:** the presentation, research dashboard, microscopy workspace and studio are
   restored from `archive/` (a8df67a) and are under a control-by-control audit
   ([design/UI_AUDIT.md](design/UI_AUDIT.md)). They will be adapted to the loop, not rebuilt.
8. **CI:** the rewritten workflow has not run on GitHub yet.

## Commands

```sh
uv sync --locked
uv run python -m interplane fetch --sbf          # verify or download sources and encoder weights
uv run python -m interplane encode               # tokens for the 9 marked fields
uv run python -m interplane reproduce joint      # exact reproduction check
uv run python -m interplane mcp                  # model verbs over MCP (used by .mcp.json)
uv run python -m interplane pending              # researcher: open consultations and requests
uv run python -m interplane case answer '{"consultation":"q-…","choice":"fused","note":"…"}'
uv run pytest -q
python scripts/check_docs.py
```

## Local state (`.state/`, git-ignored)

`inputs/nomad/` (TEM_nxs_files, SEM_nxs_files), `weights/`, `tokens/` (about
360 MB per field), `runs/` (score maps and refits), `harness/ledger.sqlite`
(the case ledger). `features/` holds the earlier stride-224 cache and is no
longer needed, since `tokens/` supersedes it.

## History

This repository's earlier workspace (SBF-only tracking on crops) is kept
byte-for-byte in `archive/`. The harness was developed in
`basement-membrane-segmentation` (package `bmseg`) and moved here as the
`interplane` package on 2026-12-17. That repository keeps its interfaces, which
are being rerouted to this service.
