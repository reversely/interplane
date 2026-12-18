// Harness layers and the Study view. Every action is a harness verb (POST /api/harness/<verb>);
// models reach the same verbs over MCP. Nothing here computes science in the browser.
import {$, api, el, notify} from './ui.js'
import {selection, toggle} from './plots.js'

const verb = async (name, args = {}) => (await api('/interplane/api/harness/' + name, args)).result
const pct = v => (100 * v).toFixed(1) + '%'
const pp = v => (v >= 0 ? '+' : '−') + Math.abs(100 * v).toFixed(2)
const tone = v => v >= 0 ? 'pos' : 'neg'

function swatches(parent, items) {
  const key = el('span', '', parent)
  key.className = 'legend'
  for (const [label, colour] of items) {
    const s = el('span', label, key)
    s.style.setProperty('--c', colour)
  }
}

// ---------------------------------------------------------------- viewer layers
export function inspectHarness(ctx) {
  const {state, key, viewers, changed} = ctx
  const bar = $('objects'), side = $('inspector')
  bar.replaceChildren()
  side.replaceChildren()
  side.hidden = true
  const layers = state.layers ||= {pixels: true}
  const tem = viewers.filter(v => v.record.kind !== 'SBF-SEM')
  const overlays = new Map()
  let dead = false
  const invalidate = () => { changed(); viewers.forEach(v => v.invalidate()) }
  const load = () => {
    for (const v of tem) {
      const want = layers.segmentation ? `/interplane/api/harness/overlay/${key}/${v.record.name}` + (state.trial ? '?trial=' + state.trial : '') : null
      if (!want || overlays.get(v.record.name)?.src.endsWith(want)) continue
      const img = new Image()
      overlays.set(v.record.name, img)
      $('status').textContent = 'Segmenting ' + v.record.name + '…'
      img.onload = () => { if (!dead) { $('status').textContent = ''; img.dataset.ready = '1'; document.body.dataset.overlay = want; v.invalidate() } }
      img.onerror = () => { if (!dead) notify('Segmentation unavailable · ' + v.record.name) }
      img.src = want
    }
  }
  toggle(bar, 'Pixels', layers.pixels !== false, v => { layers.pixels = v; state.raw = false; invalidate() })
  if (tem.length) {
    const segCheck = toggle(bar, 'Segmentation', !!layers.segmentation, v => { layers.segmentation = v; state.raw = false; load(); invalidate() })
    verb('trials').then(trials => {
      if (dead || !trials.length) return
      const pick = selection(bar, 'Correction', trials.map(t => ({id: t.id, name: `Trial ${t.number} · ${correctionName(t.header.kind, t.header.params)}`})),
        state.trial, 'None')
      pick.onchange = () => { state.trial = pick.value || null; layers.segmentation = segCheck.checked = true; load(); invalidate() }
      swatches(bar, [['Mask', '#ffaa00'], ['Added', '#5af0a0'], ['Removed', '#ff5a78']])
    }).catch(() => {})
  }
  load()
  for (const viewer of viewers) {
    viewer.events.paint = (c, x, y, z) => {
      const img = overlays.get(viewer.record.name)
      if (!layers.segmentation || !img?.naturalWidth) return
      c.save()
      c.imageSmoothingEnabled = false
      c.drawImage(img, x, y, img.width * z, img.height * z)
      c.restore()
    }
  }
  return () => { dead = true }
}

