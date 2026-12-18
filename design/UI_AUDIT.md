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
