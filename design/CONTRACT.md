# Harness contract and API

Status: implemented in `src/bmseg/harness` (2026-12-17) except the 3D engine and rule application, which are marked pending. It implements [SCOPE.md](SCOPE.md) and
follows the working agreement in [DECISIONS.md](DECISIONS.md). Items marked
**[grey]** need a researcher decision before they are fixed.

## 1. The working agreement, as harness rules

The way the researcher and the model have agreed to work becomes enforced
behaviour, not etiquette:

| Agreement between researcher and model | Harness rule |
|---|---|
| The model works autonomously, within bounds | Every case has a closed vocabulary, K counterparts and a plane budget, all enforced by the harness |
| Consult on grey or underspecified matters; don't guess | `consult` is a first-class verb. It pauses the case until the researcher answers |
| No costly action without permission | Anything over budget becomes a `request`, which the researcher approves or declines |
| Keep the researcher informed | Every call appends an event to a hash-chained ledger and the live feed |
| Classes must be actionable, not fuzzy | The harness derives each class from measurements with explicit criteria. The actor confirms or disputes it, and a dispute becomes a consultation. Sites below the noise floor are `indeterminate`, never forced into a class |
| Separate observed behaviour from inference | Verdicts have distinct `observed` (measurements, cited planes) and `interpretation` fields |
| Read the actual sources; never crop | Analysis runs on full NeXus arrays. A view is a window onto a full field, never a substitute input |
| Freeze before inspecting the target; evaluate independently | Only the harness can freeze or evaluate. No actor can read held-out drawings |
| Preserve every feedback item | Researcher answers and corrections are stored and cited by later cases of the same class |

## 2. Roles

```mermaid
flowchart LR
    R["Researcher<br/>(UI · CLI)"]
    M["Model<br/>(tool calls)"]
    subgraph H["Harness"]
        API["Case API<br/>one verb set, role-checked"]
        L[("Ledger<br/>hash-chained events")]
        E["Evaluator<br/>freeze · score · control"]
    end
    D[("NOMAD sources<br/>full NeXus TEM + SBF-SEM")]
    S["2D segmentation<br/>W+E · joint heads"]
    T["3D engine<br/>registration · seeded tracker"]

    R -- "observe · case verbs · answer · approve · accept term" --> API
    M -- "observe · case verbs · consult · request" --> API
    API --> L
    API --> S
    API --> T
    S --> D
    T --> D
    API -- "freeze rule" --> E
    E -- "held-out drawings<br/>(evaluator only)" --> D
    E --> L
    L -- "live feed" --> R
```

- **Researcher:** owns scope. Answers consultations, approves requests,
  accepts or rejects new vocabulary terms and closes findings. Can perform every
  case verb a model can.
- **Model:** runs cases end to end within budget. Cannot evaluate, cannot read
  held-out drawings, cannot change vocabularies or budgets.
- **Harness:** enforces order, budgets and roles; records every event; computes
  every measurement the actors cite.
- **Evaluator:** the only component that freezes rules and scores them against
  the TEM-only control on held-out fields.

## 3. Case lifecycle

```mermaid
stateDiagram-v2
    [*] --> Open: open_case(site)
    Open --> Classified: classify → derived class
    Open --> Indeterminate: below noise floor
    Indeterminate --> [*]: kept, no class
    Open --> Discovery: no criterion matched
    Classified --> Consulting: dispute
    Discovery --> Consulting: consult (automatic)
    Classified --> Matched: choose_counterparts(K of ranked candidates)
    Matched --> Stepping: step(counterpart, plane)
    Stepping --> Stepping: record_outcome · step (within plane budget)
    Stepping --> Verdict: submit_verdict(schema)
    Verdict --> Proposed: propose_rule(class, rule)
    Proposed --> Frozen: harness freezes rule + predictions
    Frozen --> Evaluated: evaluator scores vs TEM-only control
    Evaluated --> [*]: close (finding updated)

    Open --> Consulting: consult
    Classified --> Consulting: consult
    Matched --> Consulting: consult
    Stepping --> Consulting: consult / request (over budget)
    Verdict --> Consulting: consult
    Consulting --> Open: answer
    Consulting --> Classified: answer
    Consulting --> Matched: answer
    Consulting --> Stepping: answer / approve
    Consulting --> Verdict: answer

    Stepping --> Exhausted: budget spent, request declined
    Exhausted --> [*]: close (incomplete, kept)
```

