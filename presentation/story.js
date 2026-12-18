import { volume } from './volume.js'
import { buildStudy } from './study.js'
import { STEPS, REEL, NARRATION_END } from './script.js'

const $ = (selector) => document.querySelector(selector)
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)')
// [navigation label or null for a continuation, title]. Indices 0 to 4 are fixed by volume.js.
const chapters = [
  ['Interplane', 'Interplane: An Agent Harness for Cross-Modal Electron Microscopy'],
  ['Localization', 'Localization and boundary estimation'],
  ['Segmentation', 'Segmentation challenges'],
  ['SBF-SEM', 'Serial block-face electron microscopy'],
  [null, 'Virtual sectioning'],
  [null, '46 TEM fields, one SBF-SEM block'],
  ['Harness', 'Harness: an agent between two imaging modalities'],
  [null, 'Harness: contract and definitions'],
  [null, 'A recorded run'],
  ['Researchers', 'Researcher interaction'],
  ['Experiment', 'Artifact or short membrane?'],
  [null, 'Artifact or short membrane? Evaluation']
]
const challenges = [
  ['bend', 'Curvature', 'Compare a predicted bend with straight interpolation between flanks.'],
  ['contrast', 'Weak contrast', 'Retain the original mask where opposing intensity edges are unclear.'],
  ['adjacent', 'Adjacent boundaries', 'Check that proposed edges follow the same band on both flanks.'],
  ['gap', 'Apparent gap', 'Preserve interruptions. A break in a drawing cannot establish an opening.']
]
const sections = ['introduction', 'tem', 'segmentation', 'sbf-sem', 'virtual-section', 'scarcity', 'interplane', 'contract', 'run', 'researcher', 'investigation', 'evaluation']
const studies = ['scarcity', 'interplane', 'contract', 'run', 'researcher', 'investigation', 'evaluation']

let beat = 0, cue = 0, chapter = 0, drawn = true, value = 31
let study, renderVolume, start, request, traceStart
const faces = []
const frames = new Map()
const mic = $('#tem')
const plate = mic.getContext('2d')
// One navigation button per slide; continuation chapters belong to the slide before them.
const slideOf = chapters.map((_, i) => { let k = i; while (!chapters[k][0]) k--; return k })
const buttons = chapters.map(([name], i) => {
  if (!name) return null
  const button = document.createElement('button')
  button.textContent = name
  button.onclick = () => go(beats.findIndex(b => slideOf[b.chapter] === i))
  $('nav').append(button)
  return button
})

const examples = challenges.map(([key, name, note]) => {
  const figure = document.createElement('figure')
  figure.innerHTML = `<h2>${name}<span></span></h2>
    <div class="pair">
      <div class="crop"><canvas></canvas><span class="field"></span><span class="scale"></span></div>
      <div class="crop"><canvas aria-label="${name} pixel agreement map"></canvas><span class="field">Model vs drawing</span></div>
    </div><figcaption>${note}</figcaption>`
  $('#examples').append(figure)
  const [canvas, comparison] = figure.querySelectorAll('canvas')
  return { key, name, figure, canvas, comparison }
})

async function load(key) {
  const image = new Image()
  image.src = window.embeddedStudy?.images[key] ?? '/interplane/presentation/data/' + key + '.png'
  await image.decode()
  return image
}

// Reveal supplied pixels in connected order. A first flood finds an end
// of each stroke, a second orders its pixels without crossing unmarked gaps.
function drawingSteps(data, width, height) {
  const stride = width + 2
  const marked = new Uint8Array(stride * (height + 2))
  const offsets = [-stride-1, -stride, 1-stride, -1, 1, stride-1, stride, stride+1]
  let count = 0
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[4 * (y * width + x)]) {
        marked[(y + 1) * stride + x + 1] = 1
        count++
      }
    }
  }
  const queue = new Uint32Array(count)
  function walk(seed, from, to) {
    let end = 1
    queue[0] = seed
    marked[seed] = to
    for (let i = 0; i < end; i++) {
      for (const offset of offsets) {
        const p = queue[i] + offset
        if (marked[p] !== from) continue
        marked[p] = to
        queue[end++] = p
      }
    }
    return end
  }
  const steps = Array.from({ length: 96 }, () => [])
  for (let p = 0; p < marked.length; p++) {
    if (marked[p] !== 1) continue
    const tip = queue[walk(p, 1, 2) - 1]
    const length = walk(tip, 2, 0)
    for (let i = 0; i < length; i++) {
      const y = Math.floor(queue[i] / stride) - 1
      const x = queue[i] % stride - 1
      steps[Math.floor(i * steps.length / length)].push(4 * (y * width + x))
    }
  }
  return steps
}

