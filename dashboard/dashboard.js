// Research dashboard bound to the interplane harness. Rendering helpers (create, link, workRow,
// summary and preview panels) follow the original overview.js; data comes from harness verbs.
const $ = id => document.getElementById(id)
const create = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n }
const link = (label, href) => { const a = create('a', label); a.href = href; return a }
const percent = v => v == null ? '—' : (100 * v).toFixed(2) + '%'
const changes = v => (v >= 0 ? '+' : '') + (100 * v).toFixed(2) + ' pp'
const verb = async (name, args = {}) => {
  const r = await fetch('/interplane/api/harness/' + name, {method: 'POST', headers: {'X-NOMAD': 'microscopy', 'Content-Type': 'application/json'}, body: JSON.stringify(args)})
  const d = await r.json()
  if (!r.ok) throw Error(d.error)
  return d.result
}
const get = async url => { const r = await fetch(url, {cache: 'no-store'}); const d = await r.json(); if (!r.ok) throw Error(d.error); return d.result ?? d }

let key, records = {}, data = {trials: [], evaluations: [], runs: [], events: [], inbox: {consultations: [], requests: []}}, view = 'recent'

function stateLabel(state) {
  return create('span', {running: 'In progress', finished: 'Completed', evaluated: 'Evaluated', attention: 'Needs attention', trial: 'Completed'}[state] || state, 'state ' + state)
}

function workRow(item) {
  const row = create('li', undefined, 'work-row')
  const identity = create('div'), status = create('div'), output = create('div', undefined, 'work-output')
  const title = create('strong', undefined, 'work-title')
  title.append(item.href ? link(item.title, item.href) : item.title)
  identity.append(title, create('small', item.kind))
  if (item.plan) identity.append(create('small', item.plan, 'work-plan'))
  status.append(stateLabel(item.state))
  if (item.output) {
    output.append(create('strong', item.output.summary))
    if (item.output.comparison) output.append(create('small', item.output.comparison))
    if (item.output.json) {
      const b = create('button', 'Header', 'output-action')
      b.onclick = () => { $('outputTitle').textContent = item.title; $('outputText').textContent = JSON.stringify(item.output.json, null, 1); $('outputDialog').showModal() }
      output.append(b)
    }
  } else output.append(create('small', '—'))
  row.append(identity, status, output)
  return row
}

function collect() {
  const items = []
  for (const r of data.runs) items.push({title: 'Agent run ' + r.id, kind: 'Model role · Claude Code over MCP', state: r.state,
    plan: 'Budget ' + r.trials + ' trials · started ' + new Date(r.started * 1000).toLocaleTimeString(), href: '/interplane/microscopy/?view=study', at: r.started})
  for (const t of data.trials) items.push({title: 'Trial #' + t.number + ' · ' + t.header.kind, kind: 'Training regions · ' + t.actor, state: 'trial',
    plan: t.rationale, at: t.number, output: {summary: 'Dice ' + changes(t.mean_dice_change), comparison: 'worst fold ' + changes(t.worst_fold_dice_change) + ' · ' + JSON.stringify(t.header.params), json: t.header}})
  for (const e of data.evaluations) items.push({title: 'Held-out score · ' + e.rule, kind: 'Frozen ' + e.frozen_sha256.slice(0, 12) + ' · evaluator', state: 'evaluated',
    plan: 'From ' + e.trial, at: 1e12, output: {summary: 'Dice ' + percent(e.control_summary.dice) + ' → ' + percent(e.rule_summary.dice), comparison: changes(e.dice_change) + ' vs rule off', json: e.header}})
  const attention = []
  for (const q of data.inbox.consultations) attention.push({title: q.question, kind: 'Consultation · ' + q.asked_by, state: 'attention', plan: q.options.join(' · ')})
  for (const e of data.evaluations) for (const [g, r] of Object.entries(e.regions)) if (r.rule.dice < r.control.dice)
    attention.push({title: 'Region ' + g + ' got worse under ' + e.rule, kind: 'Held-out regression · inspect in 2D', state: 'attention',
      plan: 'Fields ' + e.header.folds[g].fields.join(', '), href: '/interplane/microscopy/?view=tem&field=' + e.header.folds[g].fields.at(-1),
      output: {summary: percent(r.control.dice) + ' → ' + percent(r.rule.dice), comparison: changes(r.rule.dice - r.control.dice)}})
  return {items, attention}
}

