import {$, api, el, icon, metadata, notify, panel, tones, upload} from './ui.js'
import {Viewer, viewport, tileUrl} from './viewer.js'
import {Workbench, results, button, selection, describe} from './workbench.js'
import {inspectNative} from './native.js'
import {profiles} from './profiles.js'
import {prediction} from './prediction.js'

const params = new URLSearchParams(location.search)
const client = localStorage.nomadBrowser ||= crypto.randomUUID()
const mobile = matchMedia('(max-width:900px)')
let key, manifest, records, fields, planes, state, base, revision, draftKey
let viewers = [], undo = [], drawing = false, single = false, dirty = false
let draftTimer, stamp = 0, saving = false
const active = () => viewers.find(v => v.record.name === state.active)
const names = () => state.environment === 'serial' ? [state.plane] : state.pair
const pitch = r => r.pitch.map(n => +n.toFixed(4)).filter((v,i,a) => !i || v !== a[0]).join(' × ')+' nm/px'
const url = path => '/api/'+key+path
const snapshot = () => api(url('?client='+client))
const pressed = (node, value) => node.setAttribute('aria-pressed',String(value))

let bench, job = {}, latest = {}, poll, cleanup, runs = []
const result = () => results(job)
const current = () => state.environment
const context = () => ({key, job, state, records, changed, navigate, commission, planes, fields,
                         viewers, bench, latest, selectObject, showRun, client})

function initial() {
  return {version:3, pair:[], plane:null, active:null, views:{}, overlay:false, notes:'',
          environment:'collection'}
}

function status(text) {
  $('status').textContent = text || (revision ? 'Saved · r'+revision : 'Unsaved preview')
  $('export').disabled = !revision || dirty
  $('notes').title = state.notes ? 'Edit notes' : 'Add notes'
}

function changed() {
  updateURL()
  dirty = true
  stamp = Math.max(Date.now(), stamp+1)
  const payload = {base, state:structuredClone(state), client, stamp}
  localStorage.setItem(draftKey, JSON.stringify(payload))
  status('Local draft')
  clearTimeout(draftTimer)
  draftTimer = setTimeout(async () => {
    try {
      const result = await api(url('/draft'),payload)
      if (result.stamp === stamp && dirty) status('Draft backed up')
    } catch (error) {
      if (dirty) status('Local draft only')
    }
  },450)
  controls()
}

async function save() {
  if (saving) return
  saving = true
  clearTimeout(draftTimer)
  const submitted = stamp = Math.max(Date.now(),stamp+1)
  const pendingKey = draftKey+'.pending'
  const old = JSON.parse(localStorage.getItem(pendingKey))
  const payload = {state,client,base,stamp,token:crypto.randomUUID()}
  if (old && old.base === base && JSON.stringify(old.state) === JSON.stringify(state)) payload.token = old.token
  localStorage.setItem(pendingKey,JSON.stringify(payload))
  status('Saving…')
  try {
    const response = await api(url('/save'), payload)
    base = revision = response.revision
    localStorage.removeItem(pendingKey)
    updateURL()
    if (submitted === stamp) {
      dirty = false
      localStorage.removeItem(draftKey)
      localStorage.setItem(draftKey+'.saved',String(revision))
      status()
    } else changed()
  } catch (error) {
    status('Save failed')
    if (error.message.includes('newer revision')) {
      const body = panel('Revision conflict')
      el('p','Another client saved a newer version. Your edits are still here.',body)
      el('button','Review saved versions',body).onclick = historyPanel
      const latest = await snapshot()
      el('button','Save both · append after r'+latest.base,body).onclick = () => {
        base = latest.base
        $('panel').close()
        save()
      }
    } else notify(error.message)
  } finally { saving = false }
}

async function historyPanel() {
  const body = panel('Revision history')
  const data = await snapshot()
  if (!data.history.length) el('p','Save a revision to revisit exact fields, profiles and display settings.',body)
  for (const item of data.history) {
    const row = el('details','',body)
    el('summary','r'+item.revision+' · '+new Date(item.created).toLocaleString(),row)
    if (item.authored) el('p',item.authored,row)
    const link = el('a','Open saved view',row)
    link.href = '/?collection='+key+'&revision='+item.revision
    el('button','Export JSON',row).onclick = () => location.assign(url('/revision/'+item.revision+'?export'))
    row.open = item === data.history[0]
  }
}

