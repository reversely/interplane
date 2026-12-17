import {geometry} from './geometry.js'
import {viewer,chart,pixels} from './native.js'
const $=id=>document.getElementById(id)
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
let toast,cat,run,ui,selected=0,following,busy=false,latest=0,operator=localStorage.operator||'Researcher'
const initial={tab:'source',tool:'region',zoom:1,drawing:false,mask:false,trace:true,align:false,alternate:true,
 view:null,face:null,roi:null,station:null,pose:null,rotation:[-.58,.52]}
const s=structuredClone(initial)
function notice(msg){$('alert').hidden=false;$('alert').textContent=msg;clearTimeout(toast);toast=setTimeout(()=>$('alert').hidden=true,5000)}
async function api(path,body){
 const r=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-Interplane':'1'},body:JSON.stringify(body)}:{})
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||'Could not load '+path)
 return r.json()
}
const modal=$('dialog')
function show(title,body,button,submit,extra=''){
 $('body').scrollTop=0
 $('dialogTitle').textContent=title;$('body').innerHTML=body;$('error').textContent=''
 $('actions').innerHTML=extra+(button?'<button type="submit" class="primary">'+esc(button)+'</button>':'')
 $('form').onsubmit=async e=>{e.preventDefault();if(!submit||busy)return
  try{if(await submit()!==false)modal.close()}catch(e){$('error').textContent=e.message}}
 if(!modal.open)modal.showModal()
}
$('close').onclick=()=>modal.close()
function edits(){
 return selected?run.events[selected-1].edits:run?.plan.edits||{}
}
function trace(face){
 const e=edits()
 return cat.traces[cat.faces.indexOf(face)].map((p,i)=>e[face+'/'+i]||p)
}
const shifts=()=>cat.registration?.shifts[s.pose?.registration]||cat.faces.map(()=>[0,0])
const storageKey=()=> 'workspace:'+(run?.plan.id||'draft')
function storeView(){
 if(!following&&!selected)sessionStorage[storageKey()]=JSON.stringify(s)
}
function center(key){
 const [,,w,h]=cat.fields[key].crop
 return [w/2,h/2,1]
}
function chooseField(key){
 const serial=cat.faces.includes(key)
 s.tab=serial?'serial':'source'
 s[serial?'face':'view']=key
 s.tool='region';s.roi=null
 ;[s.cx,s.cy,s.zoom]=center(key)
 render()
}
function render(){
 const source=s.tab==='source',serial=s.tab==='serial'
 const field=serial?s.face:s.view, pick=(source||serial)&&!field
 $('demo').hidden=!!run
 $('investigate').hidden=!source&&!serial
 $('gallery').hidden=!pick
 if(pick){
  const fields=serial?cat.faces:cat.tem
  $('gallery').innerHTML='<h2>Choose a '+(serial?'serial face':'TEM field')+'</h2><div>'+fields.map(k=>'<button data-field="'+esc(k)+'"><img src="/api/image/'+encodeURIComponent(k)+'" alt=""><b>'+esc(cat.fields[k].field)+'</b> · '+cat.fields[k].pitch.toFixed(2)+' nm/px</button>').join('')+'</div>'
  for(const el of $('gallery').querySelectorAll('button'))el.onclick=()=>chooseField(el.dataset.field)
 }
 $('native').hidden=pick||(!source&&!serial);$('sourcePanel').hidden=pick||!source||!s.roi||s.roi.view!==field;$('tracePanel').hidden=pick||!serial||!s.pose
 $('measure').disabled=!run||!s.roi
 $('ask').disabled=!s.roi||s.roi.view!==field
 $('lab').hidden=source||serial
 for(const el of document.querySelectorAll('[data-tab]'))el.classList.toggle('on',el.dataset.tab===s.tab)
 if(!$('native').hidden)ui.controls()
 if(!run)display()
 workspace()
 storeView()
}
function tab(t){
 if(!s.pose&&['volume','compare'].includes(t)){question(false,t);return}
 if(s.tab==='source'&&s.view)s.sourceView=[s.cx,s.cy,s.zoom]
 if(s.tab==='serial'&&s.face)s.serialView=[s.cx,s.cy,s.zoom,s.face]
 if(t==='source'&&s.view)[s.cx,s.cy,s.zoom]=s.sourceView||center(s.view)
 if(t==='serial'&&s.face)[s.cx,s.cy,s.zoom]=s.serialView?.[3]===s.face?s.serialView:(s.station==null?center(s.face):[...trace(s.face)[s.station],3.5])
 if(['volume','compare'].includes(t)&&s.tab==='serial')s.pose={...s.pose,station:s.station,anchor:s.face}
 s.tab=t;s.tool=t==='serial'&&s.pose?'pan':'region'
 render()
}
for(const el of document.querySelectorAll('[data-tab]'))el.onclick=()=>tab(el.dataset.tab)
$('rail').onclick=()=>{$('layout').classList.toggle('wide')}
$('blind').onclick=async()=>{try{(await import('./blind.js')).openBlind()}catch(e){notice(e.message)}}
function question(ask=false,target='volume',profile=null){
 const a=s.roi
 if(!a||a.view!==(s.tab==='serial'?s.face:s.view)){
  const key=s.tab==='serial'?s.face:s.view
  if(key){s.tool='region';render();notice('Drag a region on '+cat.fields[key].field+' first.')}
  else notice('Choose a field, then drag to mark a region.')
  return
 }
 if(run&&!ask&&JSON.stringify(Object.entries(a).sort())===JSON.stringify(Object.entries(run.plan.selection).sort())){tab(target);return}
 const m=cat.fields[a.view],info=m.crop
 const params=cat.tools.acquire_virtual_tem.input_schema.properties
 const seed=profile?.pose||{}
 const input=(key,title)=>{
  const f=params[key], v=seed[key]??''
  const field=f.enum?'<select required id="set-'+key+'"><option value="">Choose…</option>'+options(f.enum,v)+'</select>':
   '<input required id="set-'+key+'" type="number" min="'+f.minimum+'" max="'+f.maximum+'" value="'+esc(v)+'">'
  return '<label>'+title+field+'</label>'
 }
 show(profile?'Review demo profile':ask?'Ask about selection':'Investigate in 3D',
 '<b>'+esc(m.field)+' · '+a.w+' × '+a.h+' px · '+m.pitch.toFixed(3)+' nm/px · origin ('+(a.x+info[0])+', '+(a.y+info[1])+')</b>'+
 '<label>Research question<textarea id="question" rows="2" required maxlength="500">'+esc(profile?.question||'')+'</textarea></label>'+
 '<p>'+(cat.tem.includes(a.view)?'The serial stack is unpaired. ':'')+'Choose a reference face and click its trace to place the section, or enter a station.</p>'+
 '<div id="setup">'+input('anchor','Reference face')+input('station','Station')+input('registration','Alignment')+
 input('angle','Tilt °')+input('depth','Depth nm')+input('slab','Slab nm')+
 input('spacing','Spacing nm')+input('ribbon','Ribbon nm')+input('renderer','Model')+input('omit','Omit face')+'</div>'+
 '<canvas id="reference" hidden aria-label="Choose a point on the reference trace"></canvas>'+
 '<label>Investigator<input id="name" required maxlength="48" value="'+esc(operator)+'"></label>',
 'Open reconstruction',async()=>{
   const pose=Object.fromEntries(Object.entries(params).map(([k,v])=>[k,v.type==='integer'?$('set-'+k).valueAsNumber:$('set-'+k).value]))
   operator=$('name').value.trim();localStorage.operator=operator
   const objective=$('question').value.trim()
   if(!objective||!operator)throw Error('Enter a question and investigator name.')
   const start={...structuredClone(initial),pose,face:pose.anchor,station:pose.station,view:cat.tem.includes(a.view)?a.view:null,roi:a,tab:target}
   for(const k of ['drawing','mask','trace','alternate','align','cx','cy','zoom','tool'])start[k]=s[k]
   if(start.view)start.sourceView=[s.cx,s.cy,s.zoom]
   else start.serialView=[s.cx,s.cy,s.zoom,a.view]
   await command('create',{objective,selection:a,pose,snapshot:start})
   document.querySelector('main').scrollTop=0
 })
 const canvas=$('reference'),anchor=$('set-anchor'),station=$('set-station')
 function path(){return cat.traces[cat.faces.indexOf(anchor.value)]}
 async function reference(){
  const key=anchor.value
  canvas.hidden=!key
  if(!key)return
  const img=await pixels(key)
  if(key!==anchor.value)return
  canvas.width=img.width;canvas.height=img.height
  const g=canvas.getContext('2d')
  g.drawImage(img,0,0);g.strokeStyle='#62f5ce';g.lineWidth=5;g.beginPath()
  for(const [x,y] of path())g.lineTo(x,y)
  g.stroke()
  const pt=path()[station.valueAsNumber]
  if(pt){g.beginPath();g.arc(...pt,17,0,Math.PI*2);g.fillStyle='#ffc16e';g.fill()}
 }
 anchor.onchange=()=>{station.value='';reference()}
 station.oninput=reference
 canvas.onclick=e=>{
  const scale=Math.min(canvas.clientWidth/canvas.width,canvas.clientHeight/canvas.height)
  const x=(e.offsetX-canvas.clientWidth/2)/scale+canvas.width/2,y=(e.offsetY-canvas.clientHeight/2)/scale+canvas.height/2
  let best=Infinity
  path().forEach(([u,v],i)=>{const d=Math.hypot(u-x,v-y);if(d<best){station.value=i;best=d}})
  reference()
 }
 reference()
}
$('demo').onclick=async()=>{
 try{
  const profile=await (await fetch('/web/demo.json')).json()
  if(!cat.fields[profile.selection.view])throw Error('Demo field unavailable in this collection.')
  chooseField(profile.selection.view);s.roi=profile.selection;render()
  question(false,'volume',profile)
 }catch(e){notice(e.message)}
}
$('investigate').onclick=()=>question(false)
$('ask').onclick=()=>run?messageDialog():question(true)
async function boot(){
 cat=await api('catalog')
 ui=viewer(s,cat,{trace,shifts,change:render,notice,revision:()=>run?.plan.revision||0})
 const url=new URL(location.href)
 if(url.searchParams.has('run'))await openRun(url.searchParams.get('run'),+url.searchParams.get('event'))
 else{
  if(sessionStorage[storageKey()])Object.assign(s,JSON.parse(sessionStorage[storageKey()]))
  render()
  $('sync').textContent='Local collection';display()
 }
}
boot().catch(e=>notice(e.message))