async function prepareTEM(key) {
  const [image, drawing] = await Promise.all([load(key), load(key + '-mask')])
  const overlay = document.createElement('canvas')
  overlay.width = drawing.width
  overlay.height = drawing.height
  const mask = overlay.getContext('2d')
  mask.drawImage(drawing, 0, 0)
  const pixels = mask.getImageData(0, 0, drawing.width, drawing.height)
  const steps = drawingSteps(pixels.data, drawing.width, drawing.height)
  let painted = -1
  function reveal(progress) {
    const end = Math.ceil(steps.length * progress)
    if (painted === end) return
    if (painted < 0 || end < painted) {
      pixels.data.fill(0)
      painted = 0
    }
    while (painted < end) {
      for (const i of steps[painted++]) {
        pixels.data[i] = 20
        pixels.data[i + 1] = 255
        pixels.data[i + 2] = 192
        pixels.data[i + 3] = 182
      }
    }
    mask.putImageData(pixels, 0, 0)
  }
  if (key === 'field') {
    frames.set(key, { image, overlay, reveal, drawing })
    return
  }
  const { comparison, figure } = examples.find(e => e.key === key)
  comparison.width = image.width
  comparison.height = image.height
  const ctx = comparison.getContext('2d')
  ctx.drawImage(await load(key + '-prediction'), 0, 0)
  const map = ctx.getImageData(0, 0, image.width, image.height)
  const colors = [[14, 26, 34], [255, 196, 114], [225, 144, 206], [105, 242, 201]]
  let shared = 0, total = 0
  for (let i = 0; i < map.data.length; i += 4) {
    const reference = Number(pixels.data[i] > 0)
    const prediction = Number(map.data[i] > 0)
    shared += reference * prediction
    total += reference + prediction
    map.data.set(colors[reference + 2 * prediction], i)
  }
  ctx.putImageData(map, 0, 0)
  figure.querySelector('h2 span').textContent = 'Crop Dice ' + (200 * shared / total).toFixed(1) + '%'
  frames.set(key, { image, overlay, reveal })
}

function scaleBar(element, widthNm) {
  const compact = element.parentElement.clientWidth < 320
  const nm = widthNm > (compact ? 2000 : 5000) ? 1000 : 500
  element.textContent = nm === 1000 ? '1 µm' : nm + ' nm'
  element.style.width = (nm * 100) / widthNm + '%'
}

// Keep each pair registered over the complete evaluation crop.
function drawExamples(progress) {
  for (const { key, name, figure, canvas } of examples) {
    const { field, pitch } = study.tem[key]
    const { image, overlay, reveal } = frames.get(key)
    if (canvas.width !== image.width) {
      canvas.width = image.width
      canvas.height = image.height
    }
    const ctx = canvas.getContext('2d')
    ctx.drawImage(image, 0, 0)
    if (drawn) {
      reveal(progress)
      ctx.drawImage(overlay, 0, 0)
    }
    canvas.setAttribute('aria-label', name + ' in TEM ' + field)
    figure.querySelector('.field').textContent = 'TEM ' + field + (drawn ? ' + drawing' : '')
    scaleBar(figure.querySelector('.scale'), image.width * pitch)
  }
}

function sampleColumn() {
  if (!study || chapter !== 1) return
  const x = Number($('#intensity input').value)
  const { image, drawing } = frames.get('field')
  const detail = $('#detail').getContext('2d')
  // Rotate a native patch so its central column runs along the plot axis.
  detail.setTransform(0, -1, 1, 0, -260, x + 55)
  detail.drawImage(drawing, 0, 0)
  const mask = detail.getImageData(0, 54, 360, 1).data
  detail.drawImage(image, 0, 0)
  const line = detail.getImageData(0, 54, 360, 1).data
  detail.resetTransform()
  detail.fillStyle = '#ffd395'
  detail.fillRect(0, 54, 360, 1)
  let path = '', bands = ''
  for (let i = 0; i < 360; i++) {
    const u = (i * 390 / 359).toFixed(2)
    path += (i ? 'L' : 'M') + u + ' ' + (255 - line[i * 4]) * 0.5
    if (mask[i * 4]) bands += 'M' + u + ' 0v128'
  }
  $('#intensity output').textContent = x
  $('#signal').setAttribute('d', path)
  $('#bands').innerHTML = drawn ? `<path d="${bands}" stroke="#85f5d25c" stroke-width="1.1"/>` : ''
  $('#sample').style.left = 100 * (x + 0.5) / image.width + '%'
}
$('#intensity input').oninput = sampleColumn
const resize = new ResizeObserver(() => { if (chapter === 2) invalidate() })
for (const { canvas } of examples) resize.observe(canvas)