function controls() {
  const selected = active()
  if (!selected) return
  for (const viewer of viewers) {
    viewer.canvas.closest('.pane').classList.toggle('active',viewer === selected)
    viewer.canvas.classList.toggle('draw',Boolean(drawing))
    viewer.canvas.classList.toggle('region',drawing==='roi')
    viewer.raw = state.raw
    viewer.hidePixels = !state.raw && state.layers?.pixels === false
    viewer.overlay = state.overlay && !state.raw
    viewer.canvas.closest('.pane').querySelector('footer span').textContent =
      viewer.record.width+' × '+viewer.record.height+' px'+
      (viewer.raw ? ' · Raw' : viewer.overlay && viewer.record.drawing ? ' · Drawing' :
        viewer.view.contrast !== 1 || viewer.view.brightness !== 1 ? ' · Adjusted' : '')
    viewer.invalidate()
  }
  for (const button of $('tabs').children) pressed(button, button.dataset.name === state.active)
  for (const button of $('layouts').children) pressed(button, single === (button.dataset.mode === 'single'))
  pressed($('pan'), !drawing)
  pressed($('line'),drawing==='line')
  pressed($('roi'),drawing==='roi')
  $('dropRegion').disabled=!selected.view.region
  pressed($('raw'),Boolean(state.raw))
  pressed($('drawing'),state.overlay && !state.raw)
  $('drawing').disabled = !names().some(name => records[name].drawing)
  $('zoom').textContent = +(selected.view.zoom*devicePixelRatio*100).toFixed(1)+'%'
  $('undo').disabled = !undo.length
  $('clear').disabled = !selected.view.line
  $('instruction').textContent = drawing==='roi' ? 'Drag a rectangle or move a corner' : drawing ? 'Drag a line or move an endpoint' : 'Drag to pan · Scroll to zoom'
}

function refreshProfiles() {
  profiles(key,viewers)
}

function setLine(name, line, remember = true, property='line') {
  const view = state.views[name]
  if (remember) undo.push({name,property,line:view[property]})
  if (line) view[property] = line
  else delete view[property]
  changed()
  refreshProfiles()
}

function activate(name) {
  if (state.active === name) return
  state.active = name
  if (state.interval && !result().targets.some(t=>t.id===state.interval && t.field===name)) state.interval=null
  if (single || mobile.matches) layout()
  else {
    cleanup?.()
    cleanup=inspectNative(context())
    $('object').textContent=name
  }
  changed()
}

function choose(old, name) {
  if (planes.includes(name)) {
    const prior = state.views[state.plane]
    const source = result().sources.find(r => r.id === state.patch)
    const face = id => source?.faces.find(f => f.name === id)
    if (prior && (!state.views[name] || state.track)) {
      const {x,y,zoom,contrast,brightness,initialized} = prior
      const from = face(state.plane), to = face(name)
      const view = state.views[name] ||= {}
      Object.assign(view,{x,y,zoom,contrast,brightness,initialized})
      if (from && to && state.track) {
        view.x = Math.max(0,Math.min(records[name].width,x+from.shift[0]-to.shift[0]))
        view.y = Math.max(0,Math.min(records[name].height,y+from.shift[1]-to.shift[1]))
      }
    }
    state.plane = name
  } else {
    const index = state.pair.indexOf(old)
    const other = state.pair.indexOf(name)
    if (other >= 0) state.pair[other] = old
    state.pair[index] = name
  }
  state.active = name
  if (!planes.includes(name)) state.interval = null
  layout()
  changed()
}

function expand(name) {
  state.active = name
  single = !single
  layout()
  changed()
}

