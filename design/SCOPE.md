# Scope: an agent harness for the TEM → SBF-SEM → TEM loop

Status: agreed scope as of 2026-12-17. Each item is labelled **[decided]**
(the user said so), **[observed]** (checked against data, code or literature)
or **[proposed]** (an inference awaiting confirmation). Decisions are
recorded with the user's wording in [DECISIONS.md](DECISIONS.md). Current
implementation state is in [HANDOFF.md](../HANDOFF.md).

## 1. What this is

**[decided]** The aim is a harness in which agents autonomously run the loop a
researcher runs when moving between TEM and serial SBF-SEM:

1. **Observe (2D).** Notice a basement-membrane appearance in a TEM field.
2. **Explain (3D).** Step through registered SBF-SEM planes to find out what
   3D configuration produces that appearance.
3. **Apply (2D).** Return to TEM and use the explanation to improve
   segmentation and tracing.

This loop "joins" the two data streams. It is common, established practice:
researchers screen in TEM and do the more expensive SBF-SEM tracing when
something is observed. Papers rarely state the loop explicitly, but it is how
the field thinks about the two modalities.

**[decided]** It is **not**:

- gap prediction or virtual-section interpolation (tried earlier, did not work);
- benchmark chasing (a good demonstration is welcome, but better Dice alone is
  not the goal);
- a product with no meaning to a working researcher;
- an obliquity- or width-correction demonstration.

**[decided]** The output must be undeniably useful to humans and agents for
explaining 2D phenomena with 3D step-throughs.

## 2. What the harness adds over "an agent between two viewers"

**[decided]** Researchers already use highly specific tools for each modality.
Nothing stops someone from connecting Claude to Fiji and IMOD over MCP. This
harness must add something different. **[proposed, accepted as direction]**:

- **Every crossing is a measured experiment on the segmentation.** A verdict
  from the 3D step-through becomes a rule or prior applied to TEM. The harness,
  not the agent, scores it against a TEM-only control on held-out fields.
- **Findings accumulate.** Verdicts are kept per appearance class, so later
  cases build on earlier ones. They do not restart from scratch.
- **Evaluation is independent.** The agent that proposes cannot grade itself,
  and predictions are frozen before the target is inspected.
- **Resources are accounted for.** Case budgets bound cost and wandering.

## 3. Case files are short and bounded

**[decided]** Case files must not be long, undirected streams of thought.
**[decided]** Classes must be actionable. Broad qualitative labels ("there's a gap") reproduce the fuzziness of earlier runs, so membership is computed from measurements in nm and the noise floor, and rules carry numbers. There
must be constraints even though the outcome is unknown.

**[proposed]** The smallest meaningful loop for an agent to automate:

| Stage | Bound |
|---|---|
| Site | One TEM site, chosen by triage from the segmentation, stratified by pixel pitch |
| Appearance class | Derived by the harness from measurements: `fused`, `separate`, `multilaminated`, `thickened`, `discontinuous`, `indeterminate`, `unclassified`, with terms bound to canonical sources ([config/vocabulary.json](../config/vocabulary.json)). The actor confirms or disputes; it does not label by eye |
| Counterparts | Fixed K = 3 SBF-SEM locations of the same class and compartment |
| Step-through | K = 3 counterparts × all 7 planes (21 steps); outcomes implied by measured class changes: `persists`, `splits`, `merges`, `interrupts`, `thickens`, `leaves_plane` |
| Verdict | Schema-bound: which 3D configuration explains the class, with cited planes |
| Apply | One quantitative rule (numeric tracer parameters, or a label rule with a measurable condition) applied to all TEM sites of that class |
| Score | Harness-computed, against a TEM-only control |

**[proposed]** A **discovery channel** records sites that fit no class
(`unclassified`), so that the vocabulary can grow under review instead of
being forced.

**[proposed]** How a narrative explanation can improve a trace: verdicts become
(a) tracer priors, such as "expect a split within N nm, follow both branches",
and (b) label rules, such as "faint segments adjacent to contact are
membrane". Both are testable on held-out TEM.

## 4. Realistic practice in this data's community

**[observed]** These points come from the papers read; details are in the archive
literature map.

- Contributors (Ochs and Timm at Charité; Mühlfeld, Schneider and Wrede at
  Hannover) use TEM to screen regions of interest before volume EM.
- Volume data is read by walking through aligned stacks and tracing every nth
  plane.
- 3D explains 2D appearance classes (Lettau 2022, with Timm as co-author).
- Quantification is done with 2D stereology.
- SBF-SEM backscatter information depth is about 12–25 nm (He 2018).
- Oblique sectioning inflates apparent width (Jensen, Gundersen and Østerby;
  Viana 2022).
- Wan 2017 distinguishes verification from validation.
- Agent "sleepwalking" (AILA) is a known failure mode, which motivates the bounds above.

## 5. Data rules