function renderWork() {
  const {items, attention} = collect()
  const active = items.filter(i => i.state === 'running')
  const outputs = items.filter(i => i.output)
  $('activeCount').textContent = active.length
  $('attentionCount').textContent = attention.length
  $('outputCount').textContent = outputs.length
  const current = view === 'attention' ? attention : view === 'outputs' ? [] : [...active, ...attention]
  const latest = (view === 'active' ? active : outputs).slice().sort((a, b) => b.at - a.at).slice(0, view === 'outputs' ? 99 : 6)
  $('currentBreakdown').textContent = active.length + ' active agents · ' + data.trials.length + ' trials · ' + data.evaluations.length + ' held-out scores'
  $('currentWork').replaceChildren(...current.map(workRow))
  $('recentOutputs').replaceChildren(...latest.map(workRow))
  for (const b of $('workFilters').querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.view === view))
}
for (const b of $('workFilters').querySelectorAll('button')) b.onclick = () => { view = b.dataset.view; renderWork() }

function showImagePreviews() {
  const field = $('imageField').value
  const e = data.evaluations.at(-1)
  const r = records[field]
  $('openField').href = '/interplane/microscopy/?collection=' + key + '&view=tem&field=' + field
  const summary = $('fixedSummary')
  summary.replaceChildren()
  if (e) {
    const label = create('div')
    label.append(create('strong', 'Can an SBF-SEM continuity rule improve the joint segmentation?'),
      create('small', `${e.rule} · ${Object.keys(e.fields).length} held-out images · 5 equal-weight regions`))
    const dice = create('div', undefined, 'fixed-dice')
    dice.append(create('strong', percent(e.control_summary.dice) + ' → ' + percent(e.rule_summary.dice)),
      create('small', 'Frozen rule · ' + changes(e.dice_change) + ' vs rule off'))
    const secondary = create('div')
    secondary.append(create('small', 'Precision ' + changes(e.rule_summary.precision - e.control_summary.precision) + ' · Recall ' + changes(e.rule_summary.recall - e.control_summary.recall)),
      link('Parameters ' + Object.entries(e.header.params).map(([k, v]) => k + ' ' + v).join(', '), '#experiments'))
    summary.append(label, dice, secondary)
    const f = e.fields[field]
    if (f) {
      const note = create('div', undefined, 'readout-control')
      note.append(create('strong', field + ': ' + percent(f.control_dice) + ' → ' + percent(f.rule_dice)), create('small', changes(f.rule_dice - f.control_dice) + ' on this held-out field'))
      summary.append(note)
    }
  } else summary.append(create('small', 'No correction scored on held-out images yet · start a run'))
  summary.hidden = false
  if (!r) return
  const tile = layer => `/interplane/api/${key}/tile/${field}/${layer}/${r.levels}/0/0`
  // Previews are about 300 px wide for a 2048 px field, so outlines are thickened for display (stroke).
  const overlay = trial => `/interplane/api/harness/overlay/${key}/${field}?stroke=3` + (trial ? '&trial=' + trial : '')
  const panels = [
    ['Original image', 'Field ' + field + ' · ' + r.pitch[0].toFixed(3) + ' nm/px', [tile('array')]],
    ['Joint · control', e?.fields[field] ? 'Dice ' + percent(e.fields[field].control_dice) : 'Rule off', [tile('array'), overlay()]],
    ['Corrected' + (e ? ' · ' + e.rule : ''), e?.fields[field] ? 'Dice ' + percent(e.fields[field].rule_dice) + ' · green added · red removed' : 'No correction submitted yet', e ? [tile('array'), overlay(e.trial)] : null],
    ['Drawing', r.drawing ? 'Supplied reference' : 'No drawing', r.drawing ? [tile('array'), tile('drawing')] : null],
  ]
  $('imagePreviews').replaceChildren(...panels.map(([title, sub, layers]) => {
    const panel = create('figure'), caption = create('figcaption')
    caption.append(create('strong', title), create('small', sub))
    if (!layers) { panel.append(caption, create('span', 'Image unavailable', 'preview-empty')); return panel }
    const stack = link('', $('openField').href)
    stack.className = 'stack'
    const canvas = create('canvas')
    canvas.width = canvas.height = 1024
    canvas.setAttribute('aria-label', field + ' ' + title)
    stack.append(canvas)
    panel.append(caption, stack)
    // Composite in order: display tile of the native image, then full-native-size overlays.
    Promise.all(layers.map(src => new Promise((ok, fail) => { const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = src })))
      .then(imgs => { const c = canvas.getContext('2d'); imgs.forEach(i => c.drawImage(i, 0, 0, 1024, 1024)) })
      .catch(() => stack.replaceChildren(create('span', 'Image unavailable', 'preview-empty')))
    return panel
  }))
  $('imagePreviews').hidden = false
  $('imageShelfStatus').hidden = true
}

