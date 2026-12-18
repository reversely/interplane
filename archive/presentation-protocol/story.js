import { volume } from './volume.js'

const $ = (selector) => document.querySelector(selector)
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)')
const chapters = [
  ['Introduction', 'Basement membrane segmentation',
    'Can 3D structure from serial electron microscopy improve segmentation of basal lamina in human lung TEM images?'],
  ['TEM', 'Localization and boundary estimation',
    'Transmission electron microscopy shows a 2D section. Move the gold line to compare local contrast with the supplied drawing.'],
  ['Segmentation', 'Segmentation challenges'],
  ['SBF-SEM', 'Serial block-face scanning electron microscopy',
    'At a separate lung site, optical flow tracks a drawing from face 0031 back through six earlier faces. Contour identity across depth remains unverified.'],
  ['Virtual sectioning', 'Virtual sectioning',
    'Tilt a plane through the surface estimated from seven contours. Depth is expanded for display because serial spacing is unknown.'],
  ['Protocol', 'Predicting a hidden TEM interval',
    'Can serial geometry improve a TEM mask? This test uses automatic serial patches, separate from the drawing-based 3D illustration.']
]
const challenges = [
  ['bend', 'Curvature', 'Compare a predicted bend with straight interpolation between flanks.'],
  ['contrast', 'Weak contrast', 'Retain the original mask where opposing intensity edges are unclear.'],
  ['adjacent', 'Adjacent boundaries', 'Check that proposed edges follow the same band on both flanks.'],
  ['gap', 'Apparent gap', 'Preserve interruptions. A break in a drawing cannot establish an opening.']
]
const sections = ['introduction', 'tem', 'segmentation', 'sbf-sem', 'virtual-section', 'protocol']

let chapter = 0, drawn = true, value = 31
let study, renderVolume, start, request, traceStart
const faces = []
const frames = new Map()
const mic = $('#tem')
const plate = mic.getContext('2d')
const buttons = chapters.map(([name], i) => {
  const button = document.createElement('button')
  button.textContent = name
  button.onclick = () => showChapter(i)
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
  image.src = window.embeddedStudy?.images[key] ?? '/presentation/data/' + key + '.png'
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
  $('#visual').hidden = grid || index === 5
  $('#protocol').hidden = index !== 5
  $('#inputs').hidden = index !== 0
  $('#sample').hidden = $('#intensity').hidden = index !== 1
  $('main').dataset.section = sections[index]
  const serial = index === 3
  $('main').classList.toggle('serial', serial)
  $('#stackTitle').hidden = $('#faceTitle').hidden = !serial
  $('#micrograph').hidden = $('#annotation').hidden = index !== 1 && !serial
  $('#scene').hidden = $('#rotate').hidden = index === 1 || grid || index === 5
  buttons.forEach((button, i) => {
    if (i === chapter) button.setAttribute('aria-current', 'step')
    else button.removeAttribute('aria-current')
  })
  $('#prev').disabled = index === 0
  $('#forward').disabled = index === chapters.length - 1
  $('#profile').hidden = index !== 4
  $('#lamina').hidden = index === 4
  $('#stack').hidden = index !== 0
  $('#leaders').toggleAttribute('hidden', index === 4)
  $('#slider').hidden = index < 3 || index === 5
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

$('#prev').onclick = () => showChapter(chapter - 1)
$('#forward').onclick = () => showChapter(chapter + 1)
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
}

function openSection() {
  showChapter(Math.max(0, sections.indexOf(location.hash.slice(1))))
}
window.addEventListener('hashchange', openSection)

async function prepareProtocol(pilot) {
  const field = await load('t38')
  $('#context image').setAttribute('href', field.src)
  $('#context path:last-child').setAttribute('d', pilot.edges.map(([row, a, b]) =>
    `M${a + .5} ${row + .5}H${b + .5}`).join(''))
  for (const { name, distance, weight } of pilot.references) {
    const row = $('tbody').insertRow()
    row.insertCell().textContent = name
    const patch = await load(name.toLowerCase())
    patch.alt = 'Aligned projection of ' + name
    row.insertCell().append(patch)
    row.insertCell().textContent = distance.toFixed(1) + ' nm'
    row.insertCell().textContent = (weight * 100).toFixed(1) + '%'
  }
  for (const [key, label] of [
    ['geometry', 'Frozen prediction'], ['image', 'Original mask'],
    ['guided_geometry', 'Refined mask'], ['drawing', 'Drawing']
  ]) {
    const mask = pilot.masks[key]
    const canvas = document.createElement('canvas')
    canvas.width = mask[0].length
    canvas.height = mask.length
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = key === 'drawing' ? '#85f5d2' : key === 'geometry' ? '#ffd395' : '#c9e2fa'
    mask.forEach((row, y) => row.forEach((v, x) => { if (v) ctx.fillRect(x, y, 1, 1) }))
    const strip = document.createElement('div')
    strip.append(label, canvas)
    $('#strips').append(strip)
  }
  $('#sampleSize').textContent = `Only ${pilot.marked} of ${pilot.paired} windows contained drawn pixels.`
  const sites = Object.entries(pilot.windows)
  const header = $('#windows').createTHead().insertRow()
  for (const name of ['Window', ...Object.keys(pilot.windows)]) {
    const th = document.createElement('th')
    th.textContent = name
    header.append(th)
  }
  const body = $('#windows').createTBody()
  for (let i = 0; i < sites[0][1].length; i++) {
    const row = body.insertRow()
    row.insertCell().textContent = i + 1
    for (const [, counts] of sites) {
      const cell = row.insertCell()
      cell.textContent = counts[i]
      if (counts[i]) cell.className = 'marked'
    }
  }
  for (const [key, label] of [
    ['linear', 'Straight interpolation'], ['tem', 'TEM library'], ['geometry', 'Serial geometry'],
    ['image', 'Original mask'], ['guided_geometry', 'Refined mask']
  ]) {
    const score = pilot.dice[key] * 100
    $('#scores').insertAdjacentHTML('beforeend',
      `<div>${label}<span><b style="width:${score}%"></b></span><strong>${score.toFixed(2)}%</strong></div>`)
  }
}

async function init() {
  openSection()
  const data = window.embeddedStudy?.data ?? (await (await fetch('/presentation/data/study.json')).json())
  await Promise.all([
    prepareProtocol(window.embeddedStudy?.pilot ?? (await (await fetch('/presentation/data/pilot.json')).json())),
    ...data.traces.map(async (_, i) => { faces[i] = await load(31 - i) }),
    ...Object.keys(data.tem).map(prepareTEM)
  ])
  study = data
  sampleColumn()
  start = traceStart = performance.now()
  invalidate()
  try {
    renderVolume = volume(data.traces, faces, invalidate)
    $('#message').hidden = true
  } catch (error) {
    console.error(error)
    $('#scene').append($('#message'))
    $('#message').textContent = 'The 3D view needs WebGL 2. TEM images and single faces remain available.'
  }
}
init().catch((error) => {
  $('#message').textContent = 'Could not load the reference images. Reload to try again.'
  console.error(error)
})
