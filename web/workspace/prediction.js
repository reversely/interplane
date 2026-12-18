import {$,api,el,panel} from './ui.js'
import {button,selection,fmt,describe} from './plots.js'
import {Geometry} from './geometry.js'
import {viewport} from './viewer.js'

const percent=x=>x==null?'—':(x*100).toFixed(1)+'%'
const box=(parent,cls)=>{const node=el('div','',parent);node.className=cls;return node}
const label=(host,title)=>el('h3',title,host)
const canvas=(host,title)=>{
  const c=el('canvas','',host)
  c.setAttribute('aria-label',title)
  return c
}
const choices=(parent,title,values,id)=>selection(parent,title,values.map(([id,name])=>({id,name})),id)
const color={image:'#76e5c6',geometry:'#ffc481',tem:'#b5acff',linear:'#91c9ff',context:'#e1eaf1'}
const names={image:'Image mask',context:'Flanks',linear:'Linear',tem:'TEM library',geometry:'Geometry'}
const width=(row,pixel)=>{
  if (!row || row.some(x=>x==null) || row[0]>=.5 || row.at(-1)>=.5) return null
  const indices=row.map((x,i)=>x>=.5?i:-1).filter(x=>x>=0)
  return indices.length && indices.at(-1)-indices[0]+1===indices.length?indices.length*pixel:null
}

function assessment(data) {
  const body=panel('Prediction evidence')
  const study=data.completed
  if(study) {
    el('p',study.total+' sites · '+study.annotated+' with a field drawing · '+study.paired+' paired · '+study.marked_sites+' containing marks',body)
    el('p','Lower / tied / higher pixel disagreement against the drawing, on the same sites',body)
    for (const [k,d] of Object.entries(study.geometry_vs)) {
      el('p','Geometry vs '+names[k]+'   '+[d.lower_error,d.tied,d.higher_error].join(' / '),body)
    }
    for(const [face,check] of Object.entries(study.serial)) {
      el('p','Serial '+face+' · '+percent(check.dice)+' drawing Dice · Trace identity unverified',body)
    }
    el('p','Paint measures localization. An unmarked site gives no independent gap label.',body)
    describe(body,'By field · common cases',study.fields)
    describe(body,'Tracked patches and serial drawing',data.serial_audit||{})
    describe(body,'By region · empty unions omitted',study.region_dice)
  }
  describe(body,'Protocol',data.plan)
  describe(body,'Prediction digests',data.locked || {})
  describe(body,'History',data.events)
}

function renderCrop(node,detail,layer,projected,station,acquired) {
  const {products:p,reveal:r,pitch}=detail
  const w=node.width=804,h=node.height=420
  const ctx=node.getContext('2d')
  ctx.fillStyle='#0e1419'
  ctx.fillRect(0,0,w,h)
  const pixel=pitch[0],centre=(p.lines[0].length-1)/2
  for(let i=0;i<21;i++){
    const j=r.native_rows.indexOf(i),y=i*20
    const hidden=i>=8&&i<=12
    for(let k=0;k<201;k++) {
      const x=(k-100)*2
      const column=Math.round(centre+x/pixel)
      const value=p.lines[i][column]
      const t=Math.round(x/pixel)+Math.floor(p.transverse.length/2)
      const original=p.original[i][column]
      const forecast=projected[i]?.[Math.round(x/5)+40]
      ctx.fillStyle=acquired?'rgb('+[value,value,value].join(',')+')':'#10191f'
      ctx.fillRect(k*4,y,4,20)
      if (acquired) {
        let mask=original
        if(layer==='raw') continue
        if(layer==='edges') mask=p.boundaries[i][column]
        if(layer==='drawing') mask=j>=0 && p.drawing?.[j]?.[t]
        if(layer==='refinement' && j>=0) mask=p.guided_geometry?.[j]?.[t]
        if(layer==='difference') {
          if (!hidden || j<0 || !p.geometry || t<0 || t>=p.transverse.length) continue
          const v=p.geometry[j][t]
          if (v===original) continue
          ctx.fillStyle=original?'#65ffd8bb':'#ffab48da'
        } else {
          if(!mask) continue
          ctx.fillStyle=layer==='drawing'?'#bea0ffaa':layer==='edges'?'#8bcfffb0':'#2ccfa6a8'
        }
      } else {
        if(forecast==null&&!hidden&&layer!=='cut') {
          const pair=detail.site.context[i]
          ctx.fillStyle=pair&&x>=pair[0]&&x<pair[1]?'#509583':'#162326'
        }
        else if(forecast==null) ctx.fillStyle=(i+Math.floor(k/4))%2?'#392632':'#231e28'
        else ctx.fillStyle='rgba(255,181,83,'+forecast+')'
      }
      ctx.fillRect(k*4,y,4,20)
    }
  }
  ctx.fillStyle='#ffb65414'
  ctx.fillRect(0,160,w,100)
  ctx.fillStyle='#ffc481'
  for(const y of [160,260])ctx.fillRect(0,y,w,3)
  ctx.fillStyle='#071016ce'
  for(const y of [20,187,348])ctx.fillRect(12,y,48,42)
  ctx.font='bold 28px system-ui'
  for(const [y,t] of [[52,'C'],[218,'U'],[380,'C']]) {
    ctx.fillStyle=t==='U'?'#ffc481':'#76e5c6'
    ctx.fillText(t,25,y)
  }
  ctx.fillStyle='#ffffff99'
  ctx.fillRect(0,station*20+10,w,2)
  ctx.fillStyle='#fff'
  ctx.fillRect(w-218,h-22,200,5)
}

