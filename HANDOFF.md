# Handoff

Updated 2026-12-18. The recorded demo and its results are in [design/DEMO.md](design/DEMO.md). Scope is in [design/SCOPE.md](design/SCOPE.md), the harness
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
| SBF-SEM evidence | `evidence` verb: translation registration of all 7 native planes (peak z 59–84), run lengths of the 0031 drawing, fragment floor 476 nm (runs below hold 1.6% of 98.4 µm) |
| Study loop | `trial` (training folds only, budgeted, headed records), `submit_rule` (freeze, then held-out once per digest). 14 trials (8 researcher, 6 model) and one held-out score in the local ledger |
| Held-out improvement | Frozen continuity rule (extend 0.5 logit, floor 476 nm): five-region Dice **48.81% → 49.36%** (+0.55 pp; precision +3.47, recall +1.14); 4/5 regions improve, T40 −5.92 (T46) |
| Live MCP agent | Headless Claude Code, model role, `run-e109f30954`: vocabulary → evidence → 6 trials → submit_rule, 11 turns, 80 s, US$0.30 |
| Interfaces on 8788 | `/` dashboard (original layout bound to the ledger), `/microscopy` workspace (Import, native tiles, Segmentation and Rule layers), Study view (agent start, transcript, trials, held-out, ledger), `/presentation/`; checked in Chrome |
| Triage | Runs on full fields with held-out joint segmentation; profiles at native pitch ([CONTRACT §8](design/CONTRACT.md) for results) |

## Not yet working or not yet verified

1. **Calibrating the classes (blocks actionable cases).** The uncalibrated
   criteria give mostly `multilaminated` or `unclassified` at fine pitch and
   `indeterminate` at coarse pitch. To fix this, scale the profile window and
   smoothing to the segmented membrane width in nm, then calibrate thresholds
   per pitch on training-region drawings.
2. **Per-site 3D engine:** registration is built (`interplane/sbf.py`); SBF
   segmentation, counterpart search and the seeded ridge tracker are not.
   `counterparts` and `step` return *not available*, so the study verbs enter the loop.
3. **Rules beyond `continuity`:** label rules and flags are validated and
   frozen but have no application. The T40/T46 regression is the open question
   (see DEMO §5).
4. **46-field TEM manifest:** extend `config/nomad_inputs.json` with the 33
   unannotated fields (hash and calibration checked) and run the held-out heads
   on them.
5. **`refit joint`** is implemented, but it has not been run end to end
   against the reference.
6. **MCP server:** dispatch is unit-tested; a live Claude Code session through
   `.mcp.json` has not been exercised.
7. **UI:** dispositions are in [design/UI_AUDIT.md](design/UI_AUDIT.md). Not yet
   ported: Method and Challenge pages, research areas and literature, Studio 3D.
   The presentation's TEM chapters still use the earlier display crops.
8. **Demo media** (`design/demo/`) is git-ignored: it shows unpublished NOMAD
   images. The live-run recording was overwritten by a replay; re-record with
   `--start` for a live video.
9. **CI:** the rewritten workflow has not run on GitHub yet.

## Commands

```sh
uv sync --locked
uv run python -m interplane fetch --sbf          # verify or download sources and encoder weights
uv run python -m interplane encode               # tokens for the 9 marked fields
uv run python -m interplane reproduce joint      # exact reproduction check
uv run python -m interplane import-lung          # register the verified lung subset in the workspace
uv run python -m interplane serve                # http://127.0.0.1:8788/ dashboard, /microscopy, study
uv run python -m interplane mcp                  # model verbs over MCP (used by .mcp.json)
uvx --with playwright python scripts/record_demo.py [--start]   # screen-record the demo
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