function drawImage(progress) {
  if (!study) return
  if (chapter === 2) return drawExamples(progress)
  const single = chapter === 3
  if (!single && chapter !== 1) return
  const index = 31 - value
  const { field, pitch } = study.tem.field
  const { image, overlay, reveal } = frames.get('field')
  const source = single ? faces[index] : image
  if (mic.width !== source.width) mic.width = source.width
  if (mic.height !== source.height) mic.height = source.height
  let label = 'TEM ' + field
  if (single) {
    label = 'SBF-SEM 00' + value
    if (drawn) label += index ? ' (estimated contour)' : ' (drawing centre)'
  }
  $('#field').textContent = label
  mic.setAttribute('aria-label', label)
  scaleBar($('#scale'), mic.width * (single ? 7 : pitch))
  plate.drawImage(source, 0, 0)
  if (!drawn) return
  if (!single) {
    reveal(progress)
    return plate.drawImage(overlay, 0, 0)
  }
  const trace = study.traces[index]
  plate.beginPath()
  for (let i = 0; i < progress * trace.length; i++) plate.lineTo(...trace[i])
  plate.strokeStyle = '#55ffcf'
  plate.lineWidth = 6
  plate.stroke()
}

function toggleDrawing() {
  drawn = !drawn
  sampleColumn()
  traceStart = performance.now()
  if (!drawn) drawImage(0)
  updateDrawing()
}
function updateDrawing() {
  const action = drawn ? 'Hide ' : 'Show '
  $('#annotation').textContent = action + (chapter === 3 ? 'contours' : 'drawing')
  $('#drawings').textContent = action + 'drawings'
  invalidate()
}

function slider(n) {
  value = n
  $('#slider input').value = n
  $('#slider output').textContent = chapter === 3 ? '00' + n : n + '°'
  if (chapter === 4) $('#profile h2 span').textContent = n + '°'
  if (chapter === 3) {
    $('#faceTitle span').textContent = '00' + n + (n === 31 ? ' (drawn)' : ' (estimated)')
    $('#lamina').textContent = 'Face 00' + n
  }
}

function showChapter(index) {
  window.scrollTo(0, 0)
  chapter = index
  const hash = '#' + sections[index]
  if (location.hash !== hash && (index || location.hash)) history.replaceState(null, '', hash)
  const [, title, copy] = chapters[index]
  const grid = index === 2
  $('main').classList.toggle('comparison', grid)
  $('h1').textContent = title
  $('#description').hidden = grid
  $('#description').textContent = copy ?? ''
  $('#examples').hidden = $('#drawings').hidden = $('#key').hidden = !grid
  $('#visual').hidden = grid || index >= 5
  studies.forEach((id, i) => { $('#' + id).hidden = index !== 5 + i })
  $('#inputs').hidden = index !== 0
  $('#sample').hidden = $('#intensity').hidden = index !== 1
  $('main').dataset.section = sections[index]
  const serial = index === 3
  $('main').classList.toggle('serial', serial)
  $('#stackTitle').hidden = $('#faceTitle').hidden = !serial
  $('#micrograph').hidden = $('#annotation').hidden = index !== 1 && !serial
  $('#scene').hidden = $('#rotate').hidden = index === 1 || grid || index >= 5
  buttons.forEach((button, i) => {
    if (!button) return
    if (i === slideOf[chapter]) button.setAttribute('aria-current', 'step')
    else button.removeAttribute('aria-current')
  })
  $('#profile').hidden = index !== 4
  $('#lamina').hidden = index === 4
  $('#stack').hidden = index !== 0
  $('#leaders').toggleAttribute('hidden', index === 4)
  $('#slider').hidden = index < 3 || index >= 5
  if (index === 0) $('#lamina').textContent = 'Basal lamina'
  drawn = true
  sampleColumn()
  if (serial || index === 4) {
    const input = $('#slider input')
    $('#slider span').textContent = index === 3 ? 'Block face' : 'Section angle'
    input.min = index === 3 ? 25 : -40
    input.max = index === 3 ? 31 : 40
    slider(index === 3 ? 31 : 20)
  }
  start = traceStart = performance.now()
  updateDrawing()
}