function pane(name, index) {
  const r = records[name]
  const serial = r.kind === 'SBF-SEM'
  const tone = tones[serial ? 2 : index]
  const tab = el('button', r.kind+' '+name, $('tabs'))
  tab.dataset.name = name
  tab.onclick = () => activate(name)
  const node = el('article','',$('viewers'))
  node.className = 'pane'
  node.style.setProperty('--tone',tone)
  node.hidden = (single || mobile.matches) && state.active !== name
  const header = el('div','',node)
  header.className = 'row'
  el('strong',r.kind,header)
  const select = el('select','',header)
  select.setAttribute('aria-label',serial ? 'Serial plane' : 'Field '+(index+1))
  for (const option of serial ? planes : fields) select.add(new Option(option,option))
  select.value = name
  select.onchange = () => choose(name,select.value)
  el('span',pitch(r),header)
  const full = el('button','',header)
  full.title = single ? 'Return to comparison' : 'Expand field'
  icon(full,'expand')
  full.onclick = () => expand(name)
  const stage = el('div','',node)
  stage.className = 'stage'
  const canvas = el('canvas','',stage)
  canvas.setAttribute('aria-label',r.kind+' '+name+' native image')
  el('span','',stage).className = 'warn'
  const footer = el('footer','',node)
  el('span',r.width+' × '+r.height+' px', footer)
  const position = el('span',serial ? 'Independent stack' : 'Acquired', footer)
  const view = state.views[name] ||= viewport(r)
  const viewer = new Viewer(canvas,key,r,view,tone,{
    step:serial ? step : null, activate:() => activate(name), expand:() => expand(name), changed,
    coordinate:(x,y) => position.textContent = x>=0 && y>=0 && x<r.width && y<r.height ? `x ${x}  y ${y}` : 'Outside',
    profile:(line,property) => setLine(name,line,true,property)
  })
  canvas.onpointerleave = () => position.textContent = serial ? 'Independent stack' : 'Acquired'
  header.onclick = event => {
    if (!event.target.closest('button,select')) activate(name)
  }
  return viewer
}

function updateURL() {
  const q = new URLSearchParams({collection:key})
  if (state.batch) q.set('batch',state.batch)
  const mode = current()
  if (mode !== 'collection') q.set('view',mode)
  if (mode === 'prediction') {
    for (const prop of ['study','site']) if (state[prop]) q.set(prop,state[prop])
  } else if (mode === 'virtual') {
    if (state.cut?.trial) q.set('trial',state.cut.trial)
    else if (state.cut?.source) q.set('source',state.cut.source)
    else if (state.cut?.target) q.set('target',state.cut.target)
  } else if (mode !== 'collection' && state.active) {
    q.set('field',state.active)
    const id = mode === 'serial' ? state.patch : state.interval
    if (id) q.set('observation',id)
  }
  history.replaceState({},'', '/?'+q)
}

function navigate(mode, name, id) {
  if (name && !records[name]) return unavailable('Acquisition unavailable')
  if (mode === 'serial' && name) {
    state.plane = name
    if (id) state.patch = id
  }
  if (mode === 'tem' && name) {
    state.pair = [name]
    state.interval = id || null
  }
  const last=current()
  if (last==='serial' || last==='tem') {
    const saved=state.display ||= {}
    saved[last]={layers:state.layers,overlay:state.overlay,raw:state.raw,single}
  }
  if ((mode==='serial' || mode==='tem') && last!==mode) {
    const settings=state.display?.[mode]
    state.layers=settings?.layers
    state.overlay=settings?.overlay || false
    state.raw=settings?.raw || false
    single=settings?.single || false
    drawing=false
  }
  state.environment = mode
  state.active = mode === 'serial' ? state.plane : mode === 'tem' ? state.pair[0] || null : null
  if (id && name) centreObject(id,name)
  layout()
  changed()
}

function centreObject(id,name) {
  const obj = [...result().sources,...result().targets].find(r => r.id === id)
  const frame = obj?.faces?.find(f => f.name === name)?.frame || obj?.frame
  if (!frame) return
  const r = records[name]
  const view = state.views[name] ||= viewport(r)
  Object.assign(view,{x:frame[0][2]+.5,y:frame[1][2]+.5,zoom:Math.min(32,r.pitch[0]*.55),initialized:true})
}

function selectObject(obj, face) {
  if (obj.faces) navigate('serial',face || obj.faces.find(f => f.z === 0)?.name, obj.id)
  else navigate('tem',obj.field,obj.id)
}

function unavailable(message) {
  state.environment = 'collection'
  state.active = null
  layout()
  const notice = el('div',message+' · ', $('library'))
  notice.className = 'error'
  button(notice,'Back to collection',() => {
    state.cut = null
    state.interval = state.patch = null
    navigate('collection')
  })
  $('library').prepend(notice)
}

