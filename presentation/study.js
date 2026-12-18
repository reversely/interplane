// The harness, experiment and evaluation chapters, built from one recorded study
// (data/harness.json, written by scripts/export_presentation.py). No number here is typed by hand.
const $ = (selector) => document.querySelector(selector)
const pct = (x) => (x * 100).toFixed(2) + '%'
const pts = (x) => (x >= 0 ? '+' : '−') + Math.abs(x * 100).toFixed(2)
const short = (hash) => hash.slice(0, 12)

function change({ kind, params }) {
  if (kind === 'retrain') return 'Retrain with ' + params.sbf_planes.join(', ')
  const floor = params.min_fragment_nm + ' nm floor'
  return params.extend_logit ? `Extend ${params.extend_logit}, ${floor}` : floor
}

function row(table, cells, className) {
  const tr = table.insertRow()
  for (const cell of cells) tr.insertCell().textContent = cell
  if (className) tr.className = className
  return tr
}

function strips(element, rows) {
  element.innerHTML = rows.map(([label, value]) => `<div>${label}<strong>${value}</strong></div>`).join('')
}

export function buildStudy(record, compare) {
  const { evidence, trials, rule, evaluation: ev, run, events } = record
  const floor = evidence.fragment_floor

  const regions = Object.keys(ev.regions)
  const fields = Object.keys(ev.fields)
  const model = run.model.replace(/^claude-(\w+)-(\d+)-(\d+)$/, (_, m, a, b) => `Claude ${m[0].toUpperCase() + m.slice(1)} ${a}.${b}`)
  $('#reelMeta').textContent = `${model}, study ${record.study}`
  $('#costTurns').textContent = run.turns
  $('#costSeconds').textContent = run.seconds
  $('#costUsd').textContent = run.cost_usd.toFixed(2)

  // Investigation: run lengths, trials, outcome, reasoning.
  $('#runsNote').textContent = `Plane 0031: ${(floor.course_nm / 1000).toFixed(1)} µm in ${floor.runs} runs; ` +
    `${(floor.lost_fraction * 100).toFixed(1)}% in runs under ${floor.floor_nm} nm.`
  const runs = $('#runs')
  const lengths = [...floor.run_lengths_nm].sort((a, b) => b - a)
  runs.width = 600
  runs.height = lengths.length * 8
  const r = runs.getContext('2d')
  const longest = Math.log10(lengths[0] / 100)
  lengths.forEach((nm, i) => {
    r.fillStyle = nm < floor.floor_nm ? '#ffd395' : '#85f5d2'
    r.fillRect(0, i * 8 + 1, Math.max(4, (Math.log10(nm / 100) / longest) * 600), 6)
  })
  const table = $('#trials')
  const chosen = trials.find((t) => t.id === rule.trial)
  const show = (t) => {
    $('#reasonTrial').textContent = `Trial ${t.number}${t === chosen ? ' (submitted)' : ''}`
    $('#reason').textContent = t.rationale
    for (const tr of table.rows) tr.classList.toggle('selected', tr.dataset.id === t.id)
  }
  for (const t of trials) {
    const tr = row(table, [t.number, change(t), pts(t.mean_dice_change), pts(t.worst_fold_dice_change)],
      t === chosen ? 'marked' : t.worst_fold_dice_change < 0 ? 'failed' : '')
    tr.dataset.id = t.id
    tr.tabIndex = 0
    tr.onclick = tr.onfocus = () => show(t)
  }
  show(chosen)
  // The same window under three states, as the evaluator scores the field.
  if (compare) {
    $('#compare').innerHTML = compare.states.map((c, n) => `
      <figure data-step="${[0, 1, 4][n]}"><img src="/interplane/presentation/data/compare-${c.key}.png" alt="TEM ${compare.field}, ${c.label}">
        <figcaption><b>${c.label}</b><span>Dice ${(c.dice * 100).toFixed(1)}%, precision ${(c.precision * 100).toFixed(1)}%, recall ${(c.recall * 100).toFixed(1)}%</span></figcaption></figure>`).join('') +
      `<p class="compareKey">TEM ${compare.field}, region ${compare.fold}. <span class="k both">Matches drawing</span><span class="k drawing">Missed</span><span class="k model">Outside drawing</span></p>`
  }

  // Evaluation: held-out Dice by region, and interruptions per field against the drawing.
  $('#dice').innerHTML = [...regions.map((g) => [`<i>${g}<small>${ev.region_fields[g].join(', ')}</small></i>`, ev.regions[g].control.dice, ev.regions[g].rule.dice]),
    ['<i>All regions</i>', ev.control_summary.dice, ev.rule_summary.dice]].map(([label, off, on]) => `
    <div class="${on < off ? 'loss' : ''}">${label}<span><b class="off" style="width:${off * 100}%"></b><b style="width:${on * 100}%"></b></span>
      <strong>${(off * 100).toFixed(1)} → ${(on * 100).toFixed(1)}%</strong></div>`).join('')
  const counts = $('#interruptions')
  const top = counts.createTHead().insertRow()
  for (const name of ['Field', 'Segmentation', 'Submitted', 'Drawing']) top.append(Object.assign(document.createElement('th'), { textContent: name }))
  const rows = counts.createTBody()
  for (const f of fields) {
    const m = ev.fields[f].morphology
    const v = (side) => (m[side].interruptions_per_10um ?? 0).toFixed(1)
    const tr = row(rows, [f, v('control'), v('rule'), v('drawing')])
    const closer = Math.abs(m.rule.interruptions_per_10um - m.drawing.interruptions_per_10um) <
      Math.abs(m.control.interruptions_per_10um - m.drawing.interruptions_per_10um)
    if (closer) tr.cells[2].className = 'marked'
  }
  $('#studySource').textContent = `Study ${record.study}, ${record.source.run}: records copied from the harness ledger ` +
    `(head ${record.source.ledger_head.slice(0, 12)}) by scripts/export_presentation.py.`
}