// One pass on entry or when restoring the overlay. Scrubbing is immediate.
function draw(now) {
  const t = reduceMotion.matches ? 4 : Math.max(0, Math.min(4, (now - start) / 1000))
  const progress = reduceMotion.matches || !drawn ? 1 : Math.max(0, Math.min(1, (now - traceStart) / 1600))
  const model = renderVolume && !$('#scene').hidden
  if (model) renderVolume(chapter, value, t, drawn ? progress : 0)
  drawImage(progress)
  request = (model && t < 4) || progress < 1 ? requestAnimationFrame(draw) : null
}
function invalidate() {
  if (study && !request) request = requestAnimationFrame(draw)
}

$('#prev').onclick = () => go(beat - 1)
$('#forward').onclick = () => go(beat + 1)
$('#slider input').oninput = (e) => {
  traceStart = -Infinity
  slider(Number(e.target.value))
  invalidate()
}
$('#annotation').onclick = $('#drawings').onclick = toggleDrawing
$('#source').onclick = () => $('dialog').showModal()
$('#dismiss').onclick = () => $('dialog').close()
$('#fullscreen').hidden = !document.fullscreenEnabled
$('#fullscreen').onclick = () =>
  document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()
document.onfullscreenchange = () => {
  $('#fullscreen').textContent = document.fullscreenElement ? 'Exit full screen' : 'Full screen'
}
document.onkeydown = (e) => {
  if ($('dialog').open || e.target.matches('input') || e.ctrlKey || e.metaKey || e.altKey) return
  if (e.key === 'ArrowRight') $('#forward').click()
  if (e.key === 'ArrowLeft') $('#prev').click()
  if (e.key === 'f') $('#fullscreen').click()
  if (e.key === 'p') narration.paused ? play() : stop()
}

// Narrated playback: the recording drives the steps on the times in script.js.
const narration = new Audio('/interplane/presentation/media/narration.m4a')
narration.preload = 'auto'
let follow
function play() {
  go(0)
  narration.currentTime = 0
  document.body.classList.add('playing')
  narration.play().catch(stop)
  const tick = () => {
    const t = narration.currentTime
    let i = beats.length - 1
    while (i > 0 && beats[i].t > t) i--
    if (i !== beat) go(i)
    if (narration.ended || t >= NARRATION_END) return stop()
    follow = requestAnimationFrame(tick)
  }
  follow = requestAnimationFrame(tick)
}
function stop() {
  cancelAnimationFrame(follow)
  narration.pause()
  document.body.classList.remove('playing')
}
window.playNarration = play

// Frame-by-frame video export (a script drives a fake clock): show the step at narration
// time t and seek the recorded run to where continuous playback would be.
window.renderAt = (t) => {
  rendering = true
  let i = beats.length - 1
  while (i > 0 && beats[i].t > t) i--
  if (i !== beat) go(i)
  if (beats[i].action !== 'reel') return Promise.resolve(i)
  let e = 0
  beats.forEach((b, k) => {
    if (b.action === 'reel' && k <= i) e += (k === i ? t : beats[k + 1].t) - b.t
  })
  e = (e * 1.25) % REEL.reduce((sum, [a, b]) => sum + b - a, 0)
  let k = 0
  while (e > REEL[k][1] - REEL[k][0]) e -= REEL[k][1] - REEL[k++][0]
  document.querySelectorAll('#reelSteps li').forEach((li, j) => li.classList.toggle('now', j === k))
  video.pause()
  const target = REEL[k][0] + e
  if (Math.abs(video.currentTime - target) < 0.004) return Promise.resolve(i)
  return new Promise((resolve) => {
    video.addEventListener('seeked', () => resolve(i), { once: true })
    video.currentTime = target
  })
}

function openSection() {
  if (location.hash === '#play') return
  const i = Math.max(0, sections.indexOf(location.hash.slice(1)))
  if (beats[beat].chapter !== i || !started) go(beats.findIndex(b => b.chapter === i))
}
window.addEventListener('hashchange', openSection)

async function init() {
  openSection()
  if (location.hash === '#play') go(0)
  const data = window.embeddedStudy?.data ?? (await (await fetch('/interplane/presentation/data/study.json')).json())
  const record = window.embeddedStudy?.harness ?? (await (await fetch('/interplane/presentation/data/harness.json')).json())
  await Promise.all([
    ...data.traces.map(async (_, i) => { faces[i] = await load(31 - i) }),
    ...Object.keys(data.tem).map(prepareTEM)
  ])
  study = data
  const compare = window.embeddedStudy?.compare ?? (await fetch('/interplane/presentation/data/compare.json').then((r) => r.ok ? r.json() : null))
  buildStudy(record, compare)
  $('#tiles').innerHTML = '<i></i>'.repeat(46)
  act(beats[beat])
  sampleColumn()
  start = traceStart = performance.now()
  invalidate()
  try {
    renderVolume = volume(data.traces, faces, invalidate)
    $('#message').hidden = true
  } catch (error) {
    console.error(error)
    $('#scene').append($('#message'))
    $('#message').textContent = '3D view needs WebGL 2. TEM images and single faces remain available.'
  }
}

