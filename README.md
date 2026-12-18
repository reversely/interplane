<div align="center">

<img src="web/interplane.svg" width="56" alt="">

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

## Architecture

### Workflow

<p align="center"><img src="design/assets/workflow.png" width="100%" alt="Workflow: TEM input and uncertainties, SBF-SEM investigation, candidate rule and training trials, held-out evaluation, ledger"></p>

### Computing

<p align="center"><img src="design/assets/computing.png" width="100%" alt="Computing: agent, MCP server, harness core, science backends and researcher service"></p>

### Contracts and definitions

<p align="center"><img src="design/assets/contracts.png" width="100%" alt="Roles, budgets, measurement definitions, correction registry and evaluation protocol"></p>

Figure sources are in [`design/figures/`](design/figures/); render with
`uvx --with playwright python shot.py workflow computing contracts` from that folder.

The agent decides what to try; the harness decides how it is judged.

- **Closed registry.** Only corrections in [`config/corrections.json`](config/corrections.json) are accepted.
- **Training first.** `trial` scores on training regions only, in five leave-one-region-out folds.
- **Frozen, then held-out once.** `submit_rule` hashes the change and scores held-out regions a single time against the unmodified pipeline.
- **Measurements, not images.** The agent never receives images or expert drawings.
- **Everything recorded.** Every call, trial and score goes into a hash-chained SQLite ledger per study.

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
