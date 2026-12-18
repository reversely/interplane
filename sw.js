// Read-only static copy of the interplane service. Answers the pages' /api calls from recorded files
// (written by scripts/export_site.py). Live runs, imports and saves are refused; nothing needs an API key.
const BASE = new URL('./', self.location).pathname
const API = BASE + 'api/'
const READ_ONLY = 'Read-only demo: recorded runs only. Live runs, imports and saves need a local install.'

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()))

const cache = new Map()
const load = path => {
  if (!cache.has(path)) cache.set(path, fetch(BASE + path).then(r => { if (!r.ok) throw Error(path); return r.json() }))
  return cache.get(path)
}
const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {'Content-Type': 'application/json'}})
const refuse = (message = READ_ONLY, status = 400) => json({error: message}, status)
const png = async path => {
  const r = await fetch(BASE + path)
  return r.ok ? new Response(r.body, {headers: {'Content-Type': 'image/png'}}) : null
}

// The study a page shows: ?run=<run id or study> on the page, else the latest recorded run.
async function study(event) {
  const index = await load('data/studies/index.json')
  const client = event.clientId && await self.clients.get(event.clientId)
  const asked = client ? new URL(client.url).searchParams.get('run') : null
  const hit = index.find(s => s.run === asked || s.study === asked) || index.at(-1)
  return load(`data/studies/${hit.study}.json`)
}

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  if (url.origin !== location.origin || !url.pathname.startsWith(API)) return
  event.respondWith(answer(event, url).catch(e => refuse(String(e.message || e), 500)))
})

async function answer(event, url) {
  const path = url.pathname.slice(API.length)
  const post = event.request.method === 'POST'
  const body = post ? await event.request.clone().text().then(t => { try { return JSON.parse(t) } catch { return {} } }) : {}
  let m

  if (path === 'collections') return post ? refuse() : json(await load('data/collections.json'))
  if (path === 'harness/health') return json({result: {ok: true, static: true}})
  if (path === 'harness/contract') return json(await load('data/contract.json'))
  if (path === 'harness/agent/start') return refuse()
  if (path === 'harness/agent/runs') {
    const index = await load('data/studies/index.json')
    const runs = await Promise.all(index.map(s => load(`data/studies/${s.study}.json`).then(d => d.run)))
    return json({result: runs.sort((a, b) => b.started - a.started)})
  }
  if ((m = path.match(/^harness\/agent\/(run-[\w-]+)$/))) {
    const index = await load('data/studies/index.json')
    const s = index.find(x => x.run === m[1])
    if (!s) return refuse('Unknown run', 404)
    const d = await load(`data/studies/${s.study}.json`)
    const after = +url.searchParams.get('after') || 0
    return json({result: {...d.turns, items: d.turns.items.slice(after)}})
  }
  if ((m = path.match(/^harness\/overlay\/[\w-]+\/([\w-]+)$/))) {
    const d = await study(event)
    const trial = url.searchParams.get('trial')
    const key = trial ? d.overlays[trial] : 'control'
    if (!key) return refuse('Unknown trial', 404)
    const name = `data/overlay/${m[1]}/${key}` + (+url.searchParams.get('stroke') ? '-s3' : '')
    const image = await png(name + '.png')
    if (image) return image
    const why = await fetch(BASE + name + '.json')
    return why.ok ? json(await why.json(), 400) : refuse('Segmentation not recorded for this field', 404)
  }
  if ((m = path.match(/^harness\/(\w+)$/)) && post) {
    const d = await study(event)
    if (m[1] === 'feed') return json({result: d.feed.filter(e => e.seq > (body.since || 0))})
    if (m[1] in d && ['trials', 'evaluations', 'follows', 'collection', 'inbox'].includes(m[1])) return json({result: d[m[1]]})
    return refuse()
  }
  if ((m = path.match(/^[\w-]+\/tile\/([\w-]+)\/(array|drawing)\/(\d+)\/(\d+)\/(\d+)$/))) {
    return await png(`data/tiles/${m[1]}/${m[2]}/${m[3]}/${m[4]}_${m[5]}.png`) || refuse('Tile outside acquisition.')
  }
  if ((m = path.match(/^[\w-]+\/profile\/([\w-]+)$/))) return profile(m[1], url.searchParams.get('line'))
  if ((m = path.match(/^[\w-]+\/revision\/\d+$/))) return refuse('Not found', 404)
  if ((m = path.match(/^[\w-]+\/(draft|save|verify)$/)) && post) {
    if (m[1] === 'draft') return json({stamp: body.stamp})
    if (m[1] === 'verify') return json({count: (await load('data/snapshot.json')).manifest.records.length})
    return refuse()
  }
  if (/^[\w-]+$/.test(path) && !post) return json(await load('data/snapshot.json'))
  return refuse('Not part of the demo', 404)
}

// Intensity profile, computed as the service does (interplane/workspace/images.py: profile) from the
// native-resolution level-0 tiles, which hold the 8-bit source pixels losslessly.
const tiles = new Map()
async function tile(name, x, y) {
  const k = `${name}/${x}_${y}`
  if (!tiles.has(k)) tiles.set(k, (async () => {
    const blob = await (await fetch(`${BASE}data/tiles/${name}/array/0/${x}_${y}.png`)).blob()
    const bitmap = await createImageBitmap(blob, {colorSpaceConversion: 'none', premultiplyAlpha: 'none'})
    const canvas = new OffscreenCanvas(bitmap.width, bitmap.height)
    const c = canvas.getContext('2d', {willReadFrequently: true})
    c.drawImage(bitmap, 0, 0)
    return {w: bitmap.width, data: c.getImageData(0, 0, bitmap.width, bitmap.height).data}
  })())
  return tiles.get(k)
}
const rint = v => { const f = Math.floor(v), d = v - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : (f % 2 === 0 ? f : f + 1) }   // numpy rint: half to even

async function profile(name, raw) {
  const r = (await load('data/snapshot.json')).manifest.records.find(x => x.name === name)
  if (!r) return refuse('Not found', 404)
  const line = (raw || '').split(',').map(Number)
  if (line.length !== 4 || line.some((v, i) => !Number.isInteger(v) || v < 0 || v >= [r.width, r.height][i % 2]))
    return refuse('Select two points within the native image.')
  const [x, y, ex, ey] = line
  if (x === ex && y === ey) return refuse('Draw a longer profile.')
  const dx = ex - x, dy = ey - y
  const length = Math.hypot(dx * r.pitch[0], dy * r.pitch[1])
  const steps = Math.max(Math.abs(dx), Math.abs(dy))
  const values = []
  for (let i = 0; i <= steps; i++) {
    const col = i === steps ? ex : rint(x + i * (dx / steps)), row = i === steps ? ey : rint(y + i * (dy / steps))
    const t = await tile(name, Math.floor(col / 512), Math.floor(row / 512))
    values.push(t.data[4 * ((row % 512) * t.w + (col % 512))])
  }
  return json({line, length_nm: length, step_nm: length / steps,
    method: 'Nearest native pixel at uniform distances along line, inclusive', values})
}