// The steps Next moves through, with the chapter each shows and what its visual does.
const beats = STEPS.map(([t, key, action = '']) => ({ t, chapter: sections.indexOf(key), action }))

let timer, started = false, rendering = false
function animate(from, to, ms, each) {
  cancelAnimationFrame(timer)
  if (reduceMotion.matches) return each(to)
  const t0 = performance.now()
  const tick = (now) => {
    const k = Math.min(1, (now - t0) / ms)
    each(Math.round(from + (to - from) * (1 - (1 - k) ** 2)))
    if (k < 1) timer = requestAnimationFrame(tick)
  }
  timer = requestAnimationFrame(tick)
}
function setSlider(n) {
  traceStart = -Infinity
  slider(n)
  invalidate()
}

const video = $('#reel')
function playReel(i) {
  cue = i % REEL.length
  const [from, , caption] = REEL[cue]
  $('#reelChip').textContent = caption
  document.querySelectorAll('#reelSteps li').forEach((li, j) => li.classList.toggle('now', j === cue))
  video.currentTime = from
  video.playbackRate = 1.25
  if (!reduceMotion.matches) video.play().catch(() => {})
}
video.ontimeupdate = () => {
  if (video.currentTime >= REEL[cue][1]) playReel(cue + 1)
}

// Architecture walk-through: each step cuts the named parts out of a dimmed overlay (viewBox 1600 x 930).
const SPOTS = [
  [[1306, 26, 278, 80], [926, 196, 328, 94], [36, 196, 308, 94]],                       // browser, serve, Claude Code
  [[36, 346, 308, 94], [416, 356, 198, 138]],                                           // interplane mcp, tools.py
  [[396, 556, 858, 158]],                                                               // science package
  [[396, 556, 858, 158], [1306, 556, 278, 80], [1306, 686, 278, 80]],                   // with Valency and NOMAD
  [[626, 356, 198, 138], [836, 356, 198, 138]],                                         // contract.py, evaluator.py
  [[1046, 356, 188, 138], [1046, 772, 188, 110]],                                       // ledger.py, SQLite ledger
  [[1306, 556, 278, 80]]                                                                // Valency alone
]
const CARD = [0, 1, 2, 3, 4, 5, 3]
function spotlight(n) {
  const rects = SPOTS[n - 1].map(([x, y, w, h]) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="8"/>`).join('')
  $('#holeCuts').innerHTML = $('#holeLines').innerHTML = rects
  document.querySelectorAll('#archSteps article').forEach((li, i) => li.classList.toggle('now', i === CARD[n - 1]))
}

function act({ action, chapter: c }) {
  cancelAnimationFrame(timer)
  const [kind, arg] = action.split(':')
  if (kind === 'spot') spotlight(Number(arg))
  examples.forEach((e, i) => e.figure.classList.toggle('dim', kind === 'focus' && i !== Number(arg)))
  const view = $('#' + sections[c])
  view?.querySelectorAll('[data-step]').forEach((el) => {
    el.classList.toggle('pending', kind === 'step' && Number(el.dataset.step) > Number(arg))
    el.classList.toggle('past', kind === 'step' && Number(el.dataset.step) < Number(arg))
  })
  $('#evaluation').classList.toggle('grown', kind === 'grow' || kind === 'objective')
  $('#evaluation').classList.toggle('closing', kind === 'objective')
  if (kind === 'sweep') animate(31, 25, 4200, setSlider)
  if (kind === 'drawn') animate(value, 31, 900, setSlider)
  if (kind === 'tilt') animate(-30, 30, 5200, setSlider)
  if (kind === 'reel') { if (rendering) return; if (video.paused || cue === 0 && video.currentTime < 1) playReel(cue) }
  else video.pause()
}

function go(i) {
  if (i < 0 || i >= beats.length) return
  const b = beats[i]
  beat = i
  if (b.chapter !== chapter || !started) showChapter(b.chapter)
  started = true
  $('#prev').disabled = i === 0
  $('#forward').disabled = i === beats.length - 1
  if (study) act(b)
}

init().catch((error) => {
  $('#message').textContent = 'Could not load the reference images. Reload to try again.'
  console.error(error)
})
