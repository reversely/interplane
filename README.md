<div align="center">

<img src="design/assets/hero.gif" width="640" alt="Seven registered SBF-SEM planes with the traced basement membrane, stepping through the block">

# Interplane

### An Agent Harness for Cross-Modal Electron Microscopy

Shereen Lee, University of British Columbia

</div>

Interplane is an agent harness that enables AI models to autonomously navigate between transmission
electron microscopy (TEM) and serial block-face scanning electron microscopy (SBF-SEM) data to
investigate and improve automated segmentation.

Applied to human lung tissue, Interplane enables agents to examine segmentation uncertainties,
investigate three-dimensional membrane geometry, consult scientific literature and experimentally
evaluate refinements to existing segmentation methods.

Researchers share the experimental environment with their agents, with the ability to inspect
observations, contribute annotations, revise interpretations and reproduce individual experiments.

The project explores how complementary imaging modalities can support more reliable quantification
of basement membrane thickness, continuity and structural irregularities, while enabling the
discovery of previously unrecognized morphological patterns.

<p align="center"><img src="design/assets/agent-run.gif" width="100%" alt="Screen recording of an autonomous run in the Interplane workspace"></p>

## How it works

### Workflow

The agent starts from the existing segmentation of the TEM fields (A) and the places it struggles
(B). It takes those questions into the registered SBF-SEM planes, where the drawn membrane gives
measurable evidence, such as the length below which runs are rarely real membrane (C). From that
evidence it builds a candidate rule and tests it on training regions only (D). The best passing
rule is frozen and scored once on held-out regions against the unmodified pipeline (E). Every step
is recorded for the researcher (F).

<p align="center"><img src="design/assets/workflow.png" width="100%" alt="Workflow: TEM input and uncertainties, SBF-SEM investigation, candidate rule and training trials, held-out evaluation, ledger"></p>

### System architecture

Two processes front one harness. `interplane mcp` serves the agent's tools over stdio;
`interplane serve` serves the researcher's browser and spawns headless Claude Code runs. Both call
the same harness package, which checks every request, scores through the science modules and
appends to a per-study SQLite ledger. Source data are fetched from NOMAD and verified before use;
literature comes from Valency MCP Bond.

<p align="center"><img src="design/assets/computing.png" width="100%" alt="Components, processes, data stores and external services"></p>

### Contract and definitions

The agent decides what to try; the harness decides how it is judged. Roles, measurement
definitions, permitted corrections, the trial and held-out rules, budgets and the record are fixed
in configuration and enforced in code, so a result means the same thing in every run.

<p align="center"><img src="design/assets/contracts.png" width="100%" alt="Parties, definitions, permitted corrections, trials, held-out evaluation, budgets and record"></p>

Figure sources are in [`design/figures/`](design/figures/); render with
`uvx --with playwright python shot.py workflow computing contracts` from that folder.

## Quick start

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked
uv run python -m interplane fetch --sbf   # download NOMAD sources, verify SHA-256 and calibration
uv run python -m interplane serve         # workspace and presentation on http://127.0.0.1:8788
uv run pytest -q
```

Connect any MCP client to the agent tools (see [`.mcp.json`](.mcp.json)):

```sh
uv run python -m interplane mcp           # stdio MCP server
uv run python -m interplane tools         # print tool schemas
```

Start an autonomous Claude Code run from the study view in the workspace, or watch the narrated
walkthrough at `/presentation`.

## Agent tools

| Tool | Does |
|---|---|
| `uncertainties` | Recurring problems of the current segmentation, from its predictions |
| `evidence` | SBF-SEM plane registration and membrane run lengths |
| `sbf_sites`, `follow` | Follow a drawn-plane site into neighbouring planes |
| `corrections` | The correction registry |
| `trial`, `trials` | Score a correction on training folds; list trials |
| `submit_rule`, `evaluations` | Freeze a trial and score it once on held-out regions |
| `literature` | Search public papers through Valency MCP Bond |
| `report_discovery` | Record a pattern the registry cannot explain |
| `feed` | Ledger events |

Full schemas in [`interplane/harness/tools.py`](interplane/harness/tools.py); the contract in
[`design/CONTRACT.md`](design/CONTRACT.md).

## Example result

Claude Opus 5.5 tested how to separate segmentation artifacts from short, genuine membrane. Using
the SBF-SEM run lengths, it chose hysteresis 0.5 with a 476 nm minimum fragment size. On held-out
regions: Dice 48.8% → 49.4%, interruption error 16.7 → 1.6 per 10 µm, 4 of 5 regions improved.
Retraining on SBF-SEM was tried and rejected.

<details>
<summary>More from the presentation</summary>

<p align="center"><img src="design/assets/tem-challenges.gif" width="100%" alt="Four TEM segmentation challenges"></p>
<p align="center"><img src="design/assets/sbf-sem.gif" width="100%" alt="SBF-SEM planes and a virtual section"></p>
<p align="center"><img src="design/assets/investigation-evaluation.gif" width="100%" alt="Run lengths, trials and held-out evaluation"></p>

</details>

## Repository

```
interplane/            service, science backends, agent runner
interplane/harness/    contract, evaluator, ledger, MCP server
config/                correction registry, vocabulary, verified inputs
models/                segmentation heads
web/                   workspace and presentation
design/                scope, contract, decisions, demo guide
```

## Data

Human lung tissue (Os80_IIb), Charité – Universitätsmedizin Berlin, on
[NOMAD](https://nomad.physik.hu-berlin.de/projects/NE1mfyAZTMGXYMzBg_bhCQ/files). Analysed in
NeXus/HDF5 at native resolution.