async function renderContract() {
  const c = await get('/interplane/api/harness/contract')
  const rows = c.verbs.map(v => `<tr><td><code>${v.name}</code></td><td>${v.roles.join(', ')}</td><td>${v.group}</td><td>${v.description}</td></tr>`)
  $('contractTable').innerHTML = `<table><thead><tr><th>Verb</th><th>Roles</th><th>Group</th><th>What the harness does</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
  $('bounds').innerHTML = '<h3>Bounds and lifecycle</h3><pre>' + JSON.stringify({bounds: c.bounds, lifecycle: c.lifecycle}, null, 1) + '</pre>'
}

function renderExperiments() {
  const t = data.trials
  $('trialTable').innerHTML = t.length ? '<table><thead><tr><th>#</th><th>Actor</th><th>Parent</th><th>Params</th><th>Rationale</th><th>Mean Δ</th><th>Worst fold</th>' +
    ['T01', 'T24', 'T28', 'T32', 'T40'].map(g => `<th>${g}</th>`).join('') + '</tr></thead><tbody>' + t.map(x =>
    `<tr><td>${x.number}</td><td>${x.actor}</td><td>${x.parent ? '#' + (t.find(y => y.id === x.parent)?.number ?? '?') : '—'}</td><td><code>${JSON.stringify(x.header.params)}</code></td><td>${x.rationale}</td>` +
    `<td class="${x.mean_dice_change < 0 ? 'neg' : 'pos'}">${changes(x.mean_dice_change)}</td><td>${changes(x.worst_fold_dice_change)}</td>` +
    Object.values(x.folds).map(f => `<td>${changes(f.dice_change)}</td>`).join('') + '</tr>').join('') + '</tbody></table>' : '<p>No trials yet.</p>'
  $('matched').innerHTML = data.evaluations.map(e => '<table><thead><tr><th>Comparison</th><th>Parent Dice</th><th>New Dice</th><th>Change</th><th>Relative</th><th>Precision Δ</th><th>Recall Δ</th></tr></thead><tbody>' +
    [['All regions · ' + e.rule, e.control_summary, e.rule_summary], ...Object.entries(e.regions).map(([g, r]) => ['Region ' + g, r.control, r.rule])].map(([n, a, b]) =>
      `<tr><td>${n}</td><td>${percent(a.dice)}</td><td>${percent(b.dice)}</td><td class="${b.dice < a.dice ? 'neg' : 'pos'}">${changes(b.dice - a.dice)}</td><td>${((b.dice / a.dice - 1) * 100).toFixed(2)}%</td><td>${changes(b.precision - a.precision)}</td><td>${changes(b.recall - a.recall)}</td></tr>`).join('') +
    `</tbody></table><p class="wins">Wins ${Object.values(e.regions).filter(r => r.rule.dice > r.control.dice).length} / 5 regions · frozen sha256 ${e.frozen_sha256}</p>`).join('') || '<p>No held-out score yet.</p>'
}

function renderLedger() {
  $('ledgerRows').innerHTML = data.events.slice().reverse().map(e =>
    `<div class="event ${e.actor}"><span>#${e.seq}</span><strong>${e.actor}</strong><code>${e.verb}</code><small>${new Date(e.at * 1000).toLocaleTimeString()}</small><pre>${JSON.stringify(e.payload)}</pre></div>`).join('') || '<p>No events yet.</p>'
}

async function refresh() {
  try {
    const [trials, evaluations, runs, events, inbox] = await Promise.all([verb('trials'), verb('evaluations'), get('/interplane/api/harness/agent/runs'), verb('feed', {since: 0}), verb('inbox')])
    Object.assign(data, {trials, evaluations, runs, events, inbox})
    $('connection').textContent = 'Ledger · ' + events.length + ' events'
    renderWork(); renderExperiments(); renderLedger()
    if (!$('imagePreviews').childElementCount) showImagePreviews()
    setTimeout(refresh, runs.some(r => r.state === 'running') ? 3000 : 15000)
  } catch (e) { $('alert').hidden = false; $('alert').textContent = e.message; setTimeout(refresh, 8000) }
}

async function init() {
  const collections = await get('/interplane/api/collections')
  key = collections.find(c => c.title.startsWith('Human lung'))?.id || collections[0]?.id
  const snap = await (await fetch('/interplane/api/' + key)).json()
  for (const r of snap.manifest.records) records[r.name] = r
  const tem = snap.manifest.records.filter(r => r.kind === 'TEM' && r.drawing)
  $('imageField').replaceChildren(...tem.map(r => new Option(r.name, r.name)))
  $('imageField').onchange = showImagePreviews
  await Promise.all([renderContract(), refresh()])
  // Open on the held-out field the latest rule changed most, in either direction.
  const e = data.evaluations.at(-1)
  if (e) {
    $('imageField').value = Object.entries(e.fields).sort(([, a], [, b]) =>
      Math.abs(b.rule_dice - b.control_dice) - Math.abs(a.rule_dice - a.control_dice))[0][0]
    showImagePreviews()
  }
}
init().catch(e => { $('alert').hidden = false; $('alert').textContent = e.message })
