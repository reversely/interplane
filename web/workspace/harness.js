// Harness layers and panels for the workspace. Every action is a harness verb (POST /api/harness/<verb>);
// the same verbs are served to models over MCP. Nothing here computes science in the browser.
import {$, api, el, panel, notify} from './ui.js'
import {button, selection, toggle, describe} from './plots.js'

export const verb = async (name, args = {}) => (await api('/api/harness/' + name, args)).result
const pct = v => v == null ? '—' : (100 * v).toFixed(2) + '%'
const pts = v => (v >= 0 ? '+' : '') + (100 * v).toFixed(2) + ' pts'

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
      const want = layers.segmentation ? '/api/harness/overlay/' + key + '/' + v.record.name +
        (state.trial ? '?trial=' + state.trial : '') : null
      const have = overlays.get(v.record.name)
      if (!want || have?.src.endsWith(want)) continue
      const img = new Image()
      overlays.set(v.record.name, img)
      $('status').textContent = 'Segmenting ' + v.record.name + '…'
      img.onload = () => { if (!dead) { $('status').textContent = ''; v.invalidate() } }
      img.onerror = () => { if (!dead) notify('Segmentation unavailable · ' + v.record.name) }
      img.src = want
    }
  }
  toggle(bar, 'Pixels', layers.pixels !== false, v => { layers.pixels = v; state.raw = false; invalidate() })
  if (tem.length) {
    toggle(bar, 'Segmentation', !!layers.segmentation, v => { layers.segmentation = v; state.raw = false; load(); invalidate() })
    verb('trials').then(trials => {
      if (dead || !trials.length) return
      const pick = selection(bar, 'Rule', trials.map(t => ({id: t.id, name: '#' + t.number + ' · ' +
        Object.entries(t.header.params).map(([k, n]) => k + ' ' + n).join(', ')})), state.trial, 'Rule off (control)')
      pick.onchange = () => { state.trial = pick.value || null; layers.segmentation = true; load(); invalidate() }
    }).catch(() => {})
    el('span', 'Orange: mask outline · green: added by rule · red: removed by rule', bar).className = 'hint'
  } else {
    el('span', 'SBF-SEM: use the study panel for 3D evidence', bar).className = 'hint'
  }
  load()
  for (const viewer of viewers) {
    viewer.events.paint = (c, x, y, z) => {
      const img = overlays.get(viewer.record.name)
      if (layers.segmentation && img?.naturalWidth) {
        c.save()
        c.imageSmoothingEnabled = false
        c.drawImage(img, x, y, img.width * z, img.height * z)
        c.restore()
      }
    }
  }
  return () => { dead = true }
}

// ---------------------------------------------------------------- study panel
function table(parent, head, rows) {
  const t = el('table', '', parent)
  const h = t.createTHead().insertRow()
  for (const name of head) el('th', name, h)
  const body = t.createTBody()
  for (const row of rows) {
    const r = body.insertRow()
    for (const cell of row) r.insertCell().append(cell instanceof Node ? cell : document.createTextNode(cell))
  }
  return t
}