function showLibrary(mode) {
  const body = $('library')
  body.replaceChildren()
  const {targets,sources,summaries} = result()
  if (mode === 'collection' && job.id) {
    const row = el('div','',body)
    row.className = 'row'
    if (job.state==='completed' && fields.length) {
      button(row,'Predict hidden intervals',()=>navigate('prediction')).className='primary'
    }
    el('h2','Whole-profile matches',row)
    el('span',targets.length+' intervals · '+sources.length+' patches · '+summaries.length+' searches',row)
    button(row,'Run details',showRun)
    if (job.state==='completed' && targets.length) button(row,'Profile groups',discovery)
    if (latest.id && latest.id !== job.id) button(row,'Open latest run',()=>switchRun(latest.id))
    if (summaries.length) {
      const tray = el('div','',body)
      tray.className = 'results'
      const kinds = [...new Set(summaries.map(s=>s.kind))]
      const filter=selection(row,'Interval type',kinds.map(id=>({id,name:id==='gap'?'Gaps':'Widths'})),state.filter,'All intervals')
      filter.onchange=()=>{
        state.filter=filter.value
        state.offset=0
        showLibrary(mode)
        changed()
      }
      for(const [direction,label] of [[-1,'left'],[1,'right']]) {
        const arrow=button(row,'',()=>tray.scrollBy({left:direction*tray.clientWidth*.8,behavior:'smooth'}))
        arrow.title=direction<0?'Previous intervals':'Next intervals'
        icon(arrow,label)
      }
      tray.onscrollend=()=>{state.offset=tray.scrollLeft;changed()}
      const ordered = result().review_order?.map(id=>summaries.find(s=>s.search===id)) || summaries
      for (const s of ordered) {
        if(state.filter && kinds.includes(state.filter) && state.filter!==s.kind)continue
        const item = button(tray,s.name,()=>bench.selectTarget(s.target))
        item.title = s.search
        el('small',s.eligible+' eligible'+(s.positions?' · review '+s.positions.TEM+' → '+s.positions.refined:''),item)
      }
      tray.scrollLeft=state.offset || 0
    }
    if (job.state === 'failed') el('p',job.stage,body).className = 'error'
    if (job.state === 'completed' && !summaries.length) el('p','No comparisons · Inspect exclusions in Run details.',body)
  }
  for (const kind of new Set(manifest.records.map(r=>r.kind))) {
    const group = kind === 'SBF-SEM' ? 'serial' : 'tem'
    if (mode !== 'collection' && mode !== group) continue
    const items = manifest.records.filter(r=>r.kind===kind)
    el('h2',kind+'  ·  '+items.length,body)
    const grid = el('div','',body)
    grid.className = 'gallery'
    for (const r of items) {
      const cell = button(grid,'',()=>navigate(group,r.name))
      const img = el('img','',cell)
      img.src = tileUrl(key,r)
      img.alt = r.source
      img.loading = 'lazy'
      el('strong',r.name,cell)
      el('span',pitch(r),cell)
      const linked = group === 'serial' ? sources.filter(s=>s.faces.some(f=>f.name===r.name && f.supported)) :
        targets.filter(t=>t.field===r.name)
      el('small',r.source,cell)
      if (linked.length) el('small',linked.length+(group==='serial'?(linked.length===1?' tracked patch':' tracked patches'):(linked.length===1?' interval':' intervals')),cell)
      if (state.views[r.name]?.line) el('small','Saved profile',cell)
    }
  }
  if (!body.children.length) el('p','No acquisitions in this modality.',body)
}

function layout() {
  cleanup?.()
  cleanup = null
  viewers.forEach(v => v.destroy())
  viewers = []
  bench.detach()
  bench.ctx = context()
  const mode = current()
  for (const b of $('modes').children) pressed(b,b.id === mode)
  $('object').textContent = state.active || ''
  $('library').hidden = mode === 'virtual' || mode === 'prediction' || !!state.active
  $('conditional').hidden = mode !== 'prediction'
  if (mode!=='prediction') $('conditional').replaceChildren()
  $('nativeView').hidden = !state.active
  $('bench').hidden = mode !== 'virtual'
  if (mode === 'prediction') {
    cleanup = prediction(context())
    return
  }
  if (mode === 'virtual') return bench.open(context())
  if (!state.active) return showLibrary(mode)
  $('tabs').replaceChildren()
  $('viewers').replaceChildren()
  $('viewers').classList.toggle('single',single || names().length === 1)
  viewers = names().map(pane)
  for (const viewer of viewers) {
    const {view, canvas, record} = viewer
    if (!canvas.clientWidth || view.initialized) continue
    viewer.fit(true)
    view.initialized = true
  }
  state.single = single
  $('series').hidden = current() !== 'serial'
  $('layouts').hidden = names().length === 1
  $('strip').replaceChildren()
  if (current() === 'serial') {
    for (const name of planes) {
      const btn = el('button','',$('strip'))
      const img = el('img','',btn)
      img.alt = ''
      img.src = tileUrl(key, records[name])
      el('span',name,btn)
      btn.setAttribute('aria-current',String(name === state.plane))
      btn.onclick = () => choose(state.plane,name)
    }
    const i = planes.indexOf(state.plane)
    const thumbnail = $('strip').children[i]
    $('strip').scrollLeft = thumbnail.offsetLeft - $('strip').offsetLeft - $('strip').clientWidth/2 + thumbnail.clientWidth/2
    $('prev').disabled = i === 0
    $('next').disabled = i === planes.length-1
    $('serialCount').textContent = (i+1)+' of '+planes.length
    $('spacing').textContent = 'Raw planes · '+pitch(records[state.plane])
    $('depth').textContent = manifest.step_nm ? 'Depth '+(i*manifest.step_nm)+' nm from first · supplied' : 'Z step unverified'
  }
  $('relation').hidden = current() === 'serial'
  $('calibration').textContent = current() === 'serial' ? 'Wheel to step · Ctrl + wheel to zoom' :
    repeat() ? 'Repeat translation available' : pitch(records[state.active])
  cleanup = inspectNative(context())
  controls()
  refreshProfiles()
}

