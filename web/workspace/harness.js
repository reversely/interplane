// Harness layers and the Study view. Every action is a harness verb (POST /api/harness/<verb>);
// models reach the same verbs over MCP. Nothing here computes science in the browser.
import {$, api, el, notify} from './ui.js'
import {selection, toggle} from './plots.js'

const verb = async (name, args = {}) => (await api('/api/harness/' + name, args)).result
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
      const want = layers.segmentation ? `/api/harness/overlay/${key}/${v.record.name}` + (state.trial ? '?trial=' + state.trial : '') : null
      if (!want || overlays.get(v.record.name)?.src.endsWith(want)) continue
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
      const pick = selection(bar, 'Rule', trials.map(t => ({id: t.id, name: `Trial ${t.number} · extend ${t.header.params.extend_logit} · floor ${t.header.params.min_fragment_nm} nm`})),
        state.trial, 'Rule off')
      pick.onchange = () => { state.trial = pick.value || null; layers.segmentation = true; load(); invalidate() }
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

function brief(call) {
  const a = call.args
  if (a.params) return Object.entries(a.params).map(([k, v]) => `${k.replace('_logit', '').replace('min_fragment_nm', 'floor')} ${v}`).join(' · ')
  if (a.trial) return a.trial
  return ''
}

function outcome(verbName, text) {
  let d
  try { d = JSON.parse(text) } catch {
    const records = (text.match(/"id":/g) || []).length
    return records ? `${records}+ records` : text.replace(/\s+/g, ' ').slice(0, 90)
  }
  if (d.error) return d.error
  if (verbName === 'trial') return {text: `${pp(d.mean_dice_change)} pp`, value: d.mean_dice_change}
  if (verbName === 'submit_rule') return {text: `held-out ${pp(d.dice_change)} pp` + (d.reused ? ' · stored score' : ''), value: d.dice_change}
  if (verbName === 'evidence') return `floor ${Math.round(d.fragment_floor.floor_nm)} nm · ${d.registration.length + 1} planes registered`
  if (verbName === 'vocabulary') return `${Object.keys(d.classes).length} classes · ${d.bounds.rule_kinds.length} rule kinds`
  if (Array.isArray(d)) return `${d.length} record${d.length === 1 ? "" : "s"}`
  return ''
}