export async function studyPanel(ctx) {
  const body = panel('2D → 3D → 2D study')
  el('p', 'The harness scores every rule. Trials read training regions only. A frozen rule is scored once on held-out regions against the same model with the rule off.', body)

  el('h3', '1 · 3D evidence from SBF-SEM', body)
  const ev = el('div', '', body)
  const measure = button(ev, 'Measure SBF-SEM evidence', async () => {
    measure.disabled = true
    measure.textContent = 'Registering 7 native planes…'
    try { showEvidence(await verb('evidence')) } catch (e) { notify(e.message); measure.disabled = false }
  })
  const showEvidence = e => {
    ev.replaceChildren()
    const f = e.fragment_floor
    el('p', `Drawn course in 0031: ${(f.course_nm / 1000).toFixed(1)} µm in ${f.runs} runs. Runs shorter than ` +
      `${Math.round(f.floor_nm)} nm hold ${pct(f.lost_fraction)} of the course (budget ${pct(f.budget)}).`, ev)
    table(ev, ['Planes', 'Shift y, x (px)', 'Peak z'], e.registration.map(r =>
      [r.source + ' → ' + r.target, r.dy_px + ', ' + r.dx_px, String(r.z)]))
    el('small', e.method, ev)
  }

  el('h3', '2 · Trials on training regions', body)
  const form = el('form', '', body)
  form.className = 'trial'
  const field = (label, name, value, step) => {
    const input = el('input', '', el('label', label, form))
    Object.assign(input, {type: 'number', name, value, step, min: 0, required: true})
    return input
  }
  field('Extend · logit', 'extend_logit', 0.5, 0.05)
  field('Fragment floor · nm', 'min_fragment_nm', 476, 1)
  const why = el('input', '', el('label', 'Rationale', form))
  Object.assign(why, {name: 'rationale', required: true, minLength: 10, maxLength: 400,
    value: 'Continuity: the lamina is a sheet, so its section is a long course (SBF-SEM floor).'})
  const run = el('button', 'Run trial', form)
  run.className = 'primary'
  const list = el('div', '', body)
  form.onsubmit = async event => {
    event.preventDefault()
    run.disabled = true
    run.textContent = 'Scoring 5 folds…'
    try {
      const d = Object.fromEntries(new FormData(form))
      const trials = await verb('trials')
      await verb('trial', {kind: 'tracer_prior', rationale: d.rationale, evidence: ['sbf'],
        parent: trials.at(-1)?.id ?? null,
        params: {extend_logit: +d.extend_logit, min_fragment_nm: +d.min_fragment_nm}})
      await showTrials()
    } catch (e) { notify(e.message) }
    run.disabled = false
    run.textContent = 'Run trial'
  }

  el('h3', '3 · Held-out score (frozen)', body)
  const held = el('div', '', body)

  async function showTrials() {
    const trials = await verb('trials')
    list.replaceChildren()
    if (!trials.length) return el('p', 'No trials yet.', list)
    const best = Math.max(...trials.map(t => t.mean_dice_change))
    table(list, ['#', 'By', 'Extend', 'Floor nm', 'Mean Δ Dice', 'Worst fold', 'Rationale'], trials.map(t => {
      const b = document.createElement('b')
      b.textContent = pts(t.mean_dice_change)
      if (t.mean_dice_change === best) b.className = 'best'
      return [String(t.number), t.actor, String(t.header.params.extend_logit), String(t.header.params.min_fragment_nm),
              b, pts(t.worst_fold_dice_change), t.rationale]
    }))
    const last = trials.at(-1)
    describe(list, 'Header of trial #' + last.number, last.header)
    showHeld(trials)
  }

  async function showHeld(trials) {
    held.replaceChildren()
    const evaluations = await verb('evaluations')
    for (const e of evaluations) {
      el('p', `Rule ${e.rule} · frozen ${e.frozen_sha256.slice(0, 12)} · from trial ${e.trial}`, held)
      table(held, ['', 'Dice', 'Precision', 'Recall'], [
        ['Control (rule off)', pct(e.control_summary.dice), pct(e.control_summary.precision), pct(e.control_summary.recall)],
        ['Rule', pct(e.rule_summary.dice), pct(e.rule_summary.precision), pct(e.rule_summary.recall)],
        ['Change', pts(e.dice_change), pts(e.rule_summary.precision - e.control_summary.precision),
         pts(e.rule_summary.recall - e.control_summary.recall)]])
      table(held, ['Region', 'Control', 'Rule'], Object.entries(e.regions).map(([g, r]) =>
        [g, pct(r.control.dice), pct(r.rule.dice)]))
    }
    if (!trials.length) return
    const row = el('div', '', held)
    row.className = 'row'
    const pick = selection(row, 'Trial', trials.map(t => ({id: t.id, name: '#' + t.number + ' · ' + pts(t.mean_dice_change)})),
      trials.reduce((a, b) => b.mean_dice_change > a.mean_dice_change ? b : a).id)
    const submit = button(row, 'Freeze and score held-out', async () => {
      if (!confirm('Held-out regions are scored once per rule. Freeze this trial?')) return
      submit.disabled = true
      submit.textContent = 'Scoring held-out regions…'
      try {
        await verb('submit_rule', {trial: pick.value, rationale: 'Best training trial'})
        await showHeld(trials)
      } catch (e) { notify(e.message); submit.disabled = false }
    })
    submit.className = 'primary'
    el('small', evaluations.length + ' of 2 held-out submissions used', row)
  }

  showTrials().catch(e => el('p', e.message, list))
  verb('feed', {since: 0}).then(events => {
    if (events.some(e => e.verb === 'evidence')) measure.click()
  }).catch(() => {})
}