After `answer`, a consulted case returns to the state it paused in.
Discovery cases resume once the researcher assigns a class or accepts a new
term.

## 4. One case, end to end

```mermaid
sequenceDiagram
    autonumber
    actor A as Actor (model or researcher)
    participant H as Harness API
    participant S as 2D segmentation
    participant T as 3D engine
    participant E as Evaluator
    actor R as Researcher

    A->>H: triage(field)
    H->>S: score full field (overlap grid)
    H-->>A: sites with profiles, stratified by pitch
    A->>H: open_case(site)
    A->>H: classify(case, evidence = profile id)
    H-->>A: derived class + criteria met (or indeterminate / discovery consult)
    A->>H: counterparts(case)
    H-->>A: ranked SBF counterparts (same class, compartment)
    A->>H: choose_counterparts(case, 3 ids)
    loop each counterpart, ≤ plane budget
        A->>H: step(case, counterpart, plane)
        H->>T: register plane, track from seed
        T-->>H: trace, profile, noise floor
        H-->>A: measurements (full-plane window + overlay)
        A->>H: record_outcome(step, "splits")
    end
    opt grey matter
        A->>H: consult(case, question, options)
        H-->>R: notification
        R->>H: answer(consultation, choice, note)
        H-->>A: answer (stored, citable)
    end
    A->>H: submit_verdict(observed, interpretation, cited steps)
    A->>H: propose_rule(class, tracer prior or label rule)
    H->>E: freeze(rule, predictions)
    E-->>H: scores vs TEM-only control (held-out fields)
    H-->>A: evaluation (no held-out drawings returned)
    H-->>R: finding updated on the class board
```

## 5. Records

```mermaid
erDiagram
    FIELD ||--o{ SITE : contains
    SITE ||--o| CASE : opens
    CASE ||--|{ COUNTERPART : "matches K"
    COUNTERPART ||--o{ STEP : "stepped through"
    CASE ||--o| VERDICT : concludes
    VERDICT ||--o| RULE : proposes
    RULE ||--o| EVALUATION : "scored by"
    CASE ||--o{ CONSULTATION : raises
    CLASS ||--o{ CASE : "classifies"
    CLASS ||--o{ FINDING : accumulates
    FINDING }o--o{ EVALUATION : cites
    CASE ||--o{ EVENT : logs

    FIELD { string id "T05 or SBF 0025..0031" string modality float pitch_nm string source_sha256 }
    SITE { string field int y int x string segmentation_model string profile_id }
    CASE { string id string state string class json budget }
    COUNTERPART { string stack int y int x string compartment float match_score }
    STEP { int plane json transform string trace_id json profile string outcome }
    VERDICT { json observed string interpretation list cited_steps }
    RULE { string class string kind json params }
    EVALUATION { string control list heldout_fields json metrics string frozen_sha256 }
    CONSULTATION { string question list options string answer string note }
    FINDING { string class string status }
    EVENT { int seq string actor string verb json payload string prev_hash string hash }
```

`observed` holds only harness-computed measurements, each with an id the
harness issued. `interpretation` is the actor's free text, limited to 600
characters. A verdict that cites a step must refer to a measurement that exists.

## 6. API surface

The same verbs are exposed three ways, from one Python implementation
(`bmseg.harness`):

- **Python:** `Harness(actor).<verb>(...)`
- **CLI:** `python -m bmseg case <verb> ...` for the researcher
- **Tool schemas:** `python -m bmseg tools` exports JSON schemas for every verb
  a model may call. Any agent runtime can bind them, which keeps the agent
  adapter open ([SCOPE §9](SCOPE.md)).

