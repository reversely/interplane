// What Next steps through: [chapter, action]. Actions animate the visual on screen.
export const STEPS = [
  ['introduction'],
  ['tem'],
  ['segmentation'], ['segmentation', 'focus:0'], ['segmentation', 'focus:1'], ['segmentation', 'focus:2'],
  ['segmentation', 'focus:3'], ['segmentation'],
  ['sbf-sem'], ['sbf-sem', 'sweep'],
  ['interplane'],
  ['run', 'reel'],
  ['researcher'],
  ['investigation', 'step:0'], ['investigation', 'step:1'], ['investigation', 'step:2'],
  ['investigation', 'step:3'], ['investigation', 'step:4'],
  ['evaluation', 'grow'], ['evaluation', 'objective']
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
