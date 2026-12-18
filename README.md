<div align="center">

<img src="web/interplane.svg" width="56" alt="">

# Interplane

### An Agent Harness for Cross-Modal Electron Microscopy

Shereen Lee, University of British Columbia

</div>

<br>

When researchers examine a basement membrane under a transmission electron microscope, they are
seeing a two-dimensional representation of a three-dimensional biological structure.

Following that structure through an image can be difficult. It curves, becomes faint, approaches
neighbouring cellular boundaries and occasionally contains genuine openings.

<p align="center"><img src="design/assets/tem-challenges.gif" width="100%" alt="Four TEM segmentation challenges: curvature, weak contrast, adjacent boundaries and an apparent gap"></p>

With serial block-face scanning electron microscopy, researchers can follow these structures
through successive layers of tissue, resolving ambiguities such as whether a faint stretch is still
membrane, whether two adjacent bands are one boundary or two, and whether an apparent gap is a
genuine opening or the sheet leaving the section.

<p align="center"><img src="design/assets/sbf-sem.gif" width="100%" alt="Seven registered SBF-SEM planes with the traced membrane, then a virtual section tilting through the estimated surface"></p>

But relating observations across imaging modalities, tracing individual structures and translating
those observations into improvements in automated segmentation requires considerable manual
investigation and domain expertise.

## Interplane

Interplane is an agent harness that allows AI models to autonomously navigate between TEM and
SBF-SEM observations, conduct computational experiments and develop improvements to existing
segmentation methods.

<p align="center"><img src="design/assets/harness.svg" width="100%" alt="The harness: the agent examines predictions in TEM, investigates in SBF-SEM and proposes a change; the harness evaluates it independently and records every step in a ledger"></p>

The agent chooses what to investigate and what to try. The harness decides how it is judged:
changes come from a registry of documented corrections, are tested on training regions first, and
are frozen before a single evaluation on held-out regions against the unmodified pipeline. Every
observation, experiment and result is kept in a hash-chained ledger.

## An investigation

We are working with 46 transmission electron micrographs of human lung tissue and a seven-plane
serial block-face acquisition. Starting with an existing segmentation model, Claude Opus 5.5
examines its predictions, identifies recurring uncertainties and investigates potential
improvements using the available microscopy data.

<p align="center"><img src="design/assets/agent-run.gif" width="100%" alt="Screen recording of an autonomous run in the Interplane workspace"></p>

In this run, the agent investigates how to distinguish isolated segmentation artifacts from short,
genuine stretches of basement membrane. It examines the distribution of annotated membrane lengths
in the SBF-SEM acquisition, develops a candidate filtering rule and evaluates its effect on TEM
segmentation.

<p align="center"><img src="design/assets/investigation-evaluation.gif" width="100%" alt="Membrane run lengths, trials and the held-out evaluation"></p>

On held-out regions, the frozen rule raised Dice from 48.8% to 49.4% and reduced the interruption
error against expert drawings from 16.7 to 1.6 per 10 µm. It improved four of five regions; the
fifth got worse, and the record shows it.

Through Valency MCP Bond, the agent can also retrieve scientific literature to inform its
methodology and document the basis for its decisions. Researchers can inspect individual decisions,
contribute annotations and pursue alternative approaches alongside their agents.

## Objective

To make this process repeatable across segmentation challenges, allowing agents to exploit
complementary imaging data to improve morphological measurements and investigate previously
unrecognized biological structures.

## Running Interplane

```sh
uv sync --locked
uv run python -m interplane fetch --sbf   # download and verify the source data
uv run python -m interplane serve         # workspace and presentation at http://127.0.0.1:8788
uv run python -m interplane mcp           # agent tools over MCP
uv run pytest -q
```

The presentation is at `/presentation`. Design documents are in [design/](design/), and the
current state of the work is in [HANDOFF.md](HANDOFF.md).

## Data

Human lung tissue (Os80_IIb), Charité – Universitätsmedizin Berlin, published on
[NOMAD](https://nomad.physik.hu-berlin.de/projects/NE1mfyAZTMGXYMzBg_bhCQ/files). All images are
analysed in their source format at native resolution.