function repeat() {
  return manifest.repeats.find(t => state.pair.includes(t.source) && state.pair.includes(t.target))
}

function validation() {
  const body = panel('Technical validation')
  el('h3',manifest.title,body)
  el('p',fields.length+' fields · '+planes.length+' serial planes · Native arrays stored by SHA-256',body)
  const verify = el('button','Verify stored pixels',body)
  verify.className = 'primary'
  const result = el('p','',body)
  verify.onclick = async () => {
    verify.disabled = true
    result.textContent = 'Checking native hashes and display dimensions…'
    try {
      const data = await api(url('/verify'),{})
      result.textContent = data.count+' acquisitions passed native hash and pyramid dimension checks.'
    } catch (error) {
      result.className = 'error'
      result.textContent = error.message
    } finally { verify.disabled = false }
  }
  if (planes.length) el('p',manifest.depth_note+' · Serial planes shown in file order, without drift correction.',body)
  if (manifest.origin.startsWith('https:')) {
    const link = el('a','NOMAD release',body)
    link.href = manifest.origin+'README.md'
    link.target = '_blank'
  }
  el('p','Profile distances use pixel centres and both axis pitches. Samples use nearest native pixels. A sampling line measures its own span. Anatomical edges require independent review.',body)
  el('p','Drawings are separate reference layers. Display settings affect the preview only. 16-bit previews show the high byte.',body)
  for (const name of new Set([state.active,...Object.keys(records)].filter(Boolean))) {
    const r = records[name]
    const row = el('details','',body)
    row.open = name === state.active
    el('summary',r.kind+' '+name+' · '+pitch(r),row)
    metadata(row,{'Source':r.source,'Frame':r.frame || 'NeXus event1','Native':r.width+' × '+r.height+' · '+r.bits+' bit',
      'Calibration':r.calibration,'X, Y nm/px':r.pitch.join(', '),'File SHA-256':r.file_sha256,
      'Array SHA-256':r.array.split('-')[0], 'Drawing':r.drawing_source || 'Unavailable',
      'Line x,y → x,y':state.views[name]?.line?.join(', ') || 'None'})
  }
}

function relationship() {
  const body = panel('View correspondence')
  const match = repeat()
  if (match) {
    const from = records[match.source], to = records[match.target]
    const view = state.views[from.name]
    const x = view.x + match.add_col_px, y = view.y + match.add_row_px
    const inside = x >= 0 && x < to.width && y >= 0 && y < to.height
    el('p',from.name+' → '+to.name+' · Fixed repeat translation from the NOMAD manifest. Use for navigation.',body)
    metadata(body,{'Source centre':[view.x,view.y].map(Math.round).join(', '),
      'Offset x, y':[match.add_col_px,match.add_row_px].join(', '),
      'Target centre':inside ? [x,y].map(Math.round).join(', ') : 'Outside overlap'})
    if (inside) el('button','Open corresponding centre',body).onclick = () => {
      Object.assign(state.views[to.name],{x,y,zoom:view.zoom,initialized:true})
      state.active = to.name
      layout()
      changed()
      $('panel').close()
    }
  } else {
    el('p','The displayed views have independent native coordinates. A missing registration prevents linked navigation.',body)
  }
  const other = selection(body,'Compare field',fields.filter(n => n !== state.active && records[n].kind===records[state.active].kind).map(id => ({id,name:id+' · '+pitch(records[id])})),null,'Choose an acquisition')
  other.onchange = () => {
    if (!other.value) return
    state.pair = [state.active, other.value]
    single = false
    layout()
    changed()
    $('panel').close()
  }
  if (manifest.repeats.length) {
    el('h3','Open a same-scale repeat',body)
    for (const t of manifest.repeats) {
      el('button',t.source+' ↔ '+t.target,body).onclick = () => {
        state.pair = [t.source,t.target]
        state.active = t.source
        layout()
        changed()
        $('panel').close()
      }
    }
  }
  el('p','Serial neighbours show different planes. A shared sample label cannot establish a TEM–SEM location.',body)
  el('button','Inspect calibration and sources',body).onclick = validation
}