function profile(node,curves,index) {
  const w=node.width=1500,h=node.height=208
  const ctx=node.getContext('2d')
  const top=Math.max(50,Math.ceil(Math.max(...Object.values(curves).flat().filter(Number.isFinite))/50)*50)
  const x=i=>78+i*68, y=v=>158-v/top*136
  ctx.fillStyle='#ffbf6313'
  ctx.fillRect(x(7.5),3,340,162)
  ctx.font='19px system-ui'
  ctx.textAlign='center'
  for(const value of [0,top/2,top]) {
    ctx.fillStyle='#36404a'
    ctx.fillRect(x(0),y(value),1360,1)
    ctx.fillStyle='#a8bac8'
    ctx.fillText(value,35,y(value)+6)
  }
  for(let i=0;i<=20;i+=5)ctx.fillText((i-10)*10+' nm',x(i),193)
  ctx.fillStyle='#e9f5fc88'
  ctx.fillRect(x(index),2,2,162)
  for(const [k,series] of Object.entries(curves)){
    ctx.lineWidth=3
    ctx.strokeStyle=ctx.fillStyle=color[k]
    series.forEach((v,i)=>{
      if(!Number.isFinite(v))return
      ctx.fillRect(x(i)-4,y(v)-4,8,8)
      if(Number.isFinite(series[i-1])){
        ctx.beginPath();ctx.moveTo(x(i-1),y(series[i-1]));ctx.lineTo(x(i),y(v));ctx.stroke()
      }
    })
  }
}