export function studyView(ctx) {
  const {state, navigate} = ctx
  const root = $('studyView')
  root.replaceChildren()
  let dead = false, timer, run = null, seen = 0, ledgerSeen = 0
  const column = (title) => {
    const c = el('section', '', root)
    c.className = 'col'
    const head = el('header', '', c)
    el('h2', title, head)
    return [c, head]
  }

  // Agent
  const [agent, agentHead] = column('Agent')
  const pick = el('select', '', agentHead)
  pick.setAttribute('aria-label', 'Run')
  const ask = el('form', '', agent)
  ask.className = 'ask'
  const question = el('textarea', '', ask)
  Object.assign(question, {rows: 2, required: true, minLength: 10, maxLength: 600,
    placeholder: 'Ask about a TEM appearance, e.g. why the lamina looks interrupted in a field'})
  question.setAttribute('aria-label', 'Question for the agent')
  const row = el('div', '', ask)
  row.className = 'controls'
  const budget = el('input', '', el('label', 'Trials ', row))
  Object.assign(budget, {type: 'number', min: 1, max: 20, value: 8})
  const go = el('button', 'Start run', row)
  go.className = 'primary'
  ask.onsubmit = async event => {
    event.preventDefault()
    go.disabled = true
    try {
      run = (await api('/api/harness/agent/start', {question: question.value, trials: +budget.value})).result.id
      seen = 0
      log.replaceChildren()
      log.classList.remove('stale')
      question.value = ''
      await poll()
    } catch (e) { notify(e.message); go.disabled = false }
  }
  const pinned = el('blockquote', '', agent)
  pinned.className = 'question'
  pinned.hidden = true
  const log = el('div', '', agent)
  log.className = 'transcript'
  question.oninput = () => log.classList.toggle('stale', !!question.value.trim())
  pick.onchange = () => { run = pick.value; seen = 0; log.replaceChildren(); poll() }
  const calls = new Map()

  function add(it) {
    if (it.kind === 'say') { prose(el('p', '', log), it.text).className = 'say'; return }
    if (it.kind === 'call') {
      if (HIDDEN.has(it.verb)) return
      const box = el('details', '', log)
      box.className = 'call'
      const s = el('summary', '', box)
      el('code', it.verb, s)
      el('span', brief(it), s).className = 'args'
      el('pre', JSON.stringify(it.args, null, 1), box)
      box.dataset.verb = it.verb
      calls.set(it.id, box)
      return
    }
    if (it.kind === 'result') {
      const box = calls.get(it.id)
      if (!box) return
      const o = outcome(box.dataset.verb, it.text)
      const out = el('span', typeof o === 'string' ? o : o.text, box.querySelector('summary'))
      out.className = 'out ' + (it.error ? 'neg' : typeof o === 'string' ? '' : tone(o.value))
      el('pre', it.text, box)
      return
    }
    if (it.kind === 'end') {
      const end = el('div', '', log)
      end.className = 'end'
      el('h3', 'Report', end)
      prose(el('div', '', end), it.text)
      el('small', `${it.turns} turns · ${Math.round(it.seconds)} s` + (it.cost_usd ? ` · $${it.cost_usd.toFixed(2)}` : ''), end)
    }
  }

  // Trials and held-out
  const [results] = column('Trials')
  const trialBox = el('div', '', results)
  el('h2', 'Held-out', results).className = 'sub'
  const heldBox = el('div', '', results)

  async function showResults() {
    const [trials, evaluations] = await Promise.all([verb('trials'), verb('evaluations')])
    trialBox.replaceChildren()
    if (!trials.length) el('p', 'No trials yet', trialBox).className = 'empty'
    const top = Math.max(0.001, ...trials.map(t => Math.abs(t.mean_dice_change)))
    const best = trials.reduce((a, t) => !a || t.mean_dice_change > a.mean_dice_change ? t : a, null)
    const grid = el('div', '', trialBox)
    grid.className = 'trials'
    for (const h of ['', 'Extend', 'Floor', 'Δ Dice', '']) el('span', h, grid).className = 'th'
    for (const t of trials) {
      const p = t.header.params
      const cells = [String(t.number), String(p.extend_logit), p.min_fragment_nm + ' nm', pp(t.mean_dice_change)]
      cells.forEach((v, i) => {
        const c = el('span', v, grid)
        if (i === 3) c.className = tone(t.mean_dice_change)
        c.title = `${t.actor}: ${t.rationale}`
      })
      const track = el('i', '', grid)
      track.className = 'track' + (t === best ? ' best' : '')
      const b = el('b', '', track)
      b.style.width = (100 * Math.abs(t.mean_dice_change) / top) + '%'
      b.className = tone(t.mean_dice_change)
      track.title = `worst fold ${pp(t.worst_fold_dice_change)} pp · ${t.actor}`
    }
    heldBox.replaceChildren()
    if (!evaluations.length) el('p', 'No rule submitted', heldBox).className = 'empty'
    for (const e of evaluations) {
      const head = el('div', '', heldBox)
      head.className = 'headline'
      el('strong', pp(e.dice_change) + ' pp', head).className = tone(e.dice_change)
      el('span', `Dice ${pct(e.control_summary.dice)} → ${pct(e.rule_summary.dice)}`, head)
      const grid = el('div', '', heldBox)
      grid.className = 'regions'
      for (const [g, r] of Object.entries(e.regions)) {
        el('span', g, grid)
        const fields = el('span', '', grid)
        for (const f of e.header.folds[g].fields) {
          const a = el('a', f, fields)
          a.href = '#'
          a.title = `${pct(e.fields[f].control_dice)} → ${pct(e.fields[f].rule_dice)}`
          a.onclick = ev => {
            ev.preventDefault()
            state.trial = e.trial
            state.layers = {...(state.layers || {}), pixels: true, segmentation: true}
            navigate('tem', f)
          }
        }
        el('span', pp(r.rule.dice - r.control.dice), grid).className = tone(r.rule.dice - r.control.dice)
      }
    }
  }

  // Ledger
  const [ledger] = column('Ledger')
  const feed = el('ol', '', ledger)
  feed.className = 'events'
  const describeEvent = e => {
    const p = e.payload
    if (e.verb === 'trial') return `${pp(p.mean_dice_change)} pp · extend ${p.params.extend_logit} · floor ${p.params.min_fragment_nm}`
    if (e.verb === 'freeze') return 'sha256 ' + p.sha256.slice(0, 12)
    if (e.verb === 'evaluated') return `held-out ${pp(p.dice_change)} pp`
    if (e.verb === 'evidence') return `floor ${p.floor_nm} nm`
    if (e.verb === 'submit_rule' && p.reused) return 'stored score returned'
    return Object.keys(p).join(', ')
  }
  async function showLedger() {
    for (const e of await verb('feed', {since: ledgerSeen})) {
      const li = document.createElement('li')
      li.className = 'by-' + e.actor
      el('span', String(e.seq), li).className = 'seq'
      el('strong', e.actor, li)
      el('code', e.verb, li)
      el('small', describeEvent(e), li)
      li.title = 'hash ' + e.hash
      feed.prepend(li)
      ledgerSeen = e.seq
    }
  }

  async function poll() {
    clearTimeout(timer)
    if (dead) return
    try {
      const runs = (await api('/api/harness/agent/runs')).result
      pick.replaceChildren(...runs.map(r => {
        const o = new Option(`Run ${new Date(r.started * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})} · ${r.state}`, r.id)
        o.title = r.question || 'Scripted brief (before questions were supported)'
        return o
      }))
      pick.hidden = !runs.length
      run ||= runs[0]?.id
      if (run) pick.value = run
      const active = runs.some(r => r.state === 'running')
      go.disabled = active
      go.textContent = active ? 'Running…' : 'Start run'
      if (run) {
        const data = (await api(`/api/harness/agent/${run}?after=${seen}`)).result
        if (!seen) {
          pinned.textContent = data.question || ''
          pinned.hidden = !data.question
        }
        data.items.forEach(add)
        seen = data.total
        if (data.items.length) log.scrollTop = log.scrollHeight
      } else if (!log.childElementCount) el('p', 'Start a run to watch the agent work through the harness.', log).className = 'empty'
      await Promise.all([showResults(), showLedger()])
      if (!dead) timer = setTimeout(poll, active ? 2000 : 10000)
    } catch (e) { notify(e.message); if (!dead) timer = setTimeout(poll, 10000) }
  }
  poll()
  return () => { dead = true; clearTimeout(timer) }
}