const labels={independent_track:'Check automatic track',hypotheses:'Competing explanations',profile:'Native profile',register_faces:'Compare registration',check_tracking:'Inspect tracking',optimize_contour:'Propose a contour',compare_contours:'Compare routes',compare_fixed_pose:'Same pose, revised geometry',acquire_virtual_tem:'Virtual section',review:'Review requested',commission:'Tracking study',finish:'Finding',edit:'Corrected contour',accept:'Accepted proposal',reject:'Rejected proposal',keep:'Retained alternatives',created:'Marked interval',turn:'Deciding next test',guidance:'Direction changed',note:'Note',judgment:'Judgment',start:'Started',pause:'Paused',resume:'Resumed',discarded:'Superseded decision',failed:'Failed',exhausted:'Allowance used',cancel:'Stopped'}
const who=e=>({local:'Offline policy',codex:'Codex',claude:'Claude',system:'Interplane'})[e.actor]||e.actor
const label=e=>labels[e.op||e.kind]||e.kind
const cuts=['acquire_virtual_tem','compare_fixed_pose','compare_contours']
const attempt=f=>async(...args)=>{try{await f(...args)}catch(e){notice(e.message)}}
function snapshot(){
 const {proposal,draft,...rest}=s
 return structuredClone(rest)
}
let generation=0
async function command(action,values={},focus=false){
 if(busy)throw Error('Wait for the pending measurement.')
 if(!run&&action!=='create')throw Error('Open an investigation first.')
 if(selected&&action==='operation'&&run.events[selected-1].geometry!==run.plan.geometry)throw Error('Branch from this geometry or return to current.')
 busy=true;generation++
 try{
  const p=run?.plan
  const r=await api('command',{action,id:p?.id,actor:operator,revision:p?.revision||0,request_id:crypto.randomUUID(),snapshot:snapshot(),...values})
  if(action==='create'){sessionStorage.removeItem('workspace:draft');await openRun(r.id);return}
  run=await api('runs/'+r.id)
  if(focus)select(r.cursor);else display()
 }finally{busy=false}
}
async function operate(op,args,reason){

 await command('operation',{op,args,reason},true)
}
function url(){
 const query=new URLSearchParams({run:run.plan.id})
 if(selected)query.set('event',selected)
 history.replaceState({},'','/?'+query)
}
async function openRun(id,n=0){
 const version=++generation
 const doc=await api('runs/'+id)
 if(version!==generation)return
 run=doc;selected=0;following=null
 const remembered=JSON.parse(sessionStorage[storageKey()]||'null')
 for(const k of Object.keys(s))delete s[k]
 Object.assign(s,structuredClone(initial),remembered||doc.events[0].snapshot||{})
 if(!remembered){
  s.roi=doc.plan.selection;s.pose={...doc.plan.pose};s.station=s.pose.station;s.face=s.pose.anchor
  s.view=cat.tem.includes(s.roi.view)?s.roi.view:null
  if(!doc.events[0].snapshot?.tab||doc.plan.parent)s.tab='volume'
 }
 $('message').value=sessionStorage['message:'+id]||''
 if(n&&run.events[n-1])select(n);else{url();render();display()}
}
function display(){
 const p=run?.plan
 $('actor').textContent=operator
 $('save').hidden=!p
 $('post').disabled=$('follow').disabled=!p
 $('sync').textContent=p?'Saved locally · r'+p.geometry:'Local collection'
 if(!p){
  $('tools').disabled=$('start').disabled=true
  $('feed').innerHTML='<div class="empty">'+(!s.roi?'Choose a field and drag to mark a region.':'<b>'+esc(cat.fields[s.roi.view].field)+' · '+s.roi.w+' × '+s.roi.h+' px</b><p>Choose Investigate in 3D to enter your question and select a reference.</p>')+'</div>'
  return
 }
 $('tools').disabled=false
 $('objective').textContent=p.objective
 const active=['running','queued'].includes(p.status)
 $('agent').textContent=!p.limit?'Investigator':({local:'Offline policy',codex:'Codex',claude:'Claude Opus 5.5'})[p.backend]
 $('budget').textContent=p.limit?p.used+' / '+p.limit+' turns · '+(p.input_tokens+p.output_tokens)+' tokens · r'+p.geometry:'Choose an investigator and turn limit'
 $('state').textContent=p.dirty?'Recomputing':p.status
 $('start').disabled=false;$('start').hidden=active;$('pause').hidden=!active;$('stop').hidden=!active&&!['paused','failed'].includes(p.status)
 $('start').textContent=p.status==='ready'?'Start agent':['paused','failed'].includes(p.status)&&p.used<p.limit?'Resume':'Branch run'
 $('follow').textContent=following?'Return to my view':'Follow agent'
 $('follow').classList.toggle('on',!!following)
 $('latest').hidden=!selected
 $('target').textContent=selected?'#'+selected:''
 const e=run.events[selected-1]
 $('history').hidden=!e&&!p.dirty
 if(e||p.dirty){
  const outdated=e&&e.geometry!==p.geometry
  $('history').innerHTML='<div class="row">'+(e?'<b>#'+e.seq+' · '+esc(label(e))+'</b><span>r'+e.geometry+(outdated?' · Previous revision':'')+'</span>':'')+
   (p.dirty?'<em>Recomputing section, profile and comparison…</em>':'')+'<span class="space"></span>'+(e?'<button id="details">Details</button><button id="branch">Branch here</button>':'')+'</div>'
  if(e){$('details').onclick=()=>details(e);$('branch').onclick=()=>branch(e.seq)}
 }
 const filter=$('filter').value
 const rows=run.events.filter(e=>{
  if(filter==='Agent')return ['local','claude','codex'].includes(e.actor)
  if(filter==='Reviews')return ['review','commission','edit','accept','judgment','guidance','failed'].includes(e.op||e.kind)
  if(filter==='Evidence')return !!e.product
  return e.kind!=='turn'||e.seq===p.cursor
 })
 const old=$('feed').scrollTop
 $('feed').innerHTML=rows.reverse().map(e=>'<button data-seq="'+e.seq+'" class="'+(selected===e.seq?'on':'')+'"><small>'+esc(who(e))+' · #'+e.seq+' · r'+e.geometry+(cuts.includes(e.op)&&e.geometry!==p.geometry?' · Previous revision':'')+'</small><strong>'+esc(label(e))+'</strong>'+esc(e.reason)+(e.result?'<span>'+esc(e.result.summary)+'</span>':'')+'</button>').join('')||'<p class="empty">No matching observations.</p>'
 $('feed').scrollTop=following?0:old
}
function select(n,auto=false){
 const e=run.events[n-1]
 if(!e)return
 if(!auto){following=null;storeView()}
 selected=n
 const draft=s.draft
 if(e.snapshot?.tab)Object.assign(s,structuredClone(e.snapshot))
 s.draft=draft
 s.pose={...(e.result?.pose||e.snapshot?.pose||e.pose)};s.station=s.pose.station
 if(!e.snapshot?.tab&&e.kind==='created'){s.pose={...run.manifest.pose}}
 const a=e.args||{}
 if(cuts.includes(e.op)){
  s.tab='compare'
  if(a.proposal)loadProposal(run.events[a.proposal-1])
 }else if(e.op==='independent_track'){
  cat.independent=e.result;s.showRidge=true;s.tab='serial';s.face=e.result.review_face;s.tool='pan';[s.cx,s.cy,s.zoom]=center(s.face)
 }else if(['optimize_contour','check_tracking','register_faces','edit','accept','reject','keep','review','commission'].includes(e.op)){
  s.tab='serial';s.face=a.face||a.anchor||e.result?.peak_face||s.pose.anchor
  s.station=a.station??a.points?.[0]?.[0]??s.pose.station
  s.tool='pan';[s.cx,s.cy]=trace(s.face)[s.station];s.zoom=4
  if(e.op==='optimize_contour')loadProposal(e)
  else s.proposal=null
 }else if(e.op==='profile'||e.kind==='created'){
  s.roi={...(e.kind==='created'?run.plan.selection:a)}
  const {view,x,y,w,h}=s.roi
  s.tab=cat.faces.includes(view)?'serial':'source'
  if(cat.faces.includes(view))s.face=view;else s.view=view
  if(!e.snapshot?.tab||e.op==='profile'){s.cx=x+w/2;s.cy=y+h/2;s.zoom=Math.max(1,Math.min(10,460/Math.max(w,h)))}
 }
 url();render();display()
}
function loadProposal(e){s.proposal={indices:e.result.indices,seq:e.seq,face:e.args.face,points:e.result.points,geometry:e.geometry}}
$('feed').onclick=e=>{const b=e.target.closest('[data-seq]');if(b)select(+b.dataset.seq)}
$('filter').onchange=display
$('latest').onclick=()=>openRun(run.plan.id)
$('follow').onclick=()=>{
 if(!run)return
 if(following){
  const prior=following;following=null;selected=prior.n
  for(const k of Object.keys(s))delete s[k]
  Object.assign(s,prior.state)
  url();render()
 }else{
  following={state:structuredClone(s),n:selected}
  const last=run.events.findLast(e=>e.product)
  if(last)select(last.seq,true)
 }
 display()
}
function branch(n){
 show('Branch from #'+n,'<p>Keep the geometry and pose through this event. Later work stays on the parent.</p><label>Question<textarea id="question" required maxlength="500">'+esc(run.plan.objective)+'</textarea></label>',
 'Open branch',()=>command('create',{objective:$('question').value,parent:run.plan.id,through:n}))
}
$('cases').onclick=attempt(async()=>{
 const rows=await api('runs')
 show('Investigations','<button id="fresh" type="button">New investigation</button>'+rows.map(p=>'<button class="item" type="button" data-id="'+p.id+'"><strong>'+esc(p.objective)+'</strong><small>'+esc(p.owner)+' · '+esc(p.status)+' · r'+p.geometry+' · '+new Date(p.updated*1000).toLocaleString()+'</small></button>').join(''))
 $('body').insertAdjacentHTML('beforeend','<label>Verify exported investigation<input id="archive" type="file" accept="application/json,.json"></label><p id="verified"></p>')
 $('archive').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  $('verified').textContent='Replaying measurements…'
  try{
   const result=await api('replay',JSON.parse(await file.text()))
   $('verified').textContent=result.operations+' operations verified · '+result.head.slice(0,16)
  }catch(e){$('verified').textContent=e.message}
 }
 $('fresh').onclick=()=>{sessionStorage.removeItem('view:draft');location.assign('/')}
 for(const b of $('body').querySelectorAll('[data-id]'))b.onclick=()=>{modal.close();openRun(b.dataset.id)}
})
function details(e){
 const r=e.result||{},m=cat.methods[r.method]
 const refs=[...(e.evidence_refs||[]),...(e.evidence?[e.evidence]:[])]
 const clean=JSON.stringify(e,(k,v)=>['image','occupancy_zlib'].includes(k)?'[array in export]':v,2)
 show('#'+e.seq+' · '+label(e),'<p>'+esc(e.reason)+'</p><b>'+esc(r.summary)+'</b>'+
  (e.expectation?'<b>Expectation</b><p>'+esc(e.expectation)+'</p><b>Decision rule</b><p>'+esc(e.decision_rule)+'</p>':'')+
  (m?'<b>Why this test?</b><a href="'+m[1]+'" target="_blank" rel="noopener">'+esc(m[0])+'</a><p>'+esc(m[2])+'</p>':'')+
  '<div class="row">'+refs.map(n=>'<button type="button" data-ref="'+n+'">#'+n+'</button>').join('')+'</div>'+
  '<small>'+esc(who(e))+' · geometry '+e.geometry+' · revision '+e.revision+' · '+(e.duration_ms??0)+' ms</small>'+
  '<details><summary>Parameters and receipt</summary><pre>'+esc(clean)+'</pre></details>',
  e.product?'Repeat operation':null,()=>operate(e.op,e.args,'Repeat #'+e.seq+' at the current revision.'),
  '<button type="button" id="link">Copy link</button>')
 $('link').onclick=attempt(async()=>{await navigator.clipboard.writeText(location.origin+'/?run='+run.plan.id+'&event='+e.seq);$('link').textContent='Copied'})
 for(const b of $('body').querySelectorAll('[data-ref]'))b.onclick=()=>{modal.close();select(+b.dataset.ref)}
}
$('actor').onclick=()=>show('Investigator','<label>Name<input id="name" required maxlength="48" value="'+esc(operator)+'"></label>','Save',()=>{operator=$('name').value.trim();localStorage.operator=operator;display()})
$('message').oninput=()=>{if(run)sessionStorage['message:'+run.plan.id]=$('message').value}
$('post').onclick=attempt(async()=>{await command($('kind').value,{reason:$('message').value,evidence:selected||run.plan.cursor});$('message').value='';$('message').oninput()})
function messageDialog(){
 show('Ask about selection','<label>Question<textarea id="why" required></textarea></label>','Guide agent',()=>command('guidance',{reason:$('why').value,evidence:selected||run.plan.cursor}))
}
$('measure').onclick=attempt(()=>operate('profile',s.roi,'Sample native intensity across the selected region.'))
$('start').onclick=attempt(async()=>{
 const p=run?.plan
 if($('start').textContent==='Branch run'){branch(selected||p.cursor);return}
 const resume=p&&p.status!=='ready'
 cat.drivers=(await api('catalog')).drivers
 show(resume?'Resume investigation':'Start investigator',
 '<label>Driver<select id="provider" '+(resume?'disabled':'')+'><option value="">Choose…</option><option value="local">Offline policy</option><option value="codex">Codex CLI</option><option value="claude">Claude Opus 5.5</option></select></label>'+
 '<label>Turn limit<input type="number" id="limit" min="1" max="30" required value="'+(resume?p.limit:'')+'" '+(resume?'disabled':'')+'></label>'+
 '<p id="driverNote"></p><label id="sharing"><input id="consent" type="checkbox"> Share the marked crop, serial preview, activity, edits and guidance with this provider. Usage may incur charges.</label>',
 resume?'Resume':'Start',async()=>{
  const backend=$('provider').value
  if(!backend)throw Error('Choose a driver.')
  if(backend!=='local'&&(!$('consent').checked||!cat.drivers[backend]?.available))throw Error('Confirm sharing and check provider configuration.')

  await command(resume?'resume':'start',{backend,limit:+$('limit').value,consent:$('consent').checked})
 })
 $('provider').value=resume?p.backend:''
 $('provider').onchange=()=>{
  const k=$('provider').value
  $('sharing').hidden=!k||k==='local';$('consent').checked=false
  $('driverNote').textContent=!k?'':k==='local'?'Deterministic controls run on this computer. Choose a model to investigate free-text questions.':
   cat.drivers[k]?.available?cat.drivers[k].model+' · One instrument operation per turn.':k==='claude'?'Set ANTHROPIC_API_KEY in the server .env file.':'Install Codex CLI and sign in.'
 }
 $('provider').onchange()
})
$('pause').onclick=attempt(()=>command('pause'))
$('stop').onclick=attempt(()=>command('cancel'))
$('save').onclick=()=>showExport()
function showExport(){
 show('Investigation record','<a href="/api/runs/'+run.plan.id+'?download=1">Download evidence and revisions</a><button id="verify" type="button">Replay numerical operations</button><p id="proof">Replay uses local measurements and saved parameters.</p><button id="tour" type="button">Walk through observations</button>')
 $('verify').onclick=async()=>{
  $('proof').textContent='Replaying…'
  try{const proof=await api('runs/'+run.plan.id+'/verify');$('proof').textContent=proof.operations+' operations verified · '+proof.head.slice(0,16)+' · no model calls'}catch(e){$('proof').textContent=e.message}
 }
 $('tour').onclick=()=>{modal.close();tour()}
}
let polling=false
async function poll(){
 if(!run||polling||busy)return
 polling=true
 const g=generation
 try{
  const a=(await api('runs')).find(i=>i.id===run?.plan.id)
  if(a&&a.cursor>run.plan.cursor){
   const updated=await api('runs/'+a.id)
   if(g!==generation||busy)return
   const changed=updated.plan.geometry!==run.plan.geometry
   const last=updated.events.findLast(e=>e.seq>run.plan.cursor&&(e.product||e.kind==='edit'))
   run=updated
   if(following&&last)select(last.seq,true)
   else{display();if(!selected&&(changed||last?.kind==='recomputed'))render()}
  }
 }catch(e){$('sync').textContent='Reconnecting…'}finally{polling=false}
}
setInterval(poll,900)