An HTTP binding for the UI comes later and uses the same verbs.

| Verb | Researcher | Model | Effect |
|---|:-:|:-:|---|
| `fields`, `view(field, window)` | ✓ | ✓ | Metadata and a window onto a full-resolution source field |
| `triage(field)` | ✓ | ✓ | Candidate sites from the segmentation, with profiles |
| `open_case(site)` | ✓ | ✓ | New case with budget |
| `classify(case, evidence, dispute?)` | ✓ | ✓ | Harness-derived class from the cited profile; a dispute goes to the researcher |
| `counterparts(case)` / `choose_counterparts` | ✓ | ✓ | Ranked SBF candidates / pick K |
| `step(case, counterpart, plane)` | ✓ | ✓ | Registered plane, tracked trace, profile, noise floor |
| `record_outcome(step, outcome)` | ✓ | ✓ | Per-plane outcome from the closed vocabulary |
| `submit_verdict(case, observed, interpretation)` | ✓ | ✓ | Schema-checked verdict |
| `propose_rule(case, kind, params)` | ✓ | ✓ | Quantitative rule (numeric tracer parameters or a measurable `when`); frozen, then evaluated |
| `consult(case, question, options)` | ✓ | ✓ | Pauses the case for the researcher |
| `request(case, what, why)` | | ✓ | Asks to exceed a budget |
| `answer(consultation, choice, note)` | ✓ | | Resumes the case; stored |
| `approve(request)` / `decline` | ✓ | | Budget decision |
| `accept_term(class, definition)` | ✓ | | Grows the vocabulary |
| `close_finding(class, status)` | ✓ | | Marks a finding accepted or rejected |
| `freeze`, `evaluate` | | | Harness and evaluator only |

## 7. Decided settings and open items

| Item | Setting | Status |
|---|---|---|
| Model runtime | MCP server (`python -m bmseg mcp`, registered in `.mcp.json`); OpenAI-style schemas via `python -m bmseg tools --openai` | Decided: Claude via MCP now, possibly OpenAI-compatible later |
| K counterparts / plane budget | 3 counterparts, all 7 planes, 21 steps per case; more only through `request` → `approve` | Decided |
| Control | Same segmentation model on the held-out region's fields with the rule off | Decided |
| Vocabulary | Terms bound to Vaccaro & Brody 1981, Martinez-Hernandez & Amenta 1983 and Vracko 1974 ([config/vocabulary.json](../config/vocabulary.json)). Membership is computed from measurements | Proposed; awaiting confirmation |
| Thresholds | `min_cnr` 3, `min_separation_nm` 40, multilamina window 300 nm, gap ≤ 1000 nm | **Uncalibrated placeholders** |

## 8. Calibration finding (2026-12-17)

Triage of 12 sites in each of six fields (T05, T17, T26, T28, T38, T44), using
the uncalibrated criteria on full-resolution fields and the held-out joint
segmentation:

| Pitch | Derived classes (72 sites) |
|---|---|
| 15.61 nm (T05) | 8 indeterminate, 2 fused, 1 separate, 1 unclassified |
| 5.51 nm (T28, T38) | 11 indeterminate, 4 multilaminated, 3 separate, 5 unclassified, 1 fused |
| 3.38 nm (T17, T26, T44) | 10 indeterminate, 11 multilaminated, 2 separate, 12 unclassified, 1 fused |

**Observed:** at fine pitch, a ±300 nm normal profile contains 3–7 dark minima,
so neighbouring cell and matrix structure is counted as laminae. At coarse
pitch most sites fall below the noise floor. **Inference:** the criteria are
not actionable yet. The same fuzziness affected the earlier runs. Before cases run, the
profile window and smoothing must scale with the segmented membrane (in nm),
and thresholds must be calibrated per pitch against the drawn fields, where the
membrane's location is known. Calibration uses training-region drawings only.
Held-out regions stay unseen.
