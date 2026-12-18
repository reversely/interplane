<div align="center">

<img src="web/interplane.svg" width="56" alt="">

# Interplane

**Basement membrane segmentation across TEM and SBF-SEM**

An agent harness that moves between two-dimensional transmission electron micrographs and
serial block-face volumes, runs computational experiments, and improves an existing segmentation,
with every change independently scored and recorded.

</div>

<p align="center"><img src="design/assets/tem-challenges.gif" width="100%" alt="The presentation stepping through four TEM segmentation challenges: curvature, weak contrast, adjacent boundaries and an apparent gap"></p>

## Why

In a transmission electron microscope, a basement membrane appears as a two-dimensional
section of a three-dimensional sheet. It curves, fades, approaches neighbouring boundaries and
occasionally opens. Serial block-face SEM can show whether a faint stretch is still membrane,
whether two bands are one boundary or two, and whether a gap is real or the sheet leaving the
section. Relating those observations across modalities and turning them into a better
segmentation normally takes considerable manual investigation and domain expertise.

<p align="center"><img src="design/assets/sbf-sem.gif" width="100%" alt="Seven registered SBF-SEM planes with the traced membrane, then a virtual section tilting through the estimated surface"></p>

## How it works

<p align="center"><img src="design/assets/harness.svg" width="100%" alt="Harness diagram"></p>

<p align="center"><img src="design/assets/harness.gif" width="100%" alt="The three harness stages in the presentation: examine predictions in TEM, investigate in SBF-SEM, evaluate independently"></p>

The agent decides what to try; the harness holds the contract.

| | |
|---|---|
| **Closed vocabulary** | Only documented, cited corrections in [`config/corrections.json`](config/corrections.json) are accepted (hysteresis, minimum fragment size, retraining on SBF-SEM planes). |
| **Training first** | `trial` scores a change on training regions only, in five leave-one-region-out folds. |
| **Frozen before held-out** | `submit_rule` hashes the change (SHA-256) and scores held-out regions once against the unmodified pipeline. |
| **Measurements, not pixels** | The agent sees measurements from native-resolution NeXus/HDF5 data, never a resampled image. |
| **Ledger** | Every call, trial and score is appended to a hash-chained ledger; researchers can inspect each decision and answer consultations. |

## A recorded run

Claude Opus 5.5 investigates whether short predicted fragments are segmentation artifacts or
genuine short stretches of membrane. It reads the SBF-SEM run lengths, tries filtering rules on
training regions, freezes the best, and the harness scores it once.

<p align="center"><img src="design/assets/agent-run.gif" width="100%" alt="The study view during an autonomous run: agent steps, trials with verdicts, held-out score, ledger and corrected overlays"></p>

<p align="center"><img src="design/assets/investigation-evaluation.gif" width="100%" alt="Run lengths, trials and the held-out evaluation, then Dice and interruptions per field"></p>

| Held-out (5 regions, 9 fields) | Unmodified pipeline | Frozen correction |
|---|---:|---:|
| Dice | 48.8 % | **49.4 %** |
| Interruption error per 10 µm | 16.7 | **1.6** |
| Regions improved | | 4 of 5 |

Correction: hysteresis 0.5 logit with a 476 nm minimum fragment length taken from the SBF-SEM
drawing. One region (T40) got worse, and the record says so. 10 turns, 49 s, US$0.26.

## Data

| | | |
|---|---|---|
| **TEM** | 46 fields, 9 annotated | Basal lamina in 2D, 2048 × 2048 |
| **SBF-SEM** | 7 consecutive planes | Course through tissue, 4068 × 4638 |

Human lung tissue (Os80_IIb), Charité – Universitätsmedizin Berlin, from
[NOMAD upload `NE1mfyAZTMGXYMzBg_bhCQ`](https://nomad.physik.hu-berlin.de/projects/NE1mfyAZTMGXYMzBg_bhCQ/files).
Every input is verified by SHA-256 and NeXus axis calibration and analysed at native resolution.

## Run it

```sh
uv sync --locked
uv run python -m interplane fetch --sbf   # download and verify the NOMAD sources
uv run python -m interplane serve         # workspace and presentation on http://127.0.0.1:8788
uv run python -m interplane mcp           # agent tools over MCP (.mcp.json)
uv run pytest -q
```

Open `http://127.0.0.1:8788/presentation` for the narrated walkthrough, or the study view to start
an autonomous run.

## Read more

- [design/SCOPE.md](design/SCOPE.md): what the loop is and is not
- [design/CONTRACT.md](design/CONTRACT.md): roles, lifecycle and API
- [design/DEMO.md](design/DEMO.md): recording an autonomous run
- [design/DECISIONS.md](design/DECISIONS.md): the researcher's decisions
- [HANDOFF.md](HANDOFF.md): verified state and remaining work

<sub>Shereen Lee, University of British Columbia. The earlier interplane workspace is kept in [`archive/`](archive/).</sub>
