# Interface audit

Status: started 2026-12-17. The four interfaces were restored from `archive/`
(commit a8df67a) after the user's correction: the UI "needs to be
*reenvisioned* to be user facing according to needs, NOT thrown in the
garbage. It should be CAREFULLY AUDITED so that every single button has its
place, and the presentation remains the presentation and MUST! be built
upon." On the conditional-prediction and virtual-sectioning modes: "DELETE IT
IF IT ISN'T CORRECT."

## Scope

| Interface | Location | Served by | Static controls found |
|---|---|---|---:|
| Presentation | `web/presentation/` (`index.html`, `story.js`, `volume.js`) | `archive/src/nomad_harness/dashboard.py` routes `/presentation` | 13 |
| Research dashboard | `web/` (overview, research, selection, routes, evidence, flank, challenge, method) | `archive/src/nomad_harness/dashboard.py` | 86 |
| Microscopy workspace | `microscopy/web/` | `microscopy/server.py` (Flask), `images.py`, `store.py` | 39 |
| Studio (3D) | `microscopy/studio/web/` | `microscopy` studio command | 81 |

Controls built dynamically in JavaScript are inventoried during live inspection.

## Method (per control)

1. **Observe live** in a browser (temporary profile, few tabs), including
   alternate states. Record what it does, separately from what the code
   suggests it does.
2. **Trace** the endpoint and data it depends on.
3. **Judge** it against [SCOPE.md](SCOPE.md) and [CONTRACT.md](CONTRACT.md):
   does it serve observe, step-through, apply, the class board, the inbox,
   or the presentation?
4. **Disposition:** keep, adapt (state the change) or delete (state why it is
   incorrect). Gap-era modes are deleted only with evidence that they are wrong.

## Known constraints before live inspection

- **Observed:** the dashboard server imports the old research map, trial
  records, desk, cycle records and grid inference. Those modules are in
  `archive/src/nomad_harness`, and the run state they read was deleted from
  `.nomad` on 2026-12-17. Data-backed dashboard views cannot render their
  former content. Replacing their data sources with the bmseg ledger is part of
  "adapt".
- **Observed:** the workspace's imported collections lived in
  `.nomad/microscopy/workspace.sqlite`, which was deleted. `microscopy/nomad_data.py`
  can re-import from the verified sources, which are now under
  `.nomad/inputs/nomad/` (TEM_nxs_files, SEM_nxs_files).
- **Observed:** the studio's registered S25–S31 view uses 161-pixel crops
  (`volume.js`: "All seven crops are in sample"). The no-crop rule means it
  must be re-pointed to full planes.
- **Observed:** the presentation's data are static files
  (`web/presentation/data/pilot.json`, `study.json`).

## Inventory

To be filled control by control, as a table of control · interface ·
observed behaviour · endpoint · scope role · disposition.

## Dispositions, 2026-12-18 (served by `interplane serve`, port 8788)

Observed live on the reference build (8765/8766/8767) and the interplane build (8788) in a
temporary Chrome profile. "Kept" means the code was copied unchanged; diffs are in git
(commit 768342a is the unchanged copy of the workspace).

| Interface / control | Disposition | Where it lives now | Bound to |
|---|---|---|---|
| Dashboard layout: question heading, study links, image shelf, Activity and outputs (Recent, In progress, Needs attention, Outputs) | Kept (CSS and classes unchanged; `overview.original.html` kept beside it) | `/` (`web/dashboard/`) | `trials`, `evaluations`, `inbox`, agent runs |
| Dashboard image arms (Original, W+E, Overlap, development, best fixed) | Adapted to Original, Joint · control, Rule, Drawing | `/` image shelf | `/api/harness/overlay`, workspace tiles |
| Research map: Findings headline (parent/new Dice, change), Matched comparisons (Precision Δ, Recall Δ, Wins) | Adapted into Experiments and Matched comparisons | `/#experiments` | trial headers, held-out evaluation |
| Run monitor (runs, agents, decisions and exceptions) | Adapted into the Study view: run bar (status, live fold/epoch progress, run picker, trial budget, Start run), Agent column (one card per contract call, refusals shown in full, report), Trials (mean, worst-fold bar, Passes / Fails / Submitted), Held-out and Ledger tabs | `/microscopy?view=study` | `/api/harness/agent/*`, `trials`, `evaluations`, `feed` |
| Worklog | Adapted: ledger events instead of prose entries | `/#worklog` | `feed` |
| Method, Challenge pages, research areas, threads, literature | Not yet ported; they describe the archived TEM-only study | `archive/` (sandbox) | — |
| Workspace: collections, Import, Validation, History, tiles, Compare/Single, Pan, Profile, Region, zoom, 1:1, Raw, Drawings, Display, notes, save, export, serial strip | Kept | `/microscopy` | workspace store (native arrays by SHA-256) |
| Workspace: "Run morphology analysis", run history, join jobs, observation selector (intervals, patches) | Replaced by "Run the 2D → 3D → 2D loop" and the Study view | `/microscopy?view=study` | harness verbs |
| Workspace: Conditional prediction, Virtual sectioning (`prediction.js`, `workbench.js`, `native.js`, `geometry.js`) | Deleted from the interface (archived): they predict hidden gaps from assumed-depth virtual sections, which the scope excludes and the earlier evidence did not support | `archive/workspace-web/` | — |
| Workspace layers | Adapted: Pixels, Segmentation, Correction (any trial; choosing one turns Segmentation on), with Mask / Added / Removed key | TEM view | `/api/harness/overlay` |
| Presentation | Kept unchanged | `/presentation/` | static |
| Studio (3D) | Not yet ported; the SBF-SEM `counterparts`/`step` engine it would show is pending | sandbox only | — |

Tracked gaps: the presentation's TEM chapters still use the earlier 1,000 × 760 crops
(display-only; the no-crop rule asks for full fields); Method/Challenge pages; Studio.
