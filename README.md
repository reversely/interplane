# Interplane

An agent harness for the researcher's **TEM → SBF-SEM → TEM** loop on human-lung
basement membrane (NOMAD upload `NE1mfyAZTMGXYMzBg_bhCQ`). Notice an appearance
in a TEM field, step through registered serial SBF-SEM planes to explain it in
3D, then apply what was learned to 2D segmentation. The harness measures the
result against a rule-off control.

```mermaid
flowchart LR
    O["1 · Observe<br/>TEM site + profile"] --> E["2 · Explain<br/>3 SBF-SEM counterparts × 7 planes"]
    E --> A["3 · Apply<br/>quantitative rule"]
    A --> V["Evaluator<br/>held-out TEM vs rule off"]
    V --> B["Class board<br/>accumulated findings"]
```

- [design/SCOPE.md](design/SCOPE.md): what the loop is and is not
- [design/CONTRACT.md](design/CONTRACT.md): roles, lifecycle and API, with diagrams
- [design/DECISIONS.md](design/DECISIONS.md): the researcher's decisions
- [HANDOFF.md](HANDOFF.md): verified state and remaining work

```sh
uv sync --locked
uv run python -m interplane fetch --sbf      # verify or download sources
uv run python -m interplane encode           # frozen tokens
uv run python -m interplane reproduce joint  # exact reproduction check
uv run python -m interplane serve            # HTTP service on :8788 for the interfaces
uv run python -m interplane mcp              # model verbs over MCP (.mcp.json)
uv run pytest -q
```

The earlier interplane workspace is kept in `archive/`. The upload is marked
unpublished; do not rehost its images without the data owners' confirmation.
