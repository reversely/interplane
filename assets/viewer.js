// Pixel centres have integer coordinates. Zoom is CSS pixels per source pixel.
const tileSize = 512
const cache = new Map()
const pending = new Map()
const failed = new Set()
export const clamp = (value, low, high) => Math.max(low, Math.min(high, value))
export const distance = nm => nm >= 1000 ? +(nm / 1000).toFixed(2) + ' µm' : +nm.toFixed(1) + ' nm'

export function tileUrl(key, record, layer = 'array', level = record.levels, x = 0, y = 0) {
  return `/interplane/api/${key}/tile/${record.name}/${layer}/${level}/${x}/${y}`
}

function requestTile(url, invalidate) {
  if (cache.has(url)) {
    const image = cache.get(url)
    cache.delete(url)
    cache.set(url, image)
    return image
  }
  if (failed.has(url)) return
  if (!pending.has(url)) {
    const abort = new AbortController()
    const listeners = new Set()
    pending.set(url, {abort, listeners})
    fetch(url, {signal: abort.signal}).then(response => {
      if (!response.ok) throw Error('Missing tile')
      return response.blob()
    }).then(blob => createImageBitmap(blob)).then(image => {
      if (abort.signal.aborted) return image.close()
      cache.set(url, image)
      if (cache.size > 96) {
        const oldest = cache.keys().next().value
        cache.get(oldest).close()
        cache.delete(oldest)
      }
    }).catch(error => {
      if (error.name !== 'AbortError') failed.add(url)
    }).finally(() => {
      if (pending.get(url)?.abort === abort) pending.delete(url)
      for (const listener of listeners) listener()
    })
  }
  pending.get(url).listeners.add(invalidate)
}

export function viewport(r) {
  return {x: r.width / 2, y: r.height / 2, zoom: 1, contrast: 1, brightness: 1}
}

export class Viewer {
  constructor(canvas, key, record, view, tone, events) {
    Object.assign(this, {canvas, key, record, view, tone, events})
    this.context = canvas.getContext('2d')
    this.invalidate = () => {
      if (!this.frame) this.frame = requestAnimationFrame(() => {
        this.frame = null
        this.paint()
      })
    }
    this.observer = new ResizeObserver(this.invalidate)
    this.observer.observe(canvas)
    canvas.onwheel = event => {
      event.preventDefault()
      events.activate()
      if (!event.ctrlKey && events.step) return events.step(Math.sign(event.deltaY))
      this.zoom(view.zoom * Math.exp(-event.deltaY * .002), event.offsetX, event.offsetY)
    }
    canvas.onpointerdown = event => {
      if (event.button !== 0 || !event.isPrimary) return
      events.activate()
      canvas.setPointerCapture(event.pointerId)
      const start = this.point(event)
      const [x, y] = start
      if (x < 0 || y < 0 || x >= record.width || y >= record.height) return
      const draw = canvas.classList.contains('draw')
      const property = canvas.classList.contains('region') ? 'region' : 'line'
      this.drag = {draw, property, start, x: view.x, y: view.y, px: event.clientX, py: event.clientY}
      if (draw && view[property]) {
        const [a, b, c, d] = view[property]
        const near = (u, v) => Math.hypot(u-x, v-y) * view.zoom < 10
        if (near(a, b)) this.drag.start = [c, d]
        else if (near(c, d)) this.drag.start = [a, b]
        else if (property==='region' && near(a,d)) this.drag.start=[c,b]
        else if (property==='region' && near(c,b)) this.drag.start=[a,d]
      }
    }
    canvas.onpointermove = event => {
      const drag = this.drag
      const [x, y] = this.point(event)
      events.coordinate(x, y)
      if (!drag) return
      if (drag.draw) {
        this.preview = [...drag.start, clamp(x, 0, record.width-1), clamp(y, 0, record.height-1)]
      } else {
        view.x = clamp(drag.x + (drag.px-event.clientX)/view.zoom, 0, record.width)
        view.y = clamp(drag.y + (drag.py-event.clientY)/view.zoom, 0, record.height)
      }
      this.invalidate()
    }
    canvas.onpointerup = () => {
      if (!this.drag) return
      const line = this.preview
      const {property}=this.drag
      this.drag = this.preview = null
      if (line && (property==='region' ? line[0]!==line[2] && line[1]!==line[3] :
          line[0] !== line[2] || line[1] !== line[3])) events.profile(line,property)
      else events.changed()
      this.invalidate()
    }
    canvas.onpointercancel = canvas.onpointerup
    canvas.ondblclick = () => events.expand()
  }

  destroy() {
    this.observer.disconnect()
    cancelAnimationFrame(this.frame)
    this.release(new Set())
  }

  release(visible) {
    for (const [url, item] of pending) {
      if (visible.has(url)) continue
      item.listeners.delete(this.invalidate)
      if (!item.listeners.size) {
        item.abort.abort()
        pending.delete(url)
      }
    }
  }

  point(event) {
    const {view, canvas} = this
    return [Math.floor(view.x + (event.offsetX - canvas.clientWidth/2)/view.zoom),
            Math.floor(view.y + (event.offsetY - canvas.clientHeight/2)/view.zoom)]
  }

  fit(cover = false) {
    const {record, canvas, view} = this
    const scale = cover ? Math.max : Math.min
    view.x = record.width/2
    view.y = record.height/2
    view.zoom = Math.min(32, scale(canvas.clientWidth/record.width, canvas.clientHeight/record.height))
    this.invalidate()
  }