function display() {
  const viewer = active()
  const body = panel('Display · '+viewer.record.name)
  const inputs = []
  for (const property of ['brightness','contrast']) {
    const label = el('label',property[0].toUpperCase()+property.slice(1)+' ',body)
    const value = el('output','',label)
    const input = el('input','',label)
    Object.assign(input,{type:'range',min:25,max:property === 'contrast'?400:300,value:viewer.view[property]*100})
    value.textContent = input.value+'%'
    input.oninput = () => {
      value.textContent = input.value+'%'
      state.raw = false
      viewer.view[property] = input.value/100
      changed()
    }
    inputs.push(input)
  }
  el('button','Reset display',body).onclick = () => inputs.forEach(input => {
    input.value = 100
    input.oninput()
  })
  el('p','Raw pixels and profiles stay at native intensity.',body)
}

function step(delta) {
  if (current() !== 'serial' || !state.plane) return
  const name = planes[planes.indexOf(state.plane)+delta]
  if (name) choose(state.plane,name)
}

$('prev').onclick = () => step(-1)
$('next').onclick = () => step(1)
$('validate').onclick = validation
$('relation').onclick = relationship
$('history').onclick = historyPanel
$('import').onclick = $('start').onclick = upload
$('display').onclick = display
$('notes').onclick = () => {
  const body = panel('Notes')
  if (state.authored) el('p',state.authored,body)
  const area = el('textarea','',body)
  Object.assign(area,{value:state.notes,rows:9,maxLength:4000,placeholder:'Record observations and unresolved questions'})
  area.oninput = () => { state.notes = area.value; changed() }
  area.focus()
  el('p','Notes are included in the next saved revision.',body)
}
$('save').onclick = save
$('export').onclick = () => location.assign(url('/revision/'+revision+'?export'))
$('raw').onclick = () => {
  state.raw = !state.raw
  if (state.raw) drawing = false
  changed()
}
$('drawing').onclick = () => {
  state.overlay = state.raw || !state.overlay
  state.raw = false
  changed()
  if (state.overlay) notify('Reference drawings · '+names().filter(n => records[n].drawing).join(', '))
}
$('fit').onclick = () => { active().fit(); changed() }
$('native').onclick = () => active().zoom(1/devicePixelRatio)
$('in').onclick = () => active().zoom(active().view.zoom*1.4)
$('out').onclick = () => active().zoom(active().view.zoom/1.4)
$('pan').onclick = () => { drawing = false; controls() }
for (const tool of ['line','roi']) $(tool).onclick = () => {
  drawing = tool
  if (state.raw) $('raw').click()
  controls()
}
$('dropRegion').onclick = () => setLine(state.active,null,true,'region')
$('clear').onclick = () => setLine(state.active,null)
$('undo').onclick = () => {
  const item = undo.pop()
  setLine(item.name,item.line,false,item.property)

}
for (const button of $('layouts').children) button.onclick = () => {
  single = button.dataset.mode === 'single'
  layout()
  changed()
}
mobile.onchange = () => { if (viewers.length) layout() }
window.addEventListener('keydown', event => {
  if (!state || !viewers.length || $('panel').open || event.ctrlKey || event.metaKey || event.altKey ||
      event.target.matches('input,textarea,select')) return
  const id = {ArrowLeft:'prev',ArrowRight:'next',v:'pan',b:'roi',l:'line',d:'drawing',r:'raw',f:'fit','+':'in','-':'out'}[event.key]
  if (id) { event.preventDefault(); $(id).click() }
})

const jobURL = id => url('/join'+(id ? '?batch='+encodeURIComponent(id) : ''))
const busy = j => ['queued','running','pausing','paused'].includes(j.state)
function progress() {
  clearTimeout(poll)
  $('execution').textContent = latest.id ? latest.state+' · '+latest.stage : 'Run history'
  $('execution').title = $('execution').textContent
  $('commission').disabled = busy(latest)
  if (busy(latest)) poll = setTimeout(refresh,2200)
}

