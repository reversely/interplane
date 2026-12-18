// The narration, verbatim from design/STORY.md, split into the passages that Next steps through.
// Each passage names the chapter it shows and, optionally, what the visual does while it is read.
// Joining every passage of a paragraph reproduces that paragraph exactly.
export const SCRIPT = [
  [['When researchers examine a basement membrane under a transmission electron microscope, they are seeing a two-dimensional representation of a three-dimensional biological structure.', 'introduction']],
  [['Following that structure through an image can be difficult. ', 'tem'],
    ['It curves, ', 'segmentation', 'focus:0'],
    ['becomes faint, ', 'segmentation', 'focus:1'],
    ['approaches neighbouring cellular boundaries ', 'segmentation', 'focus:2'],
    ['and occasionally contains genuine openings.', 'segmentation', 'focus:3']],
  [['With serial block-face scanning electron microscopy, researchers can follow these structures through successive layers of tissue, ', 'sbf-sem', 'sweep'],
    ['resolving ambiguities such as whether a faint stretch is still membrane, whether two adjacent bands are one boundary or two, ', 'sbf-sem', 'drawn'],
    ['and whether an apparent gap is a genuine opening or the sheet leaving the section.', 'virtual-section', 'tilt']],
  [['But relating observations across imaging modalities, tracing individual structures and translating those observations into improvements in automated segmentation requires considerable manual investigation and domain expertise.', 'interplane', 'cards:0']],
  [['We developed Interplane, an agent harness that allows AI models to autonomously navigate between TEM and SBF-SEM observations, conduct computational experiments and develop improvements to existing segmentation methods.', 'interplane', 'cards:3']],
  [['For this investigation, we\u2019re working with 46 transmission electron micrographs of human lung tissue and a seven-plane serial block-face acquisition.', 'run', 'reel']],
  [['Starting with an existing segmentation model, Claude Opus 5.5 can examine its predictions, identify recurring uncertainties and investigate potential improvements using the available microscopy data.', 'run', 'reel']],
  [['Here, for example, the agent is investigating how to distinguish isolated segmentation artifacts from short, genuine stretches of basement membrane.', 'investigation', 'cards:0']],
  [['It examines the distribution of annotated membrane lengths in the SEM acquisition, ', 'investigation', 'cards:1'],
    ['develops a candidate filtering rule ', 'investigation', 'cards:2'],
    ['and experimentally evaluates its effect on TEM segmentation.', 'investigation', 'cards:3']],
  [['Through Valency MCP Bond, the agent can retrieve relevant scientific literature to inform its methodology and document the basis for its decisions.', 'investigation', 'literature']],
  [['Interplane independently evaluates proposed changes and preserves the observations, experiments and numerical results behind them. ', 'evaluation', 'grow'],
    ['Researchers can inspect individual decisions, contribute annotations and pursue alternative approaches alongside their agents.', 'evaluation', 'grow']],
  [['Our objective is to make this process repeatable across segmentation challenges, allowing agents to exploit complementary imaging data to improve morphological measurements and investigate previously unrecognized biological structures.', 'evaluation', 'objective']]
]

// Highlights of the recorded run (study registry-6), as [start s, end s, caption] in the screen recording.
export const REEL = [
  [7.5, 13.5, 'The agent reads the correction registry, the SBF-SEM evidence and earlier trials'],
  [17.5, 27.5, 'Trials run on training regions; each is scored fold by fold against the unmodified pipeline'],
  [33.5, 42.5, 'Every trial is recorded with its reason, mean change and worst region'],
  [54.0, 61.0, 'The agent submits its best passing trial and reports what it kept and rejected'],
  [61.0, 63.9, 'Held-out regions, scored once: Dice and measurements before and after'],
  [63.9, 65.8, 'The ledger: every call, trial and score, hash-chained'],
  [65.8, 68.8, 'T17 with the correction: removed fragments in red, added membrane in green'],
  [68.8, 72.0, 'T46: faint membrane removed with the fragments']
]
