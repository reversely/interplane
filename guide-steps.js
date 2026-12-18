window.GUIDE_STEPS = [
 {
  "url": "",
  "title": "Recorded runs of the harness",
  "text": [
   "This is the interplane interface, read-only. It replays 8 recorded autonomous runs; nothing here runs a model or needs an API key.",
   "In each run an agent proposes documented corrections to the basal-lamina segmentation, and the harness scores every one against the same pipeline without it."
  ]
 },
 {
  "url": "microscopy/?view=study",
  "focus": "#studyView .col.agent",
  "title": "What the agent did",
  "text": [
   "The latest run: 39 turns, 144 s, $0.56. Each card is one harness call with the agent's reason for it; open a card for the exact arguments and reply.",
   "The agent never sees images, only the measurements the harness returns."
  ]
 },
 {
  "url": "microscopy/?view=study",
  "focus": "#studyView .col.trials-col",
  "title": "Every correction is scored",
  "text": [
   "The agent tried 4 corrections. The harness scored each on the training regions: a correction passes only if its worst region improves.",
   "2 failed (hysteresis 1 + min size 200 nm; retrain with SBF-SEM 0031). It submitted min size 200 nm."
  ]
 },
 {
  "url": "microscopy/?view=study",
  "tab": "Held-out",
  "focus": "#studyView .measure-col",
  "title": "Held-out score, once",
  "text": [
   "The submitted correction was frozen and scored once on held-out regions: Dice 48.8% → 48.7% (−0.07 pp).",
   "Interruptions differ from the expert drawings by 16.71 → 4.832 per 10 µm. Each row compares a field with its drawing."
  ]
 },
 {
  "url": "microscopy/?view=study",
  "tab": "3D",
  "focus": "#studyView .measure-col",
  "title": "Checked in 3D",
  "text": [
   "24 follows: 12 gaps and short runs in the drawn SBF-SEM plane, traced into planes 0028 and 0030.",
   "Short runs present 11, absent 1. Gaps closed 7, partial 3, open 0, lost 2."
  ]
 },
 {
  "url": "microscopy/?view=study",
  "tab": "Collection",
  "focus": "#studyView .measure-col",
  "title": "Applied to every field",
  "text": [
   "The researcher applied the frozen correction to all 46 TEM fields. On the 37 fields never used in training, median interruptions per 10 µm went 11.67 → 5.01.",
   "These fields have no drawings, so this is a measured change, not an accuracy score."
  ]
 },
 {
  "url": "microscopy/?field=T17",
  "segmentation": true,
  "correction": "Trial 1 ",
  "title": "On the image",
  "text": [
   "Field T17, held out: Dice +5.72 pp, interruptions 33.85 → 5.82 per 10 µm (drawing 2.43).",
   "Orange outlines the segmentation; green is what the correction added, red what it removed. Dice fell on 4 of 9 held-out fields (T46, T26, T44, T05)."
  ]
 },
 {
  "url": "microscopy/?field=0031",
  "drawing": true,
  "title": "The SBF-SEM block",
  "text": [
   "Plane 0031 is the one SBF-SEM plane with an expert drawing (orange). The agent follows its gaps and short runs into the registered neighbouring planes.",
   "Use ← and → to step through the planes."
  ]
 },
 {
  "url": "microscopy/?view=study&run=run-243944fe2b",
  "title": "Earlier runs",
  "text": [
   "7 earlier runs, before the 3D step existed. Pick any of them in the run menu.",
   "5 submitted hysteresis 0.5 + min size 476 nm: held-out +0.55 pp.",
   "2 submitted min size 476 nm: held-out −0.94 pp."
  ]
 }
]