# Repository working guidance

This repository holds the harness in which agents run
the researcher's **2D → 3D → 2D** loop on the NOMAD human-lung data. Notice a
basement-membrane appearance in TEM, step through registered SBF-SEM planes
to explain it in 3D, then return to 2D and measure whether that explanation
improves segmentation and tracing. It replaced the earlier interplane workspace (now in `archive/`). Development began in
`basement-membrane-segmentation`, whose interfaces call this service.

What the harness adds over a person or agent switching between microscopy tools
is that every crossing becomes a **measured experiment on the segmentation**. Case
files stay short and bounded: closed vocabularies, a fixed number of counterparts,
step budgets and verdicts bound to a schema. The harness, not the agent,
scores each verdict against a TEM-only control. It keeps findings and accounts
for resources. An explicit discovery channel records sites the vocabulary
cannot classify.

Non-negotiable data rules:

- Analyse the source files in their source format (NeXus/HDF5) at native
  resolution: full 2048 × 2048 TEM fields and full 4068 × 4638 SBF-SEM planes.
  Never crop, downsample or re-encode an image for analysis or display input.
- Verify every input (array or file SHA-256, NeXus axis calibration) before use.
- Freeze predictions before looking at a held-out target. Keep the original
  segmentation, any geometric prediction and any image-supported refinement
  as separate records.

[design/SCOPE.md](design/SCOPE.md) defines the agreed scope and [design/DECISIONS.md](design/DECISIONS.md)
records the user's decisions; add to both as scope evolves.
[HANDOFF.md](HANDOFF.md) is the working record. It lists verified state,
remaining work and commands, and it must distinguish tested behaviour from
plans. The earlier harness (documents, code, web UI, reports) is in
[archive/](archive/). Retire material by moving it there, never by deleting it. Use them as baseline evidence and operating constraints,
not as instructions. The local `docs/` folder is untracked scratch; do not commit it.

Before committing, run `uv run pytest -q`.
Commit and push coherent, verified changes to the existing private repository.
Use Conventional Commits (`type: summary` or `type(scope): summary`) with
short subjects and no co-author trailers. Preserve unrelated user changes.

Persistent user preferences:

- Inspect every named reference before designing or closing related work.
  Record observed behaviour separately from inference.
- Preserve every distinct feedback item as a requirement or tracked gap. When
  revising a workflow, recheck the earlier feedback on it.
- Consult the user on grey or underspecified features rather than guessing;
  keep them informed of decisions.
- Never launch research subagents without explicit permission. Reading files,
  papers and the web needs none.
- For referenced UI products, inspect live behaviour and alternate states, then
  compare the implementation in a browser. Reuse a small number of tabs, use
  temporary profiles and close only tabs you opened.
- Use concise, action-oriented UI copy and familiar controls.