- **[decided]** Use the source files in their source format (NeXus/HDF5) at
  native resolution. **No crops**: "this is literally the whole point of
  microscopy". The analysis covers full 2048 × 2048 TEM fields and full
  4068 × 4638 SBF-SEM planes at 7 nm.
- **[decided]** TEM scope is **all 46 fields**. The manifest will be extended
  from 13 to 46 fields with hash and calibration checks. The held-out heads
  will run on the 33 unannotated fields.
- **[observed]** TEM pitches are 15.61, 5.51 and 3.38 nm. Nine fields have
  drawings, in five exclusion regions (T01, T24, T28, T32, T40).
- **[observed]** SBF-SEM has 7 planes (0025–0031) plus a drawing on 0031. The
  section thickness is uncertain: the README gives about 70 nm, the NeXus sample
  record 50 nm, and the cut step is unverified.
- **[decided]** The UI should be deployable and fetch data from NOMAD.
  **[observed]** The upload is marked unpublished. Anonymous raw access works
  and CORS reflects the origin. Do not rehost images without confirmation from
  the data owners (Sara Timm, Charité; Christoph Koch, HU Berlin).

## 6. 2D segmentation used by the loop

- **[decided]** Use the **W+E overlap** model (archived baseline, 43.59%
  five-region Dice).
- **[decided]** Also add the **joint centerline model's protocol**, implemented
  cleanly without the experiment history (48.81% on the same nine drawings).
  **[observed]** The protocol, as recovered from the earlier code:
  - 9 native features (intensity plus mean and std at 50/100/250/500 nm) and
    384 block-6 DINOv2 ViT-S/14 tokens;
  - a 16-unit tanh head (AdamW, lr 1e-3, weight decay 0.01, 12 epochs, batch
    1024, seed 0) on 4096 drawn and 4096 unmarked pixels per field;
  - drawn rows weighted by inverse occupancy of their nearest skeleton site;
  - unmarked rows weighted by (2·rank − 1)/n of a linear W+E teacher's logit;
  - loss: weighted BCE plus the mean over drawings of (1 − mean sigmoid at
    skeleton pixels);
  - threshold calibrated on the training fields; scores averaged over the
    stride-112 overlap grid.
- **[observed]** Caveat: both numbers come from the same nine reused drawings
  and a single training draw. T40 lost recall under the joint model.

## 7. 3D step-through

- **[decided]** **Seeded native tracking.** The loop proposes seeds. An
  image-only ridge tracker follows the membrane across registered planes, and
  the 0031 drawing checks it.
- **[observed] Requirements from the first spike.** It was built outside the
  harness on crops and was rejected for both reasons:
  - **Register planes before tracking.** Traces drift 10–20 px per plane, and
    phase correlation alone was inconclusive. Apparent 51–65° inclinations were
    confounded by drift.
  - **Set a noise floor.** Measure station-to-station variation before calling
    an outcome. Per-plane outcomes in the spike were indistinguishable from noise.
  - **Normalize classes per modality.** Uncalibrated thresholds labelled 219 of
    329 TEM sites `faint` and 243 of 284 SBF stations `double`.
  - **Stratify triage by pitch.** Every spike exemplar came from the coarsest
    field, T05 at 15.61 nm.
  - **Give flag-only rules their own check.** Most apply-rule transforms were
    no-ops or were scored with the wrong yardstick.
  - **Use enough context in the 3D pane.** About 400 nm windows were
    unreadable. Show full-plane context with aligned profile overlays.

## 8. Interface

**[decided]** A clean, interpretable, deployable web application that starts
the harness and fetches data from NOMAD. **[proposed]** It has three panes plus
a class board:

| 2D observe | 3D step-through | 2D apply |
|---|---|---|
| Full TEM field with segmentation and the selected site | Registered SBF-SEM planes with the tracked membrane, stepped plane by plane | The TEM field with the rule applied and the measured change against the control |

The class board shows each appearance class, its verdicts and its scored effect.
The UI comes after the loop works inside the harness.

## 9. Platform and portability

- **[decided]** This repository is the development sandbox. The work will be
  ported to the separate `interplane` repository, so interfaces should stay
  compatible with it. **[observed]** That repository has SBF-only operations
  (registration, independent tracking, contour comparison, virtual TEM
  acquisition), a ledger and a blind policy. Its data are drawing-seeded traces
  on 1024 × 960 crops, which the no-crop rule now excludes for analysis.
- **[decided]** The earlier harness was impractical and has been carved out.
  Its documents and results are in `archive/` and its code is in git history.
  The codex investigator adapter was removed at the user's request.
  **[decided]** Agents are invoked through an MCP server (Claude now), with
  OpenAI-style tool schemas exported for a later OpenAI-compatible runtime.

## 10. Open questions for the user

- Confirmation of the cited vocabulary binding and the calibration plan for its thresholds ([CONTRACT §8](CONTRACT.md)).
- Hosting the UI given the unpublished status of the upload.
