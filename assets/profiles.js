import {$, api, el, notify} from './ui.js'
import {distance} from './viewer.js'

let generation = 0
let curves = []
let currentKey
const canvas = $('graph')
const context = canvas.getContext('2d')

export async function profiles(key, sources) {
  const version = ++generation
  currentKey = key
  curves = []
  render()
  if (sources.some(s => s.view.line)) $('profileInfo').textContent = 'Sampling native pixels…'
  try {
    const results = await Promise.all(sources.filter(s => s.view.line).map(async source => {
      const name = source.record.name
      const line = source.view.line.join(',')
      const data = await api(`/interplane/api/${key}/profile/${name}?line=${line}`)
      return {...data, name, color:source.tone, bits:source.record.bits}
    }))
    if (version !== generation) return
    curves = results
    render()
  } catch (error) {
    if (version === generation) notify(error.message)
  }
}

function render() {
  $('legend').replaceChildren()
  for (const curve of curves) el('span', curve.name, $('legend')).style.color = curve.color
  $('profileInfo').textContent = !curves.length ? 'Drag a profile across an image' :
    preview ? 'Example lines · Native intensity' : 'Native intensity · Line length'
  $('length').textContent = curves.map(c => distance(c.length_nm)).join(' / ')
  $('csv').disabled = !curves.length
  plot()
}

function plot(pointer) {
  const width = canvas.clientWidth, height = canvas.clientHeight
  canvas.width = width*devicePixelRatio
  canvas.height = height*devicePixelRatio
  const ctx = context
  ctx.scale(devicePixelRatio,devicePixelRatio)
  if (!curves.length) {
    ctx.fillStyle = '#a5b2bd'
    ctx.font = '14px Instrument'
    ctx.textAlign = 'center'
    ctx.fillText('Select Profile to sample a line',width/2,height/2)
    return
  }
  const max = Math.max(...curves.map(c => c.length_nm))
  const range = curves.some(c => c.bits === 16) ? 65535 : 255
  const left = range === 255 ? 30 : 44
  const size = width-left-23, bottom = height-23
  ctx.font = '11px Consolas,monospace'
  ctx.fillStyle = '#a5b2bd'
  ctx.strokeStyle = '#333b41'
  ctx.lineWidth = 1
  for (const part of [0,.5,1]) {
    const y = 9 + (bottom-9)*part
    ctx.textAlign = 'right'
    ctx.fillText(Math.round(range*(1-part)),left-7,y+3)
    ctx.beginPath()
    ctx.moveTo(left,y)
    ctx.lineTo(width-16,y)
    ctx.stroke()
  }
  ctx.textAlign = 'center'
  for (let tick=0; tick<=4; tick++) {
    const label = +((max*tick/4).toPrecision(4)) + (tick === 4 ? ' nm' : '')
    ctx.fillText(label,left+size*tick/4,height-5)
  }
  for (const c of curves) {
    ctx.beginPath()
    ctx.strokeStyle = c.color
    ctx.lineWidth = 1.6
    c.values.forEach((value,index) => {
      ctx.lineTo(left + size*index*c.step_nm/max, bottom - value/range*(bottom-9))
    })
    ctx.stroke()
  }
  $('sample').textContent = ''
  if (pointer >= left && pointer <= left+size && curves.length) {
    const nm = (pointer-left)/size*max
    const labels = curves.filter(c => c.length_nm >= nm).map(c =>
      c.name+' '+c.values[Math.round(nm/c.step_nm)])
    $('sample').textContent = [distance(nm), ...labels].join(' · ')
    ctx.fillStyle = '#ffffff88'
    ctx.fillRect(pointer,9,1,bottom-9)
  }
}

new ResizeObserver(() => plot()).observe(canvas)
canvas.onpointermove = event => plot(event.offsetX)
canvas.onpointerleave = () => plot()

$('csv').onclick = () => {
  const lines = ['collection,field,x0,y0,x1,y1,distance_nm,native_intensity']
  for (const c of curves) {
    c.values.forEach((value,index) => lines.push([currentKey,c.name,...c.line,index*c.step_nm,value].join(',')))
  }
  const url = URL.createObjectURL(new Blob([lines.join('\n')], {type:'text/csv'}))
  const link = document.createElement('a')
  link.href = url
  link.download = currentKey+'-profiles.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url),1000)
}