  zoom(value, x = this.canvas.clientWidth/2, y = this.canvas.clientHeight/2) {
    const {record, view, canvas} = this
    const min = Math.min(canvas.clientWidth/record.width, canvas.clientHeight/record.height, 1) / 2
    const zoom = clamp(value, min, 32)
    view.x = clamp(view.x + (x-canvas.clientWidth/2)*(1/view.zoom-1/zoom), 0, record.width)
    view.y = clamp(view.y + (y-canvas.clientHeight/2)*(1/view.zoom-1/zoom), 0, record.height)
    view.zoom = zoom
    this.events.changed()
    this.invalidate()
  }

  paint() {
    const {canvas, context: ctx, record: r, view: v} = this
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = devicePixelRatio
    if (!w || !h) return
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {
      canvas.width = Math.round(w*dpr)
      canvas.height = Math.round(h*dpr)
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    const z = v.zoom, left = w/2 - v.x*z, top = h/2 - v.y*z
    const level = clamp(Math.floor(Math.log2(1/(z*dpr))), 0, r.levels)
    const stride = tileSize * 2**level
    const visible = new Set()
    const get = (layer, depth, x, y) => {
      const url = tileUrl(this.key, r, layer, depth, x, y)
      visible.add(url)
      return requestTile(url, this.invalidate)
    }
    ctx.save()
    ctx.imageSmoothingEnabled = z*dpr < 1
    if (!this.raw) ctx.filter = `brightness(${v.brightness}) contrast(${v.contrast})`
    const overview = this.hidePixels ? null : get('array', r.levels, 0, 0)
    if (overview) ctx.drawImage(overview, left, top, r.width*z, r.height*z)
    for (const layer of this.overlay && r.drawing ? ['array', 'drawing'] : ['array']) {
      if (layer === 'array' && this.hidePixels) continue
      if (layer === 'drawing') {
        ctx.filter = 'none'
        ctx.globalAlpha = .7
      }
      const step = stride*z
      for (let i = Math.max(0, Math.floor(-left/step)); i*stride < r.width && left+i*step < w; i++) {
        for (let j = Math.max(0, Math.floor(-top/step)); j*stride < r.height && top+j*step < h; j++) {
          const image = get(layer, level, i, j)
          if (!image) continue
          const px = Math.round((left+i*step)*dpr)/dpr, py = Math.round((top+j*step)*dpr)/dpr
          const right = left + Math.min((i+1)*stride, r.width)*z
          const bottom = top + Math.min((j+1)*stride, r.height)*z
          ctx.drawImage(image, px, py, Math.round(right*dpr)/dpr-px, Math.round(bottom*dpr)/dpr-py)
        }
      }
    }
    ctx.restore()
    this.release(visible)
    canvas.nextElementSibling.textContent = [...visible].some(url => failed.has(url))
      ? 'Missing tiles · Reload to retry' : !this.hidePixels && !overview ? 'Loading…' : ''
    if (!this.raw) this.events.paint?.(ctx, left, top, z)
    const region=this.drag?.property==='region' && this.preview || v.region
    if(region && !this.raw) {
      const [x,y,u,t]=region.map((n,i)=>(i%2?top:left)+(n+.5)*z)
      ctx.save()
      ctx.strokeStyle='#a3beff'
      ctx.fillStyle='#8ca6ff18'
      ctx.fillRect(x,y,u-x,t-y)
      ctx.lineWidth=1.5
      ctx.strokeRect(x,y,u-x,t-y)
      ctx.fillStyle='#cbd9ff'
      for(const a of [x,u]) for(const b of [y,t]) ctx.fillRect(a-3,b-3,6,6)
      ctx.font='13px Instrument'
      const lengths=[0,1].map(i=>distance(Math.abs(region[i]-region[i+2])*r.pitch[i]))
      ctx.fillText(lengths.join(' × '),Math.min(x,u),Math.max(16,Math.min(y,t)-9))
      ctx.restore()
    }
    const line = this.drag?.property==='line' && this.preview || v.line
    if (line && !this.raw) {
      const [x, y, u, t] = line.map((value, index) => (index%2 ? top : left) + (value+.5)*z)
      ctx.save()
      ctx.shadowColor = '#000'
      ctx.shadowBlur = 3
      ctx.lineWidth = 2.5
      ctx.strokeStyle = ctx.fillStyle = this.tone
      ctx.beginPath()
      ctx.moveTo(x, y)
      ctx.lineTo(u, t)
      ctx.stroke()
      for (const [a,b] of [[x,y],[u,t]]) {
        ctx.beginPath()
        ctx.arc(a,b,4,0,Math.PI*2)
        ctx.fill()
        ctx.strokeStyle = '#15262b'
        ctx.lineWidth = 1
        ctx.stroke()
      }
      ctx.restore()
    }
    const target = Math.min(w/4, 104)*r.pitch[0]/z
    const decade = 10**Math.floor(Math.log10(target))
    const nm = [5,2,1].find(k => k*decade <= target)*decade
    const length = nm*z/r.pitch[0]
    ctx.fillStyle = '#090d11bf'
    ctx.fillRect(12,h-45,Math.max(74,length+20),34)
    ctx.fillStyle = 'white'
    ctx.font = '12px Instrument'
    ctx.fillText(distance(nm),22,h-29)
    ctx.fillRect(22,h-22,length,2)
  }
}