// ---------------------------------------------------------------- ledger
export async function ledgerPanel() {
  const body = panel('Harness ledger')
  el('p', 'Append-only, hash-chained. Every verb call by the researcher, the model and the harness.', body)
  try {
    const events = await verb('feed', {since: 0})
    if (!events.length) el('p', 'No events yet.', body)
    table(body, ['#', 'Actor', 'Verb', 'Payload'], events.slice().reverse().map(e =>
      [String(e.seq), e.actor, e.verb, JSON.stringify(e.payload).slice(0, 160)]))
  } catch (e) { el('p', e.message, body) }
}

// ---------------------------------------------------------------- study view (inline, live)
const ROLE = {evidence: 'model → harness · 3D', trial: 'model → harness · training only', trials: 'model → harness',
  submit_rule: 'model → harness → evaluator · held-out once', evaluations: 'model → harness',
  vocabulary: 'model → harness', feed: 'model → harness'}

export function studyView(ctx) {
  const {key, navigate, state, changed} = ctx
  const root = $('studyView')
  root.replaceChildren()
  let dead = false, timer, run = null, seen = 0
  const cols = ['agent', 'results', 'ledger'].map(id => { const c = el('section', '', root); c.className = 'col ' + id; return c })

  // Agent column
  const [agent, res, led] = cols
  el('h2', 'Agent run · model role over MCP', agent)
  el('p', 'Claude Code calls harness verbs. The harness enforces roles, budgets and training-only trials, and scores the held-out regions once per frozen rule.', agent).className = 'note'
  const bar = el('div', '', agent)
  bar.className = 'row'
  const budget = el('input', '', el('label', 'Trial budget ', bar))
  Object.assign(budget, {type: 'number', min: 1, max: 20, value: 8})
  const go = button(bar, 'Start agent run', async () => {
    go.disabled = true
    try { run = (await api('/api/harness/agent/start', {trials: +budget.value})).result.id; seen = 0; log.replaceChildren(); await poll() }
    catch (e) { notify(e.message); go.disabled = false }
  })
  go.className = 'primary'
  const pick = el('select', '', bar)
  pick.setAttribute('aria-label', 'Agent run')
  const log = el('div', '', agent)
  log.className = 'transcript'
  pick.onchange = () => { run = pick.value; seen = 0; log.replaceChildren(); poll() }

  const calls = new Map()
  function addItem(it) {
    if (it.kind === 'say') { el('p', it.text, log).className = 'say'; return }
    if (it.kind === 'call') {
      const box = el('details', '', log)
      box.className = 'call'
      const s = el('summary', '', box)
      el('code', it.verb, s)
      el('span', ROLE[it.verb] || 'model → harness', s).className = 'role'
      const brief = it.args.params ? JSON.stringify(it.args.params) : it.args.trial || ''
      el('span', brief, s).className = 'brief'
      el('pre', JSON.stringify(it.args, null, 1), box)
      calls.set(it.id, box)
      return
    }
    if (it.kind === 'result') {
      const box = calls.get(it.id)
      if (!box) return
      box.classList.add(it.error ? 'error' : 'ok')
      let short = it.text
      try { const d = JSON.parse(it.text); short = d.mean_dice_change != null ? `training Δ ${pts(d.mean_dice_change)} · worst fold ${pts(d.worst_fold_dice_change)}` :
        d.dice_change != null ? `held-out Δ ${pts(d.dice_change)} (control ${pct(d.control_summary.dice)} → rule ${pct(d.rule_summary.dice)})` : short.slice(0, 140) } catch {}
      el('span', short, box.querySelector('summary')).className = 'outcome'
      el('pre', it.text, box)
      return
    }
    if (it.kind === 'end') {
      const p = el('div', '', log)
      p.className = 'end'
      el('strong', 'Run finished', p)
      el('span', ` · ${it.turns} turns · ${Math.round(it.seconds)} s` + (it.cost_usd ? ` · $${it.cost_usd.toFixed(2)}` : ''), p)
      el('p', it.text, p)
    }
  }

  async function poll() {
    clearTimeout(timer)
    if (dead) return
    try {
      const runs = (await api('/api/harness/agent/runs')).result
      pick.replaceChildren(...runs.map(r => new Option(r.id + ' · ' + r.state + ' · ' + new Date(r.started * 1000).toLocaleTimeString(), r.id)))
      run ||= runs[0]?.id
      if (run) pick.value = run
      const active = runs.some(r => r.state === 'running')
      go.disabled = active
      if (run) {
        const data = (await api('/api/harness/agent/' + run + '?after=' + seen)).result
        data.items.forEach(addItem)
        seen = data.total
        log.scrollTop = log.scrollHeight
      }
      await Promise.all([showResults(), showLedger()])
      timer = setTimeout(poll, active ? 2000 : 8000)
    } catch (e) { notify(e.message); timer = setTimeout(poll, 8000) }
  }

  // Results column
  async function showResults() {
    const [trials, evaluations] = await Promise.all([verb('trials'), verb('evaluations')])
    res.replaceChildren()
    el('h2', 'Trials · training regions', res)
    if (!trials.length) el('p', 'No trials yet.', res).className = 'note'
    else {
      const chart = el('div', '', res)
      chart.className = 'bars'
      const top = Math.max(...trials.map(t => Math.abs(t.mean_dice_change)), 0.001)
      for (const t of trials) {
        const r = el('div', '', chart)
        el('span', '#' + t.number, r)
        const track = el('i', '', r)
        const b = el('b', '', track); b.style.width = (50 * Math.abs(t.mean_dice_change) / top) + '%'
        b.className = t.mean_dice_change < 0 ? 'neg' : ''
        const w = el('em', '', track); w.style.width = (50 * Math.abs(t.worst_fold_dice_change) / top) + '%'
        el('small', pts(t.mean_dice_change) + ' · worst ' + pts(t.worst_fold_dice_change) + ' · ' + t.actor + ' · extend ' + t.header.params.extend_logit + ', floor ' + t.header.params.min_fragment_nm + ' nm', r)
        r.title = t.rationale
      }
      el('small', 'Bar: mean Δ Dice over 5 folds · line: worst fold · hover for rationale', res).className = 'note'
    }
    el('h2', 'Held-out · frozen, scored once', res)
    if (!evaluations.length) el('p', 'No rule submitted yet.', res).className = 'note'
    for (const e of evaluations) {
      const card = el('div', '', res)
      card.className = 'card verdict'
      el('strong', pts(e.dice_change) + ' Dice', card)
      el('span', ` control ${pct(e.control_summary.dice)} → rule ${pct(e.rule_summary.dice)} · precision ${pts(e.rule_summary.precision - e.control_summary.precision)} · recall ${pts(e.rule_summary.recall - e.control_summary.recall)}`, card)
      el('small', `${e.rule} · sha256 ${e.frozen_sha256.slice(0, 12)} · from ${e.trial} · params ${JSON.stringify(e.header.params)}`, card)
      table(card, ['Field', 'Region', 'Control', 'Rule', 'Δ'], Object.entries(e.fields).map(([f, v]) => {
        const open = document.createElement('a')
        open.textContent = f + ' ↗'
        open.href = '#'
        open.onclick = ev => { ev.preventDefault(); state.trial = e.trial; state.layers = {...(state.layers || {}), pixels: true, segmentation: true}; navigate('tem', f) }
        const d = el('span', pts(v.rule_dice - v.control_dice), document.createElement('div'))
        d.className = v.rule_dice < v.control_dice ? 'neg' : 'pos'
        return [open, Object.entries(e.regions).find(([g]) => e.header.folds[g]?.fields.includes(f))?.[0] || '', pct(v.control_dice), pct(v.rule_dice), d]
      }))
      el('small', 'Open a field to see the rule on the image: green added, red removed, orange outline.', card).className = 'note'
    }
  }

  // Ledger column
  let ledgerSeen = 0
  const feed = el('div', '', led)
  async function showLedger() {
    if (!ledgerSeen) { led.replaceChildren(); el('h2', 'Ledger · hash-chained', led); led.append(feed) }
    const events = await verb('feed', {since: ledgerSeen})
    for (const e of events) {
      const r = document.createElement('div')
      r.className = 'event ' + e.actor
      el('span', '#' + e.seq, r)
      el('strong', e.actor, r)
      el('code', e.verb, r)
      el('small', JSON.stringify(e.payload).slice(0, 140), r)
      r.title = 'hash ' + e.hash
      feed.prepend(r)
      ledgerSeen = e.seq
    }
  }
  poll()
  return () => { dead = true; clearTimeout(timer) }
}
