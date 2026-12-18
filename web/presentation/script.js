// What Next steps through, in narration order: [start s in media/narration.m4a, chapter, action].
// Press P (or open #play) to play the narration and advance on these times.
export const STEPS = [
  [0, 'introduction'],
  [7.9, 'tem'],
  [17.1, 'segmentation'],
  [20.5, 'segmentation', 'focus:0'], [21.1, 'segmentation', 'focus:1'],
  [22.1, 'segmentation', 'focus:2'], [24.6, 'segmentation', 'focus:3'],
  [27.0, 'virtual-section', 'tilt'],
  [35.4, 'sbf-sem'], [44.2, 'sbf-sem', 'sweep'],
  [52.3, 'scarcity', 'step:0'], [66.1, 'scarcity', 'step:1'],
  [73.4, 'interplane', 'spot:1'], [82.7, 'interplane', 'spot:2'], [84.9, 'interplane', 'spot:3'],
  [87.1, 'interplane', 'spot:4'], [90.7, 'interplane', 'spot:5'], [92.9, 'interplane', 'spot:7'],
  [97.4, 'investigation', 'step:0'], [108.4, 'investigation', 'step:1'], [114.5, 'investigation', 'step:2'],
  [118.8, 'run', 'reel'],
  [126.9, 'interplane', 'spot:6'],
  [130.0, 'contract'],
  [136.3, 'run', 'reel'],
  [139.7, 'investigation', 'step:3'],
  [144.4, 'evaluation', 'grow'],
  [155.8, 'investigation', 'step:4'],
  [165.7, 'researcher', 'step:0'], [170.1, 'researcher', 'step:1']
]
export const NARRATION_END = 175.85

// Highlights of the recorded run (study registry-6), as [start s, end s, caption] in the screen recording.
export const REEL = [
  [7.5, 13.5, 'Agent reads the correction registry, SBF-SEM evidence and earlier trials'],
  [17.5, 27.5, 'Trials run on training regions; each is scored fold by fold against the unmodified pipeline'],
  [33.5, 42.5, 'Every trial is recorded with its reason, mean change and worst region'],
  [54.0, 61.0, 'Agent submits its best passing trial and reports what it kept and rejected'],
  [61.0, 63.9, 'Held-out regions, scored once: Dice and measurements before and after'],
  [63.9, 65.8, 'Ledger: every call, trial and score, hash-chained'],
  [65.8, 68.8, 'T17 with the correction: removed fragments in red, added membrane in green'],
  [68.8, 72.0, 'T46: faint membrane removed with the fragments']
]