function gotoStation(face,station){
 if(s.tab==='source')s.sourceView=[s.cx,s.cy,s.zoom]
 s.face=face;s.station=station;s.tab='serial';s.tool='pan'
 ;[s.cx,s.cy]=trace(face)[station]
 s.zoom=5
 render()
}
function options(list,value){
 return list.map(k=>'<option '+(k==value?'selected':'')+' value="'+k+'">'+esc(k)+'</option>').join('')
}
function serialPanel(){
 const reg=cat.registration
 const p=s.proposal,valid=p&&p.face===s.face&&p.geometry===run?.plan.geometry&&run.events[p.seq-1]
 const proposal=valid?run.events[p.seq-1].result:null
 const manual=edits()[s.face+'/'+s.station]
 const origin=manual?'Revised on this branch':s.face===cat.faces.at(-1)?'Drawing seed':'Propagated from S'+cat.faces.at(-1)
 $('tracePanel').innerHTML='<section><div class="bar"><b>Station</b><input type="number" id="station" aria-label="Station" min="0" max="'+(trace(s.face).length-1)+'" value="'+s.station+'"><span class="sub">'+origin+' · identity unverified</span><span class="space"></span><button id="fit">Propose path</button><button id="track">Check tracking</button><button id="ridge">Independent track</button></div>'+
 (cat.independent?'<div class="bar"><label><input type="checkbox" id="showRidge" '+(s.showRidge?'checked':'')+'> Automatic ridge</label><small>'+esc(cat.independent.summary)+'</small></div>':'')+
 (s.draft?'<div class="bar"><em>S'+s.draft.face+' · '+Object.keys(s.draft.points).length+' edits · section, widths and comparison will change</em><span class="space"></span><button id="discard">Discard</button><button id="apply" class="primary">Save correction</button></div>':'')+
 (valid?'<div class="bar"><b>Path #'+p.seq+'</b><span class="sub">'+proposal.points.length+' points · '+proposal.unsupported.length+' unsupported · '+proposal.scores.displacement_nm+' nm offset</span><button id="testPath">Test at fixed pose</button><button id="keep">Keep both</button><button id="reject">Reject</button><button class="primary" id="accept">Accept on this branch</button></div>':'')+
 (proposal?'<div class="bar"><span class="sub">Normal profile · native intensity</span></div><canvas id="normal"></canvas>':'')+
 '</section><section><div class="bar"><b>Midpoint deviation · #'+s.station+'</b><span class="sub">nm · original tracks · choose a peak</span><span class="space"></span><button id="register">Save registration</button></div>'+
 (reg?'<table><thead><tr><th>Face</th><th>Raw</th><th>Global</th><th>Local</th><th>Global median</th><th>Shift x, y (px)</th><th>Peak</th></tr></thead><tbody>'+
 reg.global.map((v,i)=>'<tr class="'+(s.face===cat.faces[i+1]?'active':'')+'"><td>S'+cat.faces[i+1]+'</td><td>'+reg.station_nm.raw[i]+'</td><td>'+reg.station_nm.global[i]+'</td><td>'+reg.station_nm.local[i]+'</td><td>'+v+'</td><td>'+reg.shifts.global[i+1].join(', ')+'</td><td><button data-peak="'+i+'">#'+reg.peaks.global[i].station+' · '+reg.peaks.global[i].nm+' nm</button></td></tr>').join('')+'</tbody></table>':'<p>Calculating registration…</p>')+'</section>'
 $('ridge').onclick=attempt(()=>operate('independent_track',{},'Check whether an independent image-only route reaches the same structure.'))
 if($('showRidge'))$('showRidge').onchange=e=>{s.showRidge=e.target.checked;render()}
 $('station').onchange=e=>gotoStation(s.face,Math.max(0,Math.min(trace(s.face).length-1,Math.round(+e.target.value))))
 $('fit').onclick=attempt(()=>operate('optimize_contour',{face:s.face,station:s.station},'Test an alternative path against native gradient pairs.'))
 $('track').onclick=attempt(()=>operate('check_tracking',{station:s.station},'Check displacement across all seven faces.'))
 $('register').onclick=attempt(()=>operate('register_faces',{anchor:s.face,station:s.station},'Compare translations on the same propagated traces.'))
 if(s.draft){
  $('discard').onclick=()=>{s.draft=null;render()}
  $('apply').onclick=()=>correction('edit')
 }
 if(proposal){
  $('testPath').onclick=attempt(()=>operate('compare_contours',{...s.pose,station:s.station,proposal:p.seq},'Hold the section plane fixed and compare both paths.'))
  for(const k of ['accept','reject','keep'])$(k).onclick=()=>correction(k)
  const i=proposal.indices.indexOf(s.station)
  chart($('normal'),[proposal.profiles[i<0?Math.floor(proposal.profiles.length/2):i]],255,'')
 }
 for(const el of document.querySelectorAll('[data-peak]'))el.onclick=()=>{const p=reg.peaks.global[+el.dataset.peak];gotoStation(p.face,p.station)}
}
function correction(action){
 const edit=action==='edit',a=edit?s.draft:s.proposal
 const values=edit?{face:a.face,points:Object.entries(a.points).map(([j,p])=>[+j,...p]),revision:a.revision}:{proposal:a.seq}
 show(edit?'Save corrected segment':{keep:'Keep both paths',accept:'Accept on this branch',reject:'Reject alternative'}[action],
 '<b>S'+a.face+' · '+(edit?values.points.length:a.points.length)+' points</b><p>'+(['edit','accept'].includes(action)?
 'Rebuild the surface, virtual section and width comparison. Earlier trials remain available.':'Keep both receipts and leave the current geometry in place.')+'</p><label>Reason<textarea id="why" required maxlength="1000"></textarea></label>',
 'Confirm',async()=>{
  if(!run)await create('Review the route on S'+a.face,s.roi)
  await command(action,{...values,pose:s.pose,reason:$('why').value},true)
  if(edit)s.draft=null
  if(action==='keep')loadProposal(run.events[a.seq-1])
  selected=0;following=null;url();render();display()
 })
}
let destroy,previewVersion=0,delay,shown,labMode='geometry'
let registrationRequest
function register(anchor,station){
 if(cat.registration?.anchor===anchor&&cat.registration.station===station)return
 const key=anchor+'/'+station
 if(registrationRequest===key)return
 registrationRequest=key;cat.registration=null
 api('registration',{anchor,station}).then(r=>{
  if(key!==registrationRequest)return
  registrationRequest=null;cat.registration=r
  if(s.tab==='serial'){serialPanel();ui.draw()}
  if(!$('lab').hidden)mesh()
 }).catch(e=>{if(key===registrationRequest){registrationRequest=null;notice(e.message)}})
}
function workspace(){
 destroy?.();destroy=null;clearTimeout(delay);previewVersion++
 if(s.tab==='serial'&&s.pose&&s.face){register(s.face,s.station);serialPanel()}
 if(s.tab==='compare'||s.tab==='volume')laboratory()
 experiments()
}
function mesh(){
 destroy?.()
 if(!$('geometry')||!cat.registration)return
 destroy=geometry($('geometry'),{poseFields:cat.tools.acquire_virtual_tem.input_schema.properties,faces:cat.faces,pitch:cat.fields[s.pose.anchor].pitch,traces:cat.faces.map(trace),anchorTrace:cat.traces[cat.faces.indexOf(s.pose.anchor)],shifts:shifts(),pose:s.pose,face:s.face,selection:s.roi,rotation:s.rotation,
  onRotate:r=>{s.rotation=r;storeView()},
  onPose:p=>{s.pose={...s.pose,...p};updatePose()},
  onStation:j=>{s.station=j;s.pose.station=j;updatePose()}})
}
function poseControl(key,title,min,max){
 return '<label>'+title+'<input data-pose="'+key+'" required type="number" min="'+min+'" max="'+max+'" value="'+s.pose[key]+'"></label>'
}
function pick(key,title,values){
 return '<label>'+title+'<select data-pose="'+key+'">'+options(values,s.pose[key])+'</select></label>'
}
function laboratory(){
 const compare=s.tab==='compare'
 const params=cat.tools.acquire_virtual_tem.input_schema.properties
 const titles={anchor:'Anchor',station:'Station',angle:'Tilt °',depth:'Depth nm',slab:'Slab nm',spacing:'Spacing nm',ribbon:'Ribbon nm',registration:'Align',omit:'Omit',renderer:'Model'}
 $('lab').innerHTML='<section><div class="bar">'+Object.entries(titles).map(([key,title])=>{
  const v=params[key]
  return v.enum?pick(key,title,v.enum):poseControl(key,title,v.minimum,v.maximum)
 }).join('')+
 '<span class="space"></span><button id="reset">Reset</button><button id="commit" class="primary">Save experiment</button></div></section>'+
 '<div id="bench" class="'+(compare?'paired':'')+'"><section id="mesh"><div class="bar"><b>Serial surface</b><span class="space"></span><button id="sourceFace">Source contours</button></div><canvas id="geometry" tabindex="0"></canvas><div class="bar sub" id="assume"></div></section>'+
 '<section id="output"><div class="bar"><b>Virtual section</b><span class="space"></span><span id="cal" class="sub"></span></div><div id="images"></div><div id="support" class="bar"></div></section></div>'+
 '<section id="numbers"><div class="bar"><b>Projected width</b><span id="values" class="sub"></span><span class="space"></span><button id="origin">Inspect sources</button></div><canvas id="widthPlot"></canvas><div class="bar" id="cursor"></div></section>'
 $('reset').onclick=()=>{s.pose={...run.manifest.pose};s.rotation=[...initial.rotation];updatePose()}
 $('sourceFace').onclick=()=>gotoStation(s.pose.anchor,s.pose.station)
 $('commit').onclick=attempt(()=>operate(run?.plan.geometry?'compare_fixed_pose':'acquire_virtual_tem',{...s.pose},'Save this pose with its coverage and projected widths.'))
 $('origin').onclick=()=>origin()
 for(const el of document.querySelectorAll('[data-pose]'))el.onchange=()=>{
  if(!el.checkValidity()){el.reportValidity();return}
  const key=el.dataset.pose
  s.pose[key]=el.type==='number'||key==='spacing'?+el.value:el.value
  updatePose()
 }
 updatePose(true)
}
function updatePose(saved=false){
 const p=s.pose;s.station=p.station;s.face=p.anchor;register(p.anchor,p.station)
 for(const el of document.querySelectorAll('[data-pose]'))el.value=p[el.dataset.pose]
 $('assume').textContent='Assumed '+p.spacing+' nm steps · '+p.spacing*(cat.faces.length-1)+' nm span · '+p.ribbon+' nm ribbon'+(cat.tem.includes(run.plan.selection.view)?' · unpaired acquisitions':'')
 $('cal').textContent=p.angle+'° · '+p.slab+' nm slab'
 mesh();storeView()
 const k=++previewVersion
 clearTimeout(delay)
 const e=selected?run.events[selected-1]:null
 if(saved&&e?.result?.image){paint(e.result,true);return}
 $('images').innerHTML='<p class="pad">Recomputing…</p>'
 $('support').textContent='';$('numbers').hidden=true;shown=null
 delay=setTimeout(async()=>{
  try{
   const result=await api('preview',{pose:p,selection:s.roi,id:run?.plan.id,event:selected,revision:run?.plan.revision})
   if(k===previewVersion)paint(result,false)
  }catch(e){if(k===previewVersion)$('images').textContent=e.message}
 },150)
}
function paint(r,saved){
 shown=r
 $('numbers').hidden=false
 const a=r.previous,view=run?.plan.selection||s.roi,compare=s.tab==='compare'
 const img=(v,name)=>'<div><small>'+esc(name)+'</small><div class="slice"><img alt="'+esc(name)+'" src="data:image/png;base64,'+v.image+'"><i></i></div></div>'
 const original=compare&&cat.tem.includes(view.view)?'<div><small>Acquired · '+cat.fields[view.view].field+' · unpaired</small><canvas id="paired" width="400" height="172"></canvas></div>':''
 $('images').innerHTML=original+(a?img(a,'Reference · '+(a.width_nm??'—')+' nm'):'')+img(r,(saved?'Recorded':'Preview')+' · '+(r.detector?'Stain':'Occupancy'))
 if($('paired')){
  const g=$('paired').getContext('2d')
  pixels(view.view).then(raw=>{
   const scale=Math.min(400/view.w,172/view.h)
   g.drawImage(raw,view.x,view.y,view.w,view.h,(400-scale*view.w)/2,(172-scale*view.h)/2,scale*view.w,scale*view.h)
  })
 }
 $('support').innerHTML='<span>'+Math.round(100*r.support)+'% supported · '+r.flags.filter(v=>v==='measured').length+'/'+r.widths.length+' single bands in '+r.window_nm.join(' to ')+' nm</span>'+
  (r.support<1?'<em>Hatching marks lost support</em>':'')+
  (a?'<b>'+r.changed+' rows changed · '+r.common+' shared · '+(r.max_delta_nm??'—')+' nm max Δ</b>':'')+
  (r.detector?'<small>Assumed attenuation · widths from occupancy</small>':'')
 $('values').innerHTML='<span class="mint">Current '+(r.width_nm??'—')+' nm</span>'+(a?' · <em>Reference '+(a.width_nm??'—')+' nm</em>':'')+' · Drawing '+(r.tem_width_nm??'—')+' nm · '+r.pairs+' comparable rows'
 const canvas=$('widthPlot')
 const lines=[r.widths,a?.widths||[],r.tem_widths]
 const draw=i=>{
  chart(canvas,lines,Math.max(90,...lines.flat()),'nm',i)
  $('cursor').textContent='Row '+i+' · '+r.stations_nm[i]+' nm · '+r.flags[i]+' · '+(r.widths[i]??'—')+' nm · '+(r.faces.length?r.faces.map(f=>'S'+f).join(' / '):'No supported face')
  canvas.dataset.row=i
  for(const line of document.querySelectorAll('.slice i'))line.style.top=(i+.5)/r.widths.length*100+'%'
 }
 const last=r.widths.length-1
 draw(Math.round(last/2))
 canvas.onpointermove=e=>draw(Math.max(0,Math.min(last,Math.round(last*(e.offsetX-54)/(canvas.clientWidth-69)))))
 canvas.onclick=origin
}
function origin(){
 if(!shown)return
 const r=shown,i=+$('widthPlot').dataset.row
 const cols=r.face_weights.filter((_,j)=>Math.abs(j-(r.face_weights.length-1)/2)*r.pixel_nm<=r.window_nm[1])
 const w=cat.faces.map((_,k)=>(cols.reduce((sum,row)=>sum+row[k],0)/cols.length).toFixed(3))
 const entries=r.faces.map(f=>'<button type="button" class="item" data-face="'+f+'"><b>S'+f+' · '+esc(r.face_sources[f].source)+'</b> · '+r.face_sources[f].edits.length+' edits · '+(w?.[cat.faces.indexOf(f)]??0)+' mean weight</button>').join('')
 show('Source pixels · row '+i,'<p>Contributing serial faces at station '+s.pose.station+'. The TEM comparison is unpaired.</p>'+(entries||'<em>Unsupported section</em>')+'<pre>'+esc(JSON.stringify(r.matrix,null,2))+'</pre>')
 for(const b of $('body').querySelectorAll('[data-face]'))b.onclick=()=>{modal.close()
  const face=b.dataset.face,offset=r.stations_nm[i]
  const xy=r.face_sources[face].raw_anchor_xy.map((v,k)=>v+r.matrix[k][1]*offset/cat.fields[face].pitch)
  s.cursorPoint={face,xy}
  gotoStation(face,s.pose.station)
  ;[s.cx,s.cy]=xy;render()}
}
function experiments(){
 const node=$('experiments');node.hidden=!run
 if(!run)return
 const test=run.events.filter(e=>cuts.includes(e.op))
 node.innerHTML='<section><div class="bar"><b>Experiments</b><span class="sub">'+test.length+' recorded</span><span class="space"></span><button id="checks">Controls</button><button id="judgments">Judgments</button></div>'+
 test.slice().reverse().map(e=>'<button class="trial" data-trial="'+e.seq+'">#'+e.seq+' · r'+e.geometry+' · '+esc(e.result.summary)+' · '+Math.round(e.result.coverage*100)+'% measurable</button>').join('')+'</section>'
 $('checks').onclick=attempt(controls)
 $('judgments').onclick=()=>{$('filter').value='Reviews';$('kind').value='judgment';display();$('message').focus()}
 for(const b of node.querySelectorAll('[data-trial]'))b.onclick=()=>{select(+b.dataset.trial);document.querySelector('main').scrollTop=0}
}
async function controls(){
 const r=await api('controls')
 show('Verification and physical inputs','<b>'+esc(r.summary)+'</b><p>Potential propagation requires calibrated specimen potential, voltage, optics and a validated backend.</p><pre>'+esc(JSON.stringify(r.physical,null,2))+'</pre>'+
 r.checks.map(k=>'<div>'+esc(k.name)+' · '+(k.passed?'Passed':'Failed')+'</div>').join(''))
}
function tour(){
 const entries=run.events.filter(e=>e.product||['created','edit','accept','judgment'].includes(e.kind))
 let index=0
 function step(){
  select(entries[index].seq)
  $('history').insertAdjacentHTML('beforeend','<div class="bar"><button id="back">Previous</button><b>'+(index+1)+' / '+entries.length+'</b><button id="forward">Next</button><span>'+esc(entries[index].reason)+'</span></div>')
  $('back').disabled=index===0;$('forward').disabled=index===entries.length-1
  $('back').onclick=()=>{index--;step()};$('forward').onclick=()=>{index++;step()}
 }
 step()
}
$('tools').onclick=()=>{
 show('Operations','<select id="op">'+Object.keys(cat.tools).map(k=>'<option value="'+k+'">'+esc(labels[k])+'</option>').join('')+'</select><p id="desc"></p><div id="params"></div><label>Reason<textarea id="why" required></textarea></label>','Run operation',async()=>{
  const args={}
  for(const el of $('params').querySelectorAll('[name]'))args[el.name]=el.dataset.numeric==='true'?+el.value:el.value
  await operate($('op').value,args,$('why').value)
 })
 $('op').onchange=()=>{
  const t=cat.tools[$('op').value]
  $('desc').textContent=t.description;$('why').value=''
  const defaults={...s.roi,...s.pose,face:s.face,station:s.station,proposal:s.proposal?.seq}
  $('params').innerHTML=Object.entries(t.input_schema.properties).map(([name,v])=>{
   const props='name="'+name+'" data-numeric="'+(v.type==='integer')+'"'
   return '<label>'+name+(v.enum?'<select required '+props+'><option value="">Choose…</option>'+options(v.enum,defaults[name])+'</select>':v.type==='string'?'<textarea required maxlength="'+v.maxLength+'" '+props+'></textarea>':'<input '+props+' type="number" required value="'+(defaults[name]??'')+'" min="'+v.minimum+'" max="'+v.maximum+'">')+'</label>'
  }).join('')
 }
 $('op').onchange()
}