export function prediction(ctx) {
  const {job,state,changed,key}=ctx
  const root=$('conditional')
  root.replaceChildren()
  const base='/api/'+key+'/interplane'
  const alive=new AbortController()
  const fetch=(path='',body)=>api(base+path,body,alive.signal)
  let mesh,timer,version=0,preview=0,study,detail,source,choice,view,pose,pending,station=10
  const fail=e=>{if(!alive.signal.aborted)el('p',e.message,root).className='error'}
  const top=box(root,'ip-top')
  const audits=box(root,'ip-audits')
  const body=box(root,'ip-body')
  const go=(id,site)=>{
    state.study=id
    state.site=site
    state.ipSource=null
    ctx.navigate('prediction')
  }
  async function start(){
    top.replaceChildren()
    if(job.state!=='completed'){
      el('p','Complete a morphology run to compare predictions with the original masks.',top)
      return
    }
    const list=await fetch('?batch='+job.id)
    if(alive.signal.aborted)return
    const active=list.find(x=>x.id===state.study) || (!state.study?(list.find(r=>!r.exploratory)||list[0]):null)
    if(list.length){
      const picker=choices(top,'Prediction study',list.map(r=>[r.id,(r.exploratory?'Drawing-guided':'Automatic')+' · '+r.id.slice(0,8)+' · '+r.extent+' nm']),active?.id)
      picker.onchange=()=>go(picker.value)
    }
    if(state.study&&!active){
      button(top,'Study unavailable · Show latest',()=>go(null))
      return
    }
    el('span','Flank extent',top)
    const extent=choices(top,'New flank extent',[80,90,100].map(n=>[String(n),n+' nm']),String(active?.extent||100))
    const run=button(top,'Run prediction',async()=>{
      run.disabled=true
      try {
        const {id}=await fetch('',{batch:job.id,extent:Number(extent.value)})
        if(!alive.signal.aborted)go(id)
      } finally {run.disabled=false}
    })
    run.className='primary'
    if(!active){
      el('p','Reserve a central interval before matching. Compare linear, TEM and serial predictions against the acquired segmentation.',body)
      for(const other of await fetch()){
        if(other.state!=='completed')continue
        const row=el('p','',body)
        const title=other.exploratory?'Drawing-guided follow-up':'Automatic prediction'
        el('a',title+' · '+other.id.slice(0,8)+' · segmentation '+other.batch.slice(0,8),row).href=
          '/?'+new URLSearchParams({collection:key,batch:other.batch,view:'prediction',study:other.id})
      }
      return
    }
    state.study=active.id
    study=await fetch('/'+active.id)
    if(alive.signal.aborted)return
    button(top,'Study evidence',()=>assessment(study))
    if(study.failed){el('p',study.failed.reason,body).className='error';return}
    if(!study.completed){
      const last=study.events.at(-1)
      run.disabled=true
      body.replaceChildren()
      el('p','Processing · '+last.phase+' '+last.name+' · '+study.events.filter(e=>e.phase==='prediction').length+' fields predicted',body)
      timer=setTimeout(()=>start().catch(fail),3000)
      return
    }
    const report=study.completed
    body.replaceChildren()
    for(const [face,audit] of Object.entries(study.serial_audit||{})){
      const supported=audit.patches.filter(p=>p.tracked)
      const matched=supported.filter(p=>p.overlap>0)
      const status=box(audits,'ip-audit')
      const warning=audit.used_for_selection?'Exploratory · Serial drawing '+face+' used to select references. Independent verification unavailable.':
        'Serial '+face+' · '+matched.length+'/'+supported.length+' tracked masks overlap the drawing. Surface identity unverified.'
      el('span',warning,status)
      if(audit.used_for_selection)button(status,'Open original',()=>go(study.plan.parent,state.site))
      else {
        const guided=list.find(r=>r.exploratory&&r.extent===active.extent&&r.parent===active.id)
        if(guided)button(status,'Inspect drawing-guided study',()=>go(guided.id,state.site))
        else if(Object.keys(study.serial_audit).length===1) {
          const follow=button(status,'Test drawing-guided selection',async()=>{
            follow.disabled=true
            try{
              const result=await fetch('',{batch:job.id,parent:active.id,extent:active.extent})
              if(!alive.signal.aborted)go(result.id)
            }finally{follow.disabled=false}
          })
        }
      }
    }
    el('span',report.paired+' paired sites · '+report.marked_sites+' with marks',top)
    const download=el('a','Export evidence',top)
    download.href=base+'/'+active.id+'/export'
    const cases=[...report.cases].sort((a,b)=>(b.disagreement??-1)-(a.disagreement??-1))
    if(!cases.length){el('p','No sites with two measurable flanks.',body);return}
    const selected=state.site||cases[0].id
    if(!cases.some(r=>r.id===selected)){
      button(body,'Site unavailable · Open gallery',()=>go(active.id))
      return
    }
    await open(selected,cases)
  }

  async function open(site,cases) {
    const v=++version
    ++preview
    clearTimeout(pending)
    mesh?.destroy()
    body.replaceChildren()
    const id=state.study
    const data=await fetch('/'+id+'/case/'+encodeURIComponent(site))
    if(v!==version||alive.signal.aborted)return
    detail=data
    if(state.site!==site)state.ipSource=null
    state.site=site
    changed()
    const layout=box(body,'ip-layout')
    const sidebar=box(layout,'ip-side')
    const main=box(layout,'ip-main')
    const views=box(main,'ip-views')
    const left=box(views,'ip-card'),middle=box(views,'ip-card ip-volume'),right=box(views,'ip-card')
    const {reveal:r,products:p,prediction:forecast}=detail
    const ranking=forecast.geometry.ranking
    label(sidebar,'Acquisitions')
    const select=choices(sidebar,'Test interval',cases.map(c=>[c.id,c.id+' · '+percent(c.disagreement)]),site)
    select.onchange=()=>open(select.value,cases).catch(fail)
    button(sidebar,'Open TEM field',()=>{
      const view=state.views[r.field] ||= viewport(ctx.records[r.field])
      Object.assign(view,{x:detail.site.x+.5,y:detail.site.y+.5,zoom:Math.min(32,detail.pitch[0]*.7),initialized:true})
      ctx.navigate('tem',r.field)
    })
    label(sidebar,'Segmentation')
    const layer=choices(sidebar,'TEM layer',[['image','Image mask'],['raw','Raw pixels'],['edges','Native boundaries'],
      ['refinement','Image-supported'],['difference','Disagreement'],['drawing','Drawing']].filter(([k])=>
        (k!=='drawing'||p.drawing)&&(!['refinement','difference'].includes(k)||p.geometry)),state.ipLayer||'image')
    if(!layer.value)layer.value='image'
    label(sidebar,'Virtual sectioning')
    const choose=choices(sidebar,'Serial candidate',ranking.map((c,i)=>[c.parent,'#'+(i+1)+' '+c.reference.name+' · '+fmt(c.distance)+' nm']),state.ipSource||ranking[0]?.parent)
    if(!choose.value&&ranking.length)choose.selectedIndex=0
    const controls={}
    for(const [key,title,min,max] of [['angle','Angle °',-90,90],['slab','Slab nm',0,200],['depth','Depth nm',-500,500]]){
      const line=el('label',title,sidebar)
      const input=el('input','',line)
      controls[key]=input
      Object.assign(input,{type:'number',min,max,step:'any'})
      input.onchange=()=>{if(input.reportValidity())move(key,+input.value,true)}
    }
    const reset=button(sidebar,'Restore ranked cut',()=>loadChoice())
    const save=button(sidebar,'Save exploration',()=>cut(true))
    save.disabled=true
    button(sidebar,'Review & history',()=>review())
    label(left,'Acquired TEM · '+site)
    const image=canvas(left,'Acquired TEM and target')
    const note=el('small','',left)
    const foot=el('p','',left)
    const heading=label(middle,'Serial surface')
    const volume=canvas(middle,'Interactive reference geometry')
    const sourceInfo=el('small','',middle)
    const faceStrip=box(middle,'ip-faces')
    const rightBar=box(right,'ip-row')
    label(rightBar,'Prediction')
    const mode=choices(rightBar,'Prediction layer',[['geometry','Agreement'],['cut','Selected cut'],['tem','TEM library'],['linear','Linear']],forecast.geometry.agreement?'geometry':'linear')
    const predicted=canvas(right,'Conditional prediction')
    const metric=el('small','',right)
    const warning=el('p','',right)
    const graph=box(main,'ip-card ip-graph')
    const legend=box(graph,'ip-row')
    label(legend,'Apparent width · nm')
    const labels={}
    for(const [k,title] of Object.entries(names)){
      labels[k]=el('span',title,legend)
      labels[k].style.color=color[k]
    }
    const plot=canvas(graph,'Width by station')
    const readout=el('small','',graph)
    const gallery=box(main,'ip-card ip-gallery')
    const bar=box(gallery,'ip-row')
    label(bar,'Disagreement')
    el('span','Image mask vs geometry · '+cases.length+' sites',bar)
    const tray=box(gallery,'ip-tray')
    for(const c of cases) {
      const item=button(tray,c.id,()=>open(c.id,cases))
      item.setAttribute('aria-pressed',String(c.id===site))
      const meter=el('meter','',item)
      meter.value=c.disagreement||0
      el('small',percent(c.disagreement),item)
      if(c.id===site)tray.scrollLeft=item.offsetLeft-tray.offsetLeft-25
    }
    let projection=null
    const mapped=(arr)=>Array.from({length:21},(_,i)=>arr?.[i-8] || null)
    function draw(){
      const current=mode.value
      const rows=current==='cut'?projection: mapped(current==='linear'?forecast.linear:forecast[current].agreement)
      const shifted=current==='cut'?Array.from({length:21},(_,i)=>Array.from({length:81},(_,k)=>
        rows?.[i]?.[k+40-(choice?.shift||0)/5]??null)):rows
      renderCrop(image,detail,layer.value,[],station,true)
      renderCrop(predicted,detail,current,shifted,station,false)
      note.textContent='C  flanks · U  hidden centre · 100 nm bar'
      foot.textContent=layer.value==='difference'?'Mint image only · Gold geometry only':
        layer.value==='refinement'?'Changed pixels · '+r.changed_pixels.guided_geometry:
        layer.value==='drawing'?'Drawing shown only on scored rows':
        'Pitch '+fmt(detail.pitch[0])+' nm · '+(p.drawing?r.scores.image.marked+' marked pixels in U':'No drawing')
      const curves={image:p.original.map(row=>width(row,detail.pitch[0])),
        context:detail.site.context.map(pair=>pair?pair[1]-pair[0]:null),
        geometry:(current==='cut'?shifted:mapped(forecast.geometry.agreement)).map(row=>width(row,5)),
        tem:mapped(forecast.tem.agreement).map(row=>width(row,5)),linear:mapped(forecast.linear).map(row=>width(row,5))}
      profile(plot,curves,station)
      for(const k of Object.keys(names))labels[k].textContent=(k==='geometry'&&current==='cut'?'Selected cut':names[k])+' '+fmt(curves[k][station])
      const change=current==='cut'? 'Selected cut · ranks unchanged':current==='geometry'?
        'Locked · '+percent(r.disagreement)+' geometry disagreement':'Locked · '+names[current]+' control'
      metric.textContent=current!=='cut'&&!rows[10]?(forecast[current]?.reason||'Unavailable'):change
      warning.textContent=current==='geometry'?'Mint flanks · Gold agreement · '+Math.min(ranking.length,3)+' patches':current==='cut'&&choice?'Selected pose · '+choice.shift+' nm fitted shift':'Mint flanks · Gold prediction'
      readout.textContent='Station '+((station-10)*10)+' nm · '+(detail.site.stations.includes(station)?'Context':r.native_rows.includes(station)?'Scored target':'Unused')+
        ' · Native edges '+(r.edges[station]?r.edges[station].map(fmt).join(' to ')+' nm':'unresolved')+' · Hatched areas unavailable'
      if(mesh){mesh.row=(station-10)*10;mesh.paint()}
    }
    plot.onpointermove=e=>{station=Math.max(0,Math.min(20,Math.round((e.offsetX/plot.clientWidth*1500-78)/68)));draw()}
    layer.onchange=()=>{state.ipLayer=layer.value;changed();draw()}
    mode.onchange=draw
    function face(name){
      const j=source.faces.findIndex(f=>f.name===name)
      mesh.face=name;mesh.paint()
      const dialog=panel('Acquired face · '+name)
      const c=canvas(dialog,'Source pixels and contour')
      c.width=201;c.height=121;c.style.width='100%'
      const g=c.getContext('2d')
      view.raw[j].forEach((row,y)=>row.forEach((val,x)=>{
        g.fillStyle='rgb('+[val,val,val].join(',')+')';g.fillRect(x,y,1,1)
        if(view.masks[j][y][x]){g.fillStyle='#44dcb083';g.fillRect(x,y,1,1)}
      }))
      el('p',source.faces[j].supported?'Tracked contour · 5 nm crop grid':'No supported contour',dialog)
      describe(dialog,'Calibration and source',source.faces[j])
    }
    function review(){
      const dialog=panel('Review · '+site)
      const decision=choices(dialog,'Disposition',['Unresolved','Inspect localization','Inspect geometry','Retain original'].map(x=>[x,x]),'Unresolved')
      const reason=el('textarea','',dialog)
      reason.placeholder='Why does this need review?'
      button(dialog,'Record decision',async()=>{
        await fetch('/'+id+'/case/'+site+'/review',{decision:decision.value,reason:reason.value})
        $('panel').close()
        await open(site,cases)
      })
      for(const action of detail.actions){
        const item=action.data
        describe(dialog,item.decision||'Exploration · '+item.pose.angle+'°',item)
        if(item.pose)button(dialog,'Reopen cut',async()=>{
          $('panel').close()
          choose.value=item.parent
          await loadChoice()
          if(v!==version)return
          Object.assign(pose,item.pose)
          move('angle',pose.angle,true)
        })
      }
      describe(dialog,'Context and hidden rows',detail.site)
      describe(dialog,'Native evidence',r)
      describe(dialog,'Ranked patches',ranking.map(({preview,...entry})=>entry))
      describe(dialog,'TEM references',forecast.tem.ranking)
      describe(dialog,'Prediction packet',detail.packet)
    }
    async function cut(commit=false){
      const generation=++preview
      save.disabled=true
      const value=await fetch('/'+id+'/case/'+site+'/cut',{parent:choice.parent,pose:{...pose},save:commit})
      if(v!==version||generation!==preview||alive.signal.aborted)return
      projection=value.projection
      save.disabled=commit
      draw()
      if(commit){
        detail.actions.push({data:value.cut})
        metric.textContent='Exploration saved · Original preserved'
      }
    }
    function move(key,value,final){
      const input=controls[key]
      pose[key]=Math.max(+input.min,Math.min(+input.max,value))
      for(const [k,node] of Object.entries(controls))node.value=pose[k]
      mode.value='cut'
      mesh.pose=pose;mesh.paint()
      ++preview
      save.disabled=true
      clearTimeout(pending)
      metric.textContent='Computing cut…'
      pending=setTimeout(()=>cut().catch(fail),final?0:120)
    }
    async function loadChoice(){
      const generation=++preview
      clearTimeout(pending)
      mesh?.destroy();mesh=null
      save.disabled=true
      faceStrip.replaceChildren()
      choice=ranking.find(c=>c.parent===choose.value)
      if(!choice){
        sourceInfo.textContent=forecast.geometry.reason||'No serial geometry'
        projection=null
        volume.hidden=true
        mode.querySelector('option[value=cut]').disabled=true
        for(const n of [choose,reset,...Object.values(controls)])n.disabled=true
        draw();return
      }
      volume.hidden=true
      source=study.serial.sources.find(s=>s.id===choice.parent)
      state.ipSource=choice.parent
      changed()
      pose={...choice.reference.pose}
      projection=choice.preview
      for(const [k,node] of Object.entries(controls)){node.value=pose[k];node.disabled=true}
      heading.textContent=source.name+' · '+fmt(choice.distance)+' nm flank error · '+percent(choice.weight)+' weight'
      sourceInfo.textContent='Loading serial contours…'
      draw()
      const response=await fetch('/'+id+'/surface/'+choice.parent)
      if(v!==version||generation!==preview||alive.signal.aborted)return
      view=response
      for(const node of Object.values(controls))node.disabled=false
      volume.hidden=false
      mesh=new Geometry(volume,view.mesh,source,{}, {changed:()=>{},face,move})
      mesh.pose=pose;mesh.size=[400,100]
      sourceInfo.textContent=(study.plan.assumed_step?'Assumed ':'')+study.plan.step+' nm step · Select a face to inspect'
      for(const f of source.faces){
        const b=button(faceStrip,f.name,()=>face(f.name))
        if(!f.supported)b.className='error'
      }
      draw()
    }
    choose.onchange=()=>{mode.value='cut';loadChoice().catch(fail)}
    await loadChoice()
  }
  start().catch(fail)
  return ()=>{version++;clearTimeout(timer);clearTimeout(pending);alive.abort();mesh?.destroy()}
}
