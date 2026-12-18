// Guided tour of the recorded results, drawn over the unchanged interface (static copy only).
const BASE = window.STATIC_BASE
const STEPS = window.GUIDE_STEPS || []
if (STEPS.length && !location.pathname.startsWith(BASE + 'presentation/')) start()

function start() {
  const css = document.createElement('style')
  css.textContent = `
  .guide{position:fixed;right:20px;bottom:20px;z-index:50;width:min(380px,calc(100vw - 40px));background:#0d1215f2;color:#eff3f5;
    border:1px solid #76e5c655;border-radius:12px;padding:14px 16px 12px;box-shadow:0 12px 40px #000a;font:13.5px/1.5 Instrument,system-ui,sans-serif}
  .guide header{all:unset;display:flex;align-items:center;gap:8px;margin-bottom:6px}
  .guide .n{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#76e5c6}
  .guide h3{margin:0 0 4px;font-size:15px;font-weight:650}
  .guide p{margin:0 0 6px;color:#d6e1e8}
  .guide .row{display:flex;gap:8px;margin-top:10px;align-items:center}
  .guide button{font:inherit;font-weight:600;border-radius:6px;padding:6px 12px;border:1px solid #30363c;background:transparent;color:#c6cfd5;cursor:pointer}
  .guide button.go{background:#76e5c6;color:#0b2d24;border-color:#76e5c6;margin-left:auto}
  .guide .x{margin-left:auto;border:0;padding:2px 6px;font-size:16px;line-height:1}
  .guide-pill{position:fixed;right:20px;bottom:20px;z-index:50;font:600 13px Instrument,system-ui,sans-serif;background:#76e5c6;color:#0b2d24;
    border:0;border-radius:99px;padding:8px 14px;cursor:pointer;box-shadow:0 8px 24px #0008}
  .guide-focus{outline:2px solid #76e5c6!important;outline-offset:3px;border-radius:12px}`
  document.head.append(css)

  const saved = JSON.parse(sessionStorage.guide || '{"step":0,"open":true}')
  const box = document.createElement('aside')
  box.className = 'guide'
  box.setAttribute('aria-label', 'Guide')
  const pill = document.createElement('button')
  pill.className = 'guide-pill'
  pill.textContent = 'Guide'
  document.body.append(box, pill)

  // a step's page is open when the path matches and its parameters are present (the app may add its own)
  const here = s => {
    const u = new URL(BASE + s.url, location.href), now = new URLSearchParams(location.search)
    return u.pathname === location.pathname && [...u.searchParams].every(([k, v]) => now.get(k) === v)
  }
  const arrived = saved.pending === saved.step
  delete saved.pending
  function show() {
    sessionStorage.guide = JSON.stringify(saved)
    box.hidden = !saved.open
    pill.hidden = saved.open
    const s = STEPS[saved.step]
    box.replaceChildren()
    const head = document.createElement('header')
    head.innerHTML = `<span class="n">Step ${saved.step + 1} of ${STEPS.length}</span>`
    const x = document.createElement('button')
    x.className = 'x'; x.title = 'Hide guide'; x.textContent = '×'
    x.onclick = () => { saved.open = false; show() }
    head.append(x)
    const h = document.createElement('h3'); h.textContent = s.title
    box.append(head, h)
    for (const t of s.text) { const p = document.createElement('p'); p.textContent = t; box.append(p) }
    const row = document.createElement('div'); row.className = 'row'
    const back = document.createElement('button'); back.textContent = 'Back'; back.disabled = saved.step === 0
    back.onclick = () => go(saved.step - 1)
    const next = document.createElement('button'); next.className = 'go'
    next.textContent = saved.step === STEPS.length - 1 ? 'Start again' : 'Next'
    next.onclick = () => go(saved.step === STEPS.length - 1 ? 0 : saved.step + 1)
    row.append(back, next)
    box.append(row)
    if (arrived || here(s)) act(s)
  }
  function go(i) {
    saved.step = i
    saved.open = true
    const s = STEPS[i]
    if (here(s)) show()
    else { sessionStorage.guide = JSON.stringify({...saved, pending: i}); location.assign(BASE + s.url) }
  }
  pill.onclick = () => { saved.open = true; show() }
  show()
}

// Drive the real controls for a step: open a tab, switch on the segmentation layer, pick a correction, show drawings.
function act(s) {
  document.querySelectorAll('.guide-focus').forEach(n => n.classList.remove('guide-focus'))
  const until = (test, then, tries = 60) => { const n = test(); if (n) then(n); else if (tries) setTimeout(() => until(test, then, tries - 1), 150) }
  if (s.tab) until(() => [...document.querySelectorAll('[role=tab]')].find(b => b.textContent === s.tab), b => b.click())
  if (s.focus) until(() => document.querySelector(s.focus), n => n.classList.add('guide-focus'))
  if (s.segmentation) until(() => [...document.querySelectorAll('#objects label')].find(l => l.textContent === 'Segmentation'), l => {
    const box = l.querySelector('input')
    if (!box.checked) box.click()
    if (s.correction) until(() => document.querySelector('#objects select[aria-label=Correction]'), sel => {
      const o = [...sel.options].find(o => o.text.startsWith(s.correction))
      if (o && sel.value !== o.value) { sel.value = o.value; sel.dispatchEvent(new Event('change')) }
    })
  })
  if (s.drawing) until(() => { const b = document.getElementById('drawing'); return document.querySelector('#viewers canvas') && !b.disabled && b },
    b => setTimeout(() => { if (b.getAttribute('aria-pressed') !== 'true') b.click() }, 800))
}