async function refresh() {
  try {
    const data = await api(jobURL())
    latest = data
    if (!job.id || job.id === data.id) {
      job = data
      if (!$('library').hidden) {
        const y = window.scrollY
        showLibrary(current())
        window.scrollTo(0,y)
      }
      if (current() === 'virtual') bench.progress(job)
    }
    progress()
    if ($('panel').open && $('runEvents')) showRun()
  } catch (e) {
    $('execution').textContent = e.message
    poll = setTimeout(refresh,5000)
  }
}

async function switchRun(id) {
  job = await api(jobURL(id))
  Object.assign(state,{batch:job.id,cut:null,interval:null,patch:null,pins:{},study:null,site:null})
  $('panel').close()
  navigate('collection')
  await refresh()
}

async function commission(options={}) {
  const body = panel(options.parent ? 'Recompute morphology' : 'Run morphology analysis')
  if (options.edit) describe(body,'Contour revision',options.edit,true)
  el('p',manifest.title+' · '+fields.length+' fields · '+planes.length+' serial sections',body)
  const offline = el('label','Deterministic search only',body)
  const check = el('input','',offline)
  check.type='checkbox'
  const command = crypto.randomUUID()
  const error = el('p','',body)
  const submit = button(body,options.parent ? 'Create revised run' : 'Run search',async()=>{
    submit.disabled = true
    try {
      const data = await api(url('/join/submit'),{command,...options,...(check.checked?{agent:'offline'}:{})})
      latest = await api(jobURL(data.id))
      $('panel').close()
      if (current()==='collection' || !job.id) {
        job = latest
        state.batch = job.id
        state.study=state.site=null
        changed()
        layout()
      }
      progress()
    } catch(e) { error.textContent=e.message; submit.disabled=false }
  })
  submit.className = 'primary'
}

async function discovery() {
  const body=panel('Profile groups')
  const data=await api(url('/join/discovery/'+job.id))
  el('p',data.profiles+' widths · '+data.denominator+' pairs · '+data.groups.length+' groups',body)
  el('p',data.method,body)
  for (const [title,items] of [['Groups',data.groups],['Counterexamples',data.counterexamples]]) {
    if (!items.length) continue
    el('h3',title,body)
    for (const item of items) {
      const line=el('div','',body)
      el('span','Δ '+Number(item.residual_nm.toFixed(2))+' nm · excursion Δ '+item.divergence_nm+' nm',line)
      item.trials.forEach((id,i)=>{
        const target=result().targets.find(t=>t.id===item.targets[i])
        const source=result().sources.find(t=>t.id===item.sources[i])
        button(line,target.name+' / '+source.name,()=>{ $('panel').close();bench.selectTrial(id) })
      })
    }
  }
}

async function showRun() {
  const body = panel('Run history')
  const events = el('div','',body)
  events.id = 'runEvents'
  try {
    runs = await api(url('/join/runs'))
    if (!runs.length) el('p','No runs yet.',events)
    for (const run of runs) {
      const row = el('div','',events)
      el('p',new Date(run.created*1000).toLocaleString()+' · '+run.state+' · '+run.stage,row)
      button(row,'Open '+run.id.slice(0,8),()=>switchRun(run.id))
      const actions = {running:['pause','cancel'],paused:['resume','cancel'],queued:['cancel'],failed:['resume']}
      for (const action of actions[run.state] || []) button(row,action,async()=>{
        await api(url('/join/control'),{batch:run.id,action})
        await refresh()
      })
      el('a','Export ZIP',row).href=url('/join/export/'+run.id)
    }
    if (job.id) {
      describe(events,'Protocol · '+job.id,job.plan)
      for (const [name,label] of Object.entries({failures:'Exclusions',review:'Review order',simulation:'Simulation',usage:'Resources',groups:'Groups'})) {
        if (result()[name]) describe(events,label,result()[name])
      }
    }
  } catch(e) { el('p',e.message,events) }
}

async function upgrade(collection) {
  for (const suffix of ['','.pending']) {
    const old = 'nomad.draft.'+collection+suffix
    if (!localStorage.getItem(old)) continue
    let data
    try { data = JSON.parse(localStorage.getItem(old)) }
    catch { data = {unreadable:localStorage.getItem(old)} }
    const {state:clean} = await api('/api/'+collection+'/upgrade',data)
    const next = 'microscopy.v3.'+collection
    if (clean && !localStorage.getItem(next)) {
      const {stamp,base,client}=data
      localStorage.setItem(next,JSON.stringify({stamp,base,client,state:clean}))
    }
    localStorage.removeItem(old)
  }
}