// ---------------------------------------------------------------- study view
// Agent text uses light Markdown: paragraphs, line breaks and **bold**. Built with DOM nodes, never innerHTML.
function prose(node, text) {
  for (const block of text.trim().split(/\n{2,}/)) {
    const p = el('p', '', node)
    block.split('\n').forEach((line, i) => {
      if (i) p.append(document.createElement('br'))
      line.split(/(\*\*[^*]+\*\*)/).forEach(part => {
        if (part.startsWith('**') && part.endsWith('**')) el('strong', part.slice(2, -2), p)
        else if (part) p.append(document.createTextNode(part.replace(/`/g, '')))
      })
    })
  }
  return node
}
const HIDDEN = new Set(['ToolSearch'])           // runtime plumbing, not contract calls

// Plain names for corrections and verbs; the registry (config/corrections.json) is the source of truth.
export function correctionName(kind, params = {}) {
  if (kind === 'retrain') return params.sbf_planes?.length ? 'Retrain with SBF-SEM ' + params.sbf_planes.join(', ') : 'Retrain, no SBF-SEM'
  const parts = []
  if (+params.extend_logit) parts.push(`hysteresis ${params.extend_logit}`)
  if (+params.min_fragment_nm) parts.push(`min size ${Math.round(params.min_fragment_nm)} nm`)
  return parts.length ? parts.join(' · ') : 'No change'
}
const STEP = {corrections: 'Read the correction registry', evidence: 'Read SBF-SEM evidence', trials: 'Read earlier trials',
  evaluations: 'Read held-out results', trial: 'Trial', submit_rule: 'Submit for held-out scoring', vocabulary: 'Read the vocabulary',
  uncertainties: 'Measure where the segmentation struggles', sbf_sites: 'Find sites in the SBF-SEM block',
  report_discovery: 'Report a discovery', discoveries: 'Read discoveries'}
const short = (t, n) => t.length > n ? t.slice(0, n - 1) + '…' : t
function stepName(verbName, args = {}) {
  if (verbName === 'trial') return `Trial · ${correctionName(args.kind, args.params)}`
  if (verbName === 'follow') return `Follow ${args.site} into plane ${args.plane}`
  if (verbName === 'literature') return `Literature · ${short(args.query || '', 60)}`
  return STEP[verbName] || verbName
}

function outcome(verbName, text) {
  let d
  try { d = JSON.parse(text) } catch {
    const records = (text.match(/"id":/g) || []).length
    return records ? `${records}+ records` : text.replace(/\s+/g, ' ').slice(0, 90)
  }
  if (d.error) return {text: d.error, value: -1}
  if (verbName === 'trial') return {text: `${pp(d.mean_dice_change)} pp · worst fold ${pp(d.worst_fold_dice_change)}`, value: d.worst_fold_dice_change}
  if (verbName === 'submit_rule') return {text: `held-out ${pp(d.dice_change)} pp` + (d.reused ? ' · stored score' : ''), value: d.dice_change}
  if (verbName === 'evidence') return `floor ${Math.round(d.fragment_floor.floor_nm)} nm · ${d.registration.length + 1} planes`
  if (verbName === 'corrections') return `${Object.keys(d.corrections).length} corrections`
  if (verbName === 'uncertainties') return `${d.recurring.short_pieces} of ${d.recurring.pieces} pieces < 1 µm`
  if (verbName === 'sbf_sites') return `${d.gaps} gaps · ${d.short_runs} short runs`
  if (verbName === 'follow') return d.kind === 'gap' ? `${d.outcome} · crossed ${Math.round(d.crossed_fraction * 100)}%`
    : `${d.outcome} · covered ${Math.round(d.covered_fraction * 100)}%`
  if (verbName === 'literature') return `${d.papers.length} papers`
  if (verbName === 'report_discovery') return 'recorded for the researcher'
  if (Array.isArray(d)) return `${d.length} record${d.length === 1 ? '' : 's'}`
  return ''
}

// What a viewer should read without opening the card: papers found, a discovery's text.
function detail(card, text) {
  let d
  try { d = JSON.parse(text) } catch { return }
  const lines = card.dataset.verb === 'literature' ? d.papers.slice(0, 3).map(p => `${short(p.title, 90)} (${(p.date || '').slice(0, 4)})`)
    : card.dataset.verb === 'report_discovery' ? [d.observation] : []
  if (!lines.length) return
  const box = el('span', '', card.querySelector('summary'))
  box.className = 'detail'
  lines.forEach(l => { el('span', l, box) })
}

const verdict = (t, submitted) => submitted.has(t.id) ? 'Submitted' : t.worst_fold_dice_change > 0 ? 'Passes' : 'Fails'

export function studyView(ctx) {
  const {state, navigate} = ctx
  const root = $('studyView')
  root.replaceChildren()
  let dead = false, timer, run = null, seen = 0, ledgerSeen = 0, chosenField = null

  // Status bar: what the harness is doing now, and the run controls
  const bar = el('header', '', root)
  bar.className = 'runbar'
  const title = el('div', '', bar)
  title.className = 'title'
  el('h1', 'Autonomous run', title)
  const pill = el('span', 'Idle', title)
  pill.className = 'pill'
  const now = el('div', '', bar)
  now.className = 'now'
  const nowText = el('span', '', now)
  const meter = el('i', '', now)
  meter.className = 'meter'
  const fill = el('b', '', meter)
  const controls = el('div', '', bar)
  controls.className = 'controls'
  const pick = el('select', '', controls)
  pick.setAttribute('aria-label', 'Run')
  const budget = el('select', '', controls)
  budget.setAttribute('aria-label', 'Trial budget')
  for (const n of [3, 4, 6, 8]) budget.append(new Option(`${n} trials`, n))
  budget.value = 4
  const go = el('button', 'Start run', controls)
  go.className = 'primary'
  go.onclick = async () => {
    go.disabled = true
    try {
      run = (await api('/interplane/api/harness/agent/start', {trials: +budget.value})).result.id
      seen = 0
      doneTrials = 0
      steps.replaceChildren()
      await poll()
    } catch (e) { notify(e.message); go.disabled = false }
  }

  const column = (title, cls) => {
    const c = el('section', '', root)
    c.className = 'col ' + cls
    const head = el('header', '', c)
    el('h2', title, head)
    return [c, head]
  }

  // Agent steps
  const [agent] = column('Agent', 'agent')
  const steps = el('div', '', agent)
  steps.className = 'steps'
  pick.onchange = () => { const u = new URL(location.href); u.searchParams.set('view', 'study'); u.searchParams.set('run', pick.value); location.assign(u) }
  const calls = new Map()
  let lastSay = null, doneTrials = 0, runBudget = 0
  function add(it) {
    if (it.kind === 'say') { lastSay = it.text; return }
    if (it.kind === 'call') {
      if (HIDDEN.has(it.verb)) return
      const card = el('details', '', steps)
      card.className = 'step'
      const s = el('summary', '', card)
      const name = stepName(it.verb, it.args)
      el('strong', name, s)
      const out = el('span', '…', s)
      out.className = 'out running'
      if (lastSay) prose(el('div', '', card), lastSay).className = 'why'
      lastSay = null
      const raw = el('pre', JSON.stringify(it.args, null, 1), card)
      raw.className = 'raw'
      card.dataset.verb = it.verb
      calls.set(it.id, card)
      return
    }
    if (it.kind === 'result') {
      const card = calls.get(it.id)
      if (!card) return
      if (card.dataset.verb === 'trial' && !it.error) doneTrials++
      const out = card.querySelector('.out')
      if (it.error) {                                  // a refusal is part of the contract: show it whole
        out.textContent = it.text.startsWith('Contract') ? 'Refused' : 'Fault'
        out.className = 'out neg'
        el('span', it.text.replace(/^Contract:\s*/, ''), card.querySelector('summary')).className = 'refusal'
        el('pre', it.text, card).className = 'raw'
        return
      }
      const o = outcome(card.dataset.verb, it.text)
      out.textContent = typeof o === 'string' ? o : o.text
      detail(card, it.text)
      out.className = 'out ' + (typeof o === 'string' ? '' : tone(o.value))
      el('pre', it.text, card).className = 'raw'
      return
    }
    if (it.kind === 'end') {
      const end = el('div', '', steps)
      end.className = 'end'
      el('h3', 'Report', end)
      if (lastSay && lastSay.trim() !== it.text.trim()) prose(el('div', '', end), lastSay)
      prose(el('div', '', end), it.text)
      el('small', `${it.turns} turns · ${Math.round(it.seconds)} s` + (it.cost_usd ? ` · $${it.cost_usd.toFixed(2)}` : ''), end)
      lastSay = null
    }
  }

  // Trials
  const [trialsCol] = column('Trials', 'trials-col')
  const trialBox = el('div', '', trialsCol)
  trialBox.className = 'scroll'

  // Measurements and ledger, as tabs
  const [measureCol, measureHead] = column('', 'measure-col')
  measureHead.replaceChildren()
  const tabs = el('div', '', measureHead)
  tabs.className = 'tabs'
  tabs.setAttribute('role', 'tablist')
  const panes = {}
  for (const name of ['Held-out', '3D', 'Collection', 'Ledger']) {
    const b = el('button', name, tabs)
    b.setAttribute('role', 'tab')
    const pane = el('div', '', measureCol)
    pane.className = 'scroll'
    panes[name] = [b, pane]
    b.onclick = () => Object.entries(panes).forEach(([n, [btn, p]]) => { btn.setAttribute('aria-selected', n === name); p.hidden = n !== name })
  }
  panes['Held-out'][0].click()
  const heldBox = panes['Held-out'][1]
  const depthBox = panes['3D'][1]
  const collectionBox = panes['Collection'][1]
  const percent = x => x == null ? '–' : Math.round(100 * x) + '%'

  // 3D: every follow of a drawn-plane site into a registered plane, with the outcome the harness derived
  function showFollows(follows) {
    depthBox.replaceChildren()
    if (!follows.length) { el('p', 'No SBF-SEM sites followed yet.', depthBox).className = 'empty'; return }
    const count = (kind, outcomes) => outcomes.map(o => `${follows.filter(f => f.kind === kind && f.outcome === o).length} ${o}`).join(' · ')
    const head = el('div', '', depthBox)
    head.className = 'headline'
    const nSites = new Set(follows.map(f => f.site)).size, nPlanes = new Set(follows.map(f => f.plane)).size
    el('strong', String(follows.length), head)
    el('span', `follows · ${nSites} sites into ${nPlanes} plane${nPlanes === 1 ? '' : 's'} of the SBF-SEM block`, head)
    el('p', `Gaps: ${count('gap', ['closed', 'partial', 'open', 'lost'])}`, depthBox).className = 'what'
    el('p', `Short runs: ${count('short', ['present', 'absent'])}`, depthBox).className = 'what'
    const table = el('table', '', depthBox)
    table.className = 'fields'
    const hr = el('tr', '', el('thead', '', table))
    for (const h of ['Site', 'Plane', 'Length nm', 'Measured', 'Outcome']) el('th', h, hr)
    const body = el('tbody', '', table)
    for (const f of follows) {
      const tr = el('tr', '', body)
      el('td', f.site, tr)
      el('td', f.plane, tr).className = 'v'
      el('td', String(Math.round(f.length_nm)), tr).className = 'v'
      el('td', f.kind === 'gap' ? `crossed ${percent(f.crossed_fraction)}` : `covered ${percent(f.covered_fraction)}`, tr).className = 'v'
      const o = el('td', f.outcome, tr)
      o.className = 'outcome ' + f.outcome
      o.title = f.meaning
      tr.title = f.rationale
    }
  }

  // Collection: a frozen correction applied to every TEM field, measured with and without it
  function showCollection(records, evaluations) {
    collectionBox.replaceChildren()
    const r = records.at(-1)
    if (!r) {
      el('p', evaluations.length ? 'The submitted correction has not been applied to the collection yet.'
        : 'Submit a correction for held-out scoring first; then it can be applied to all fields.', collectionBox).className = 'empty'
      if (evaluations.length) {
        const b = el('button', 'Apply to all fields', collectionBox)
        b.className = 'primary'
        b.onclick = async () => {
          b.disabled = true; b.textContent = 'Measuring every field…'
          try { await verb('apply_to_collection', {trial: evaluations.at(-1).trial}); poll() } catch (e) { notify(e.message); b.disabled = false; b.textContent = 'Apply to all fields' }
        }
      }
      return
    }
    const rows = Object.entries(r.fields)
    const median = xs => { const v = xs.filter(x => x != null).sort((a, b) => a - b); return v.length ? v[Math.floor(v.length / 2)] : null }
    const fresh = rows.filter(([, v]) => !v.in_training)
    const head = el('div', '', collectionBox)
    head.className = 'headline'
    el('strong', String(rows.length), head)
    el('span', `fields · ${correctionName('tracer_prior', r.params)}`, head)
    el('p', `Median interruptions per 10 µm on the ${fresh.length} fields never used in training: `
      + `${median(fresh.map(([, v]) => v.control.interruptions_per_10um))} → ${median(fresh.map(([, v]) => v.corrected.interruptions_per_10um))}`, collectionBox).className = 'what'
    el('p', 'Annotated fields trained this head: their rows describe the pipeline, not an evaluation.', collectionBox).className = 'what muted'
    const table = el('table', '', collectionBox)
    table.className = 'fields'
    const hr = el('tr', '', el('thead', '', table))
    for (const h of ['Field', 'nm/px', 'Interruptions / 10 µm', 'Length µm', 'Thickness nm']) el('th', h, hr)
    const body = el('tbody', '', table)
    const arrow = (a, b) => `${a ?? '–'} → ${b ?? '–'}`
    for (const [f, v] of rows) {
      const tr = el('tr', '', body)
      const a = el('a', f, el('td', '', tr))
      a.href = '#'
      a.onclick = ev => { ev.preventDefault(); state.layers = {...(state.layers || {}), pixels: true, segmentation: true}; navigate('tem', f) }
      if (v.in_training) el('small', 'training', a.parentElement)
      el('td', String(v.pitch_nm), tr).className = 'v'
      el('td', arrow(v.control.interruptions_per_10um, v.corrected.interruptions_per_10um), tr).className = 'v'
      el('td', arrow(v.control.course_um, v.corrected.course_um), tr).className = 'v'
      el('td', arrow(v.control.thickness_median_nm, v.corrected.thickness_median_nm), tr).className = 'v'
    }
  }
  const feed = el('ol', '', panes['Ledger'][1])
  feed.className = 'events'

  async function showResults(trials, evaluations, progressNote) {
    trialBox.replaceChildren()
    if (!trials.length && !progressNote) { el('p', 'No trials yet', trialBox).className = 'empty' }
    const top = Math.max(0.005, ...trials.map(t => Math.abs(t.mean_dice_change)), ...trials.map(t => Math.abs(t.worst_fold_dice_change)))
    const submitted = new Set(evaluations.map(e => e.trial))
    const grid = el('div', '', trialBox)
    grid.className = 'trials'
    grid.hidden = !trials.length
    for (const h of ['#', 'Correction', 'Mean', 'Worst fold', 'Verdict']) el('span', h, grid).className = 'th'
    for (const t of [...trials].reverse()) {
      el('span', String(t.number), grid).className = 'num'
      const name = el('span', correctionName(t.header.kind, t.header.params), grid)
      name.className = 'name'
      name.title = `${t.actor}: ${t.rationale}`
      el('span', pp(t.mean_dice_change), grid).className = 'v ' + tone(t.mean_dice_change)
      const worst = el('span', '', grid)
      worst.className = 'v'
      const track = el('i', '', worst)
      track.className = 'track'
      const b = el('b', '', track)
      b.style.width = (50 * Math.abs(t.worst_fold_dice_change) / top) + '%'
      b.className = tone(t.worst_fold_dice_change)
      el('em', pp(t.worst_fold_dice_change), worst).className = tone(t.worst_fold_dice_change)
      const word = verdict(t, submitted)
      const v = el('span', word, grid)
      v.className = 'verdict ' + word.toLowerCase()
      v.title = word === 'Fails' ? 'At least one region got worse; the harness will not score it held-out'
        : word === 'Passes' ? 'Every region improved on training; eligible for held-out scoring' : 'Frozen and scored once on held-out regions'
    }
    if (progressNote) {
      const live = el('div', '', trialBox)
      live.className = 'live'
      el('span', '', live).className = 'spinner'
      el('span', progressNote, live)
    }

    heldBox.replaceChildren()
    const e = evaluations.at(-1)
    if (!e) { el('p', 'No correction submitted for held-out scoring yet.', heldBox).className = 'empty'; return }
    const head = el('div', '', heldBox)
    head.className = 'headline'
    el('strong', pp(e.dice_change) + ' pp', head).className = tone(e.dice_change)
    el('span', `Dice ${pct(e.control_summary.dice)} → ${pct(e.rule_summary.dice)}`, head)
    const what = el('p', correctionName(e.header.kind, e.header.params) + ' · ' + e.header.rule_sha256.slice(0, 12), heldBox)
    what.className = 'what'
    if (e.interruption_error) {
      const ie = el('p', '', heldBox)
      ie.className = 'what'
      ie.textContent = `Interruption error vs drawing: ${e.interruption_error.control} → ${e.interruption_error.rule} per 10 µm`
    }
    const table = el('table', '', heldBox)
    table.className = 'fields'
    const hr = el('tr', '', el('thead', '', table))
    for (const h of ['Field', 'Dice', 'Interruptions / 10 µm', 'Length µm', 'Thickness nm']) el('th', h, hr)
    const body = el('tbody', '', table)
    const arrow = (a, b) => `${a ?? '–'} → ${b ?? '–'}`
    for (const [f, r] of Object.entries(e.fields)) {
      const tr = el('tr', '', body)
      const a = el('a', f, el('td', '', tr))
      a.href = '#'
      a.onclick = ev => {
        ev.preventDefault()
        state.trial = e.trial
        state.layers = {...(state.layers || {}), pixels: true, segmentation: true}
        navigate('tem', f)
      }
      const d = r.rule_dice - r.control_dice
      el('td', pp(d), tr).className = 'v ' + tone(d)
      const m = r.morphology
      if (!m) { el('td', 'not measured', tr).colSpan = 3; continue }
      const cell = (text, ref) => { const c = el('td', text, tr); c.className = 'v'; el('small', ref, c) }
      cell(arrow(m.control.interruptions_per_10um, m.rule.interruptions_per_10um), `drawn ${m.drawing.interruptions_per_10um}`)
      cell(arrow(m.control.course_um, m.rule.course_um), `drawn ${m.drawing.course_um}`)
      cell(arrow(m.control.thickness_median_nm, m.rule.thickness_median_nm), `drawn ${m.drawing.thickness_median_nm}`)
    }
  }

  const describeEvent = e => {
    const p = e.payload
    if (e.verb === 'trial') return `${pp(p.mean_dice_change)} pp · ${correctionName(p.kind || ('sbf_planes' in (p.params || {}) ? 'retrain' : 'tracer_prior'), p.params)}`
    if (e.verb === 'trial_started') return `trial ${p.number} · ${correctionName(p.kind, p.params)}`
    if (e.verb === 'progress') return `${p.step}${p.detail ? ' · ' + p.detail : ''}`
    if (e.verb === 'freeze') return 'sha256 ' + p.sha256.slice(0, 12)
    if (e.verb === 'evaluated') return `held-out ${pp(p.dice_change)} pp`
    if (e.verb === 'evidence') return `floor ${p.floor_nm} nm`
    if (e.verb === 'follow') return `${p.site} → plane ${p.plane}: ${p.outcome}`
    if (e.verb === 'literature') return `Valency · ${p.papers} papers · ${short(p.query, 70)}`
    if (e.verb === 'discovery') return short(p.observation, 110)
    if (e.verb === 'collection') return `applied to ${p.fields} fields`
    if (e.verb === 'uncertainties') return `${p.short_pieces} of ${p.pieces} pieces < 1 µm`
    if (e.verb === 'submit_rule' && p.reused) return 'stored score returned'
    return Object.keys(p).join(', ')
  }
  let progressNote = null, events = []
  async function showLedger() {
    const fresh = await verb('feed', {since: ledgerSeen})
    for (const e of fresh) {
      ledgerSeen = e.seq
      if (e.verb === 'progress') { events.push(e); continue }    // progress drives the status bar, not the ledger list
      const li = document.createElement('li')
      li.className = 'by-' + e.actor
      el('span', String(e.seq), li).className = 'seq'
      el('strong', e.actor, li)
      el('code', e.verb, li)
      el('small', describeEvent(e), li)
      li.title = 'hash ' + e.hash
      feed.prepend(li)
      events.push(e)
    }
    events = events.slice(-200)
  }

  function status(active, trials) {
    const started = [...events].reverse().find(e => e.verb === 'trial_started')
    const progress = [...events].reverse().find(e => e.verb === 'progress')
    const running = active && started && !trials.some(t => t.number === started.payload.number)
    pill.textContent = active ? 'Running' : run ? 'Finished' : 'Idle'
    pill.className = 'pill ' + (active ? 'on' : '')
    progressNote = running ? `Trial ${started.payload.number} · ${correctionName(started.payload.kind, started.payload.params)}` +
      (progress && progress.payload.trial === started.payload.number ? ` — ${progress.payload.step}${progress.payload.detail ? ', ' + progress.payload.detail : ''}` : '') : null
    nowText.textContent = progressNote || (active ? 'The agent is deciding its next step' : run ? 'Run finished' : 'Start a run to watch the agent work through the harness')
    fill.style.width = active ? Math.min(100, 100 * (doneTrials + (running ? 0.5 : 0)) / (runBudget || 1)) + '%' : '0%'
    meter.hidden = !active
  }

  async function poll() {
    clearTimeout(timer)
    if (dead) return
    try {
      const runs = (await api('/interplane/api/harness/agent/runs')).result
      pick.replaceChildren(...runs.map(r => new Option(`Run ${new Date(r.started * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})} · ${r.state}`, r.id)))
      pick.hidden = !runs.length
      run ||= new URLSearchParams(location.search).get('run') || runs[0]?.id
      if (run) pick.value = run
      const current = runs.find(r => r.id === run)
      runBudget = current?.trials || 0
      const active = runs.some(r => r.state === 'running')
      go.disabled = active
      go.textContent = active ? 'Running…' : 'Start run'
      if (run) {
        const data = (await api(`/interplane/api/harness/agent/${run}?after=${seen}`)).result
        const opening = seen === 0
        data.items.forEach(add)
        seen = data.total
        // follow a live run; open a finished one from its first step
        if (data.items.length) steps.scrollTop = opening && current?.state !== 'running' ? 0 : steps.scrollHeight
      } else if (!steps.childElementCount) el('p', 'No runs yet.', steps).className = 'empty'
      await showLedger()
      const [trials, evaluations, follows, collection] = await Promise.all([verb('trials'), verb('evaluations'), verb('follows'), verb('collection')])
      status(active, trials)
      await showResults(trials, evaluations, progressNote)
      showFollows(follows)
      showCollection(collection, evaluations)
      if (!dead) timer = setTimeout(poll, active ? 1500 : 10000)
    } catch (e) { notify(e.message); if (!dead) timer = setTimeout(poll, 10000) }
  }
  poll()
  return () => { dead = true; clearTimeout(timer) }
}