async function open() {
  const collections = await api('/api/collections')
  $('empty').hidden = !!collections.length
  $('history').disabled = $('validate').disabled = !collections.length
  localStorage.removeItem('nomadCollection')
  if (!collections.length) {
    if (params.has('collection')) notify('Collection unavailable')
    return
  }
  for (const c of collections) $('collections').add(new Option(c.title,c.id))
  $('collections').onchange = () => location.assign('/?collection='+$('collections').value)
  key = params.get('collection') || localStorage.microscopyProject || collections[0].id
  if (!collections.some(c => c.id === key)) {
    $('collections').selectedIndex = -1
    localStorage.removeItem('microscopyProject')
    throw Error('Collection unavailable. Choose another collection.')
  }
  localStorage.microscopyProject = key
  $('collections').value = key
  for (const c of collections) await upgrade(c.id)
  const data = await snapshot()
  manifest = data.manifest
  records = Object.fromEntries(manifest.records.map(r => [r.name,r]))
  planes = manifest.records.filter(r => r.kind === 'SBF-SEM').map(r => r.name)
  fields = manifest.records.filter(r => r.kind !== 'SBF-SEM').map(r => r.name)
  base = data.base
  draftKey = 'microscopy.v3.'+key
  const local = JSON.parse(localStorage.getItem(draftKey))
  const draft = local?.state?.version===3 && (!data.draft || local.stamp >= data.draft.stamp) ? local : data.draft
  state = initial()
  bench = new Workbench()
  document.querySelector('main').hidden = false
  for (const b of $('modes').children) b.onclick = () => navigate(b.id)
  $('commission').onclick = () => commission()
  $('execution').onclick = showRun
  try {
    if (params.has('revision')) {
      revision = Number(params.get('revision'))
      state = (await api(url('/revision/'+revision))).state
    } else if (draft) {
      state = draft.state
      base = draft.base
      stamp = draft.stamp
      dirty = true
    }
    else if (localStorage.getItem(draftKey+'.saved')) {
      revision=Number(localStorage.getItem(draftKey+'.saved'))
      state=(await api(url('/revision/'+revision))).state
    }
    if (state.version !== 3) throw Error('Obsolete view')
    single = Boolean(state.single)
    latest = await api(jobURL())
    const batch = params.get('batch') || state.batch
    if (batch && batch!==state.batch) {
      state.cut=null
      state.study=state.site=null
      state.pins={}
      state.patch=state.interval=null
    }
    job = !batch || latest.id === batch ? latest : await api(jobURL(batch))
    state.batch = job.id
    progress()
    const mode = params.get('view')
    if (mode && !['virtual','tem','serial','prediction'].includes(mode)) throw Error('Unknown view')
    if (mode==='prediction') {
      if (params.has('study')) {
        state.study=params.get('study')
        state.site=params.get('site')
      }
      return navigate(mode)
    }
    if (mode === 'virtual' || params.has('trial') || params.has('source') || params.has('target')) {
      state.environment = 'virtual'
      state.active = null
      for (const prop of ['trial','source','target']) if (params.has(prop)) {
        const id = params.get(prop)
        if (state.cut?.[prop] !== id) state.cut = {[prop]:id}
        break
      }
    } else if (params.has('field')) {
      const name = params.get('field'), id = params.get('observation')
      if (!records[name] || (id && ![...result().sources,...result().targets].some(o=>o.id===id &&
        (o.field===name || o.faces?.some(f=>f.name===name))))) throw Error('Source unavailable')
      if (state.active !== name || (id && ![state.patch,state.interval].includes(id))) {
        return navigate(planes.includes(name)?'serial':'tem',name,id)
      }
    } else if (mode) return navigate(mode)
    else if (params.has('batch') && !params.has('revision')) {
      state.environment='collection'
      state.active=null
    }
    if (state.active && !records[state.active]) throw Error('Acquisition unavailable')
    layout()
    status(dirty ? 'Draft restored' : '')
  } catch(e) {
    job = latest
    state = initial()
    progress()
    unavailable(e.message)
  }
}
open().catch(error => {
  $('message').hidden = false
  $('message').textContent = error.message
})
