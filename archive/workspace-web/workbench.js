import {$,api,el,metadata,notify,panel} from './ui.js'
import {clamp} from './viewer.js'
import {Geometry} from './geometry.js'
import {fmt,button,selection,toggle,describe,canvas,crop,chart,width} from './plots.js'
export {button,selection,describe}
export const results = job=>job.result || {sources:[],targets:[],summaries:[],predictions:{}}
const row = parent=>{const node=el('div','',parent);node.className='row';return node}
const short = id=>id?.slice(0,8) || '—'
const score = t=>t.metric.exclusion || fmt(t.metric.error)+' nm · '+t.metric.measured+' measured'
const pose = t=>fmt(t.pose.angle)+'° · '+fmt(t.pose.slab)+' nm slab'
const parameters={angle:'Angle °',tilt:'Tilt °',depth:'Z nm',shift:'X nm',along:'Y nm',slab:'Slab nm',pixel:'Pitch nm/px'}
const tabs=['Candidates','Experiments','Judgments']

export class Workbench {
  constructor() {
    this.host=$('bench')
    this.generation=0
    this.objects=new Map()
    window.addEventListener('keydown',e=>{
      if (e.key==='Escape' && !$('panel').open && this.active && this.base) this.restore()
    })
  }
  detach() {
    this.controller?.abort()
    this.active=false
    this.geometry?.destroy()
    this.geometry=null
    this.base=null
    this.generation++
    clearTimeout(this.timer)
    clearTimeout(this.eventTimer)
    this.host.replaceChildren()
  }
  async fetch(path,data) {return api('/api/'+this.ctx.key+'/join/'+path,data)}
  async object(kind,id) {
    const path=kind+'/'+id
    if (!this.objects.has(path)) {
      const value=await this.fetch(path)
      if(this.objects.size>=8) this.objects.delete(this.objects.keys().next().value)
      this.objects.set(path,value)
    }
    return this.objects.get(path)
  }
  selectTarget(id) {
    const {state}=this.ctx
    const trial=state.pins?.[id]
    state.cut=trial?{trial,target:id}:{target:id}
    this.ctx.navigate('virtual')
  }
  selectTrial(trial) {
    this.ctx.state.cut={trial}
    this.ctx.navigate('virtual')
  }
  progress(job) {
    if (!this.active) return
    this.ctx.job=job
    if (!this.base && !this.loading) this.open(this.ctx)
    else if (this.summary) {
      this.summary=results(job).summaries.find(s=>s.search===this.summary.search)
    }
  }
  async open(ctx) {
    this.detach()
    this.active=true
    this.ctx=ctx
    const {state,job}=ctx
    const {sources,targets,summaries}=results(job)
    const ref=state.cut || {}
    this.summary=this.search=this.data=this.acquired=null
    this.loading=true
    const version=this.generation
    const bar=row(this.host)
    bar.classList.add('chooser')
    const picker=selection(bar,'TEM interval',targets,ref.target,'Choose TEM interval')
    picker.onchange=()=>{if(picker.value)this.selectTarget(picker.value)}
    const patches=selection(bar,'Source patch',sources,ref.source,'Cut without TEM')
    patches.onchange=()=>{
      if (!patches.value) return
      state.cut={source:patches.value}
      ctx.navigate('virtual')
    }
    button(bar,'Search activity',()=>this.activity())
    this.status=el('span','',bar)
    if(!ref.target && !ref.trial && !ref.source) {
      this.loading=false
      this.status.textContent=!job.id?'Run morphology analysis to extract surfaces and intervals.' :
        !sources.length?'No supported surface · See run details':!targets.length?'No TEM intervals · Select a surface':'Select an interval or surface'
      const grid=el('div','',this.host)
      grid.className='gallery'
      for (const obj of [...sources,...targets]) {
        const card=button(grid,'',()=>{
          if(obj.faces) {state.cut={source:obj.id};ctx.navigate('virtual')}
          else this.selectTarget(obj.id)
        })
        el('strong',obj.name,card)
        el('span',obj.modality,card)
        const i=obj.faces?.findIndex(f=>f.z===0)
        const r=ctx.records[obj.field || obj.faces[i].name]
        const img=el('img','',card)
        img.src='/api/'+ctx.key+'/tile/'+r.name+'/array/'+r.levels+'/0/0'
        card.prepend(img)
      }
      return
    }
    this.status.textContent='Loading evidence…'
    try {
      let summary=summaries.find(s=>s.target===ref.target)
      const id=ref.trial || summary?.trial
      if (!id && !ref.source) {
        if(!targets.some(t=>t.id===ref.target)) throw Error('Target unavailable')
        const target=targets.find(t=>t.id===ref.target)
        button(bar,'Open '+target.field,()=>ctx.selectObject(target))
        if (summary) {
          const search=await this.fetch('search/'+summary.search)
          if (version!==this.generation) return
          for (const link of search.links) {
            const best=search.trials.find(t=>t.id===link.best)
            el('p',link.name+' · '+score(best),this.host)
          }
        }
        this.status.textContent=!sources.length?'No supported surface':summary?'No eligible match':'Search pending'
        return
      }
      if (!id && !sources.some(s=>s.id===ref.source)) throw Error('Surface unavailable')
      const data=id ? await this.fetch('trial/'+id) : await this.fetch('preview',{source:ref.source,pose:job.plan.pose})
      if (version!==this.generation) return
      const {source,target,trial}=data
      summary=summaries.find(s=>s.search===trial.run)
      if ((id && (!summary || summary.target!==target.id)) || !sources.some(s=>s.id===source.id))
        throw Error('Trial unavailable in this run')
      if (!source.faces.every(f=>ctx.records[f.name]?.array===f.input) ||
          (target && ctx.records[target.field]?.array!==target.input)) throw Error('Source hash mismatch')
      const [mesh,serial,acquired,search]=await Promise.all([
        this.object('surface',source.id),this.object('object',source.id),
        target && this.object('object',target.id), id && this.fetch('search/'+trial.run)])
      if(version!==this.generation) return
      if(id && (search.query.target!==target.id || trial.source!==source.id || !search.query.candidates.includes(source.id)))
        throw Error('Incompatible revisions')
      Object.assign(this,{mesh,serial,acquired,search,summary,base:data,data,pose:{...trial.pose}})
      picker.value=target?.id || ''
      patches.value=target?'':source.id
      const old=state.cut
      state.cut={source:source.id,target:target?.id,trial:id}
      if(id) (state.pins ||= {})[target.id]=id
      this.index=state.station ?? Math.floor(data.stations.length/2)
      $('object').textContent=[target?.name,source.name,short(id)].filter(Boolean).join(' · ')
      this.status.textContent=''
      this.build()
      if (old?.draft) {
        state.cut.draft=old.draft
        this.pose={...old.draft}
        this.sync()
        this.preview(true)
      }
      ctx.changed()
    } catch(e) {
      if (version!==this.generation) return
      this.status.textContent=e.message
      button(bar,'Back to collection',()=>ctx.navigate('collection'))
    } finally { if(version===this.generation) this.loading=false }
  }
  build() {
    const {state,job,changed,selectObject}=this.ctx
    const {target,source,stations}=this.base
    const grid=el('div','',this.host)
    grid.className='instrument'
    const scene=el('section','',grid)
    scene.className='scene'
    const top=row(scene)
    el('strong',source.name+' · SBF-SEM',top)
    const camera=state.camera ||= {}
    const area=el('div','',scene)
    area.className='volume'
    const screen=canvas(area,'Reconstructed surface and cutting plane')
    const geometry=this.geometry=new Geometry(screen,this.mesh,source,camera,{
      changed,move:(name,value,full)=>this.adjust(name,value,full),face:name=>this.face(name)
    })
    geometry.size=[job.plan.transverse_nm/2,Math.max(...stations)]
    const reps=['Combined','Surface','Contours']
    const mode=selection(top,'Representation',reps.map(id=>({id,name:id})),camera.mode)
    mode.onchange=()=>{camera.mode=mode.value;geometry.paint();changed()}
    toggle(top,'Planes',camera.planes,v=>{camera.planes=v;geometry.paint();changed()})
    const opacity=el('input','',top)
    Object.assign(opacity,{type:'range',min:0,max:1,step:.05,value:camera.opacity,title:'Surface opacity'})
    opacity.oninput=()=>{camera.opacity=+opacity.value;geometry.paint();changed()}
    const faces=row(scene)
    el('span',(job.plan.assumed_step?'Assumed ':'')+source.spacing[0]+' nm step',faces)
    for (const f of source.faces) {
      const b=button(faces,f.name,()=>this.face(f.name))
      b.title=f.z+' nm · '+(f.supported?'Tracked':'Unsupported')
      if(!f.supported)b.className='unsupported'
    }
    el('small','Orbit · Shift + drag to pan · Wheel to zoom · Drag gold handles to cut',scene)
    const side=el('section','',grid)
    side.className='companion'
    this.layers=state.cropLayers ||= {raw:true,mask:true,edges:true,ray:true}
    if (target) {
      const head=row(side)
      el('strong','Acquired · '+target.name,head)
      button(head,'Open TEM',()=>selectObject(target))
      this.tem=canvas(side,'Acquired TEM')
      const contact=target.drawing_contact
      if(contact) {
        const text='Mask overlaps drawing at '+contact.common_rows+'/'+stations.length+' stations · '+contact.marked_rows+' marked'
        const audit=el('small',text,side)
        audit.title='Audit of the acquired mask only · independent of the virtual width score'
        if(contact.common_rows===0) audit.className='caution'
      } else if(target.drawing_unavailable) el('small','Drawing check unavailable',side).className='caution'
      const layers=row(side)
      for(const [k,title] of Object.entries({raw:'Raw',mask:'Mask',edges:'Edges',ray:'Ray'}))
        toggle(layers,title,this.layers[k],v=>{this.layers[k]=v;this.draw();changed()})
    } else this.tem=null
    const computed=row(side)
    el('strong','Computed',computed)
    const options=['Occupancy','Mask',...(target?['Overlay','Difference']:[])]
    this.mode=selection(computed,'Computed view',options.map(id=>({id,name:id})),options.includes(state.mode)?state.mode:options[0])
    this.mode.onchange=()=>{state.mode=this.mode.value;this.draw();changed()}
    this.pred=canvas(side,'Computed projection')
    this.legend=el('small','',side)
    this.metrics=el('p','',side)
    const controls=el('section','',grid)
    controls.className='cutControls'
    const title=row(controls)
    el('h2','Cutting slab',title)
    button(title,'Reset · Esc',()=>this.restore())
    this.inputs={}
    for(const [name,label] of Object.entries(parameters)) {
      const line=el('label','',controls)
      el('span',label,line)
      const [min,max]=job.plan.limits[name]
      const inputs=this.inputs[name]=[]
      for (const type of ['range','number']) {
        const input=el('input','',line)
        Object.assign(input,{type,min,max,step:type==='range'?.1:'any'})
        input.setAttribute('aria-label',label+(type==='range'?' slider':''))
        input.oninput=()=>{
          if(input.value!=='' && input.validity.valid) this.adjust(name,+input.value,false,input)
        }
        input.onchange=()=>this.adjust(name,input.value===''?this.pose[name]:+input.value,true)
        inputs.push(input)
      }
    }
    this.sync()
    this.readout=el('p','',controls)
    this.save=button(controls,'Save trial',()=>this.commit())
    this.save.className='primary'
    this.save.hidden=!target
    this.reverse=button(controls,'Find TEM analogues',()=>this.find())
    this.reverse.hidden=!results(job).summaries.length
    if (target) this.review=button(controls,'Record judgment',()=>this.judge())
    else this.review=null
    button(controls,'Source contours',()=>this.face(source.faces.find(f=>f.z===0).name))
    this.proof=button(controls,'Trial details',()=>this.details())
    const lower=el('div','',this.host)
    lower.className='evidence'
    const chartBox=el('section','',lower)
    const nav=row(chartBox)
    el('strong','Width · nm',nav)
    if(target) el('span','Acquired',nav).className='mint'
    el('span','Predicted',nav).className='caution'
    el('small','Distance · nm',nav)
    this.plot=canvas(chartBox,'Width by station')
    this.sample=el('p','',chartBox)
    this.history=el('section','',lower)
    this.history.hidden=!target
    if(target) this.list()
    this.draw()
  }
  sync(skip) {
    for(const [key,inputs] of Object.entries(this.inputs))
      for(const input of inputs) if(input!==skip) input.value=this.pose[key]
  }
  adjust(name,value,full,skip) {
    this.pose[name]=clamp(value,...this.ctx.job.plan.limits[name])
    this.sync(skip)
    this.ctx.state.cut.draft={...this.pose}
    this.preview(full)
    if (full) this.ctx.changed()
  }
  preview(full) {
    const version=++this.generation
    clearTimeout(this.timer)
    this.save.disabled=this.reverse.disabled=this.proof.disabled=true
    if(this.review) this.review.disabled=true
    this.readout.textContent='Computing…'
    this.pred.style.visibility=this.plot.style.visibility='hidden'
    this.metrics.textContent=this.sample.textContent=''
    this.geometry.row=null
    this.geometry.pose=this.pose
    this.geometry.matrix=null
    this.geometry.paint()
    this.controller?.abort()
    this.controller=new AbortController()
    this.timer=setTimeout(async()=>{
      const {trial,source}=this.ctx.state.cut
      try {
        const data=await api('/api/'+this.ctx.key+'/join/preview',{trial,source,pose:{...this.pose}},this.controller.signal)
        if (version!==this.generation) return
        if (data.source.id!==source || data.target?.id!==this.base.target?.id || data.trial.run!==this.base.trial.run)
          throw Error('Preview revision mismatch')
        this.data=data
        this.draw()
      } catch(e) { if(version===this.generation)this.readout.textContent=e.message }
    },full?0:65)
  }
  restore() {
    ++this.generation
    clearTimeout(this.timer)
    this.controller?.abort()
    this.geometry.drag=null
    this.data=this.base
    this.pose={...this.base.trial.pose}
    delete this.ctx.state.cut.draft
    this.sync()
    this.draw()
    this.ctx.changed()
  }
  draw() {
    const {trial,target,stations,source}=this.data
    const {metric:m,profile:p}=trial
    const provisional=this.data!==this.base
    const i=this.index
    this.pred.style.visibility=this.plot.style.visibility='visible'
    this.proof.disabled=this.reverse.disabled=false
    this.save.disabled=!provisional
    if(this.review) this.review.disabled=provisional
    this.readout.textContent=provisional?'Preview · unranked':trial.id?'Saved · '+short(trial.id):'Geometric cut'
    this.legend.textContent=(this.mode.value==='Difference'?'Mint only TEM · Gold only predicted · ':'')+'Hatched red · unsupported'
    this.metrics.textContent=m ? (m.exclusion || 'Median |Δ| '+fmt(m.error)+' nm · '+m.measured+'/'+stations.length+' widths · Gap IoU '+fmt(m.iou)) :
      p.flags.filter(v=>v==='measured').length+' measured · '+p.gaps.length+' gap samples'
    if(target) crop(this.tem,this.acquired,null,this.layers,i)
    crop(this.pred,this.acquired || this.serial,{...this.data,threshold:this.ctx.job.plan.threshold},
         this.layers,i,this.mode.value,target?null:source.faces.findIndex(f=>f.z===0))
    Object.assign(this.geometry,{matrix:trial.matrix,pose:trial.pose,row:stations[i],centre:p.centres[i]})
    this.geometry.paint()
    this.sample.textContent=fmt(stations[i]-stations[0])+' nm · '+(target?'TEM '+width(target.features,i)+' · ':'')+
      'Predicted '+width(p,i)+(m?' · Δ '+fmt(m.residual[i])+' nm':'')
    chart(this.plot,stations,target?.features,p,i,index=>{
      if(index===this.index || this.plot.style.visibility==='hidden') return
      this.ctx.state.station=this.index=index
      this.draw()
      this.ctx.changed()
    })
  }
  face(name) {
    const {source}=this.data
    const index=source.faces.findIndex(f=>f.name===name)
    const f=source.faces[index]
    this.geometry.face=name
    this.geometry.paint()
    const body=panel('Source contour · '+source.name+' / '+name)
    crop(canvas(body,'Source crop'),this.serial,null,{raw:true,mask:true},null,'Acquired',index)
    el('p',fmt(f.z)+' nm · '+(f.supported?'Tracked contour':'Unsupported')+' · Shift '+f.shift.map(fmt).join(', ')+' px',body)
    button(body,'Open section',()=>{ $('panel').close(); this.ctx.selectObject(source,name) })
    describe(body,'Source coordinates',f)
  }
  details() {
    const body=panel('Trial details')
    const {trial,target,source}=this.data
    metadata(body,{'Run':this.ctx.job.id,'TEM':target?.id || '—','Patch':source.id,'Volume':source.volume,
                   'Relation':target?'Unpaired · morphological analogue':'Geometry only'})
    describe(body,'Cut and evidence',trial,true)
    describe(body,'Source geometry',source)
    if(target) describe(body,'Acquired interval',target)
  }
  async commit() {
    const body=panel('Save trial')
    const version=this.generation
    const reason=el('textarea','',body)
    reason.placeholder='Reason for this cut'
    const command=crypto.randomUUID()
    const save=button(body,'Save branch',async()=>{
      if(!reason.value.trim()) return reason.focus()
      save.disabled=true
      try {
        const result=await this.fetch('save',{trial:this.base.trial.id,pose:this.pose,reason:reason.value,command})
        if(version!==this.generation) return
        $('panel').close()
        this.selectTrial(result.trial.id)
      } finally { save.disabled=false }
    })
    save.className='primary'
    reason.focus()
  }
  async find() {
    const body=panel('TEM analogues')
    const status=el('p','Comparing the current cut…',body)
    const {source,trial}=this.data
    const result=await this.fetch('reverse',{batch:this.ctx.job.id,source:source.id,pose:trial.pose,command:crypto.randomUUID()})
    const valid=result.results.filter(r=>!r.metric.exclusion)
    status.textContent=valid.length+' eligible · '+result.results.length+' intervals'
    for(const r of result.results) {
      const target=results(this.ctx.job).targets.find(t=>t.id===r.target)
      button(body,target.name+' · '+score(r),()=>{ $('panel').close();this.selectTrial(r.trial) })
    }
  }
  judge() {
    const {trial}=this.base
    const earlier=this.search.judgments.filter(j=>j.actor==='researcher').at(-1)
    const body=panel('Record judgment · '+short(trial.id))
    const select=selection(body,'Disposition',['accepted','rejected','unresolved','investigate','alternative'].map(id=>({id,name:id})),null,'Choose disposition')
    const use=el('input','',body)
    use.placeholder='Named use for acceptance'
    const reason=el('textarea','',body)
    reason.placeholder='Reason or competing interpretation'
    if(earlier) el('p','Previous · '+earlier.disposition+' · '+earlier.reason,body)
    const command=crypto.randomUUID()
    const save=button(body,'Record decision',async()=>{
      if(!select.value) return select.focus()
      if(select.value==='accepted' && !use.value.trim()) return use.focus()
      if(!reason.value.trim()) return reason.focus()
      save.disabled=true
      try {
        await this.fetch('judge',{trial:trial.id,disposition:select.value,use:use.value.trim(),
          reason:reason.value.trim(),supersedes:earlier?.id,command})
        $('panel').close()
        this.ctx.state.tab='Judgments'
        this.selectTrial(trial.id)
      } finally {save.disabled=false}
    })
    save.className='primary'
  }
  list() {
    const {state,job,latest}=this.ctx
    const {links,judgments,trials}=this.search
    const byId=new Map(trials.map(t=>[t.id,t]))
    const tab=state.tab || tabs[0]
    this.history.replaceChildren()
    const nav=row(this.history)
    for(const name of tabs) {
      const b=button(nav,name,()=>{state.tab=name;this.list();this.ctx.changed()})
      b.setAttribute('aria-pressed',name===tab)
    }
    const list=el('div','',this.history)
    list.className='ledger'
    const trial=this.base.trial
    const reopen=(host,t,label)=>{
      const b=button(host,label,()=>this.selectTrial(t.id))
      b.setAttribute('aria-current',t.id===trial.id)
      b.title=t.id
      return b
    }
    if(job.parent) button(list,'Compare revisions',()=>this.compareRevisions())
    if(latest.id!==job.id && latest.parent===job.id)
      el('p','Earlier evidence · review against the revised run',list).className='caution'
    if(tab==='Candidates') {
      const explain=row(list)
      button(explain,'Why this match?',()=>this.why())
      button(explain,'What changed?',()=>this.effect())
      const linked=links.find(l=>l.source===trial.source)
      if(linked && linked.best!==trial.id) {
        reopen(explain,byId.get(linked.best),'Restore '+linked.name+' best')
      }
      for(const l of links) {
        const t=byId.get(l.best)
        const line=row(list)
        const image=canvas(line,l.name+' projection')
        this.fetch('trial/'+t.id).then(data=>{
          if(!image.isConnected) return
          const a=data.projection
          image.height=a.length; image.width=a[0].length
          const ctx=image.getContext('2d')
          a.forEach((r,y)=>r.forEach((v,x)=>{
            ctx.fillStyle=v==null?'#733d47':'rgba(250,190,102,'+v+')'
            ctx.fillRect(x,y,1,1)
          }))
        }).catch(()=>image.title='Projection unavailable')
        const b=reopen(line,t,(l.baseline?'#'+l.baseline:'×')+' '+l.name+' · '+pose(t)+' · '+score(t))
        if(l.source===trial.source) b.className='mint'
        const j=judgments.filter(j=>j.trials.includes(t.id)).at(-1)
        el('small',(l.previous?'Previously '+(l.previous_rank || '×')+' · ':'')+'Learned '+(l.learned || '—')+' · '+(j?.disposition || l.serial),line)
        const variants=l.trials.map(id=>byId.get(id))
        const select=selection(line,'Poses '+l.name,variants.map(v=>({id:v.id,name:pose(v)+' · '+score(v)+(l.ties.includes(v.id)?' · tied best':'')})),l.trials.includes(trial.id)?trial.id:null,variants.length+' poses')
        select.onchange=()=>{if(select.value)this.selectTrial(select.value)}
      }
    } else if(tab==='Experiments') {
      const filter=row(list)
      const actors=[...new Set(trials.map(t=>t.actor))].map(id=>({id,name:id}))
      const actor=selection(filter,'Trial actor',actors,actors.some(a=>a.id===state.actor)?state.actor:null,'All actors')
      actor.onchange=()=>{state.actor=actor.value;this.list();this.ctx.changed()}
      const source=selection(filter,'Trial patch',links.map(l=>({id:l.name,name:l.name})),links.some(l=>l.name===state.trialPatch)?state.trialPatch:null,'All patches')
      source.onchange=()=>{state.trialPatch=source.value;this.list();this.ctx.changed()}
      for(const t of trials) {
        if ((actor.value && actor.value!==t.actor) || (source.value && source.value!==t.name)) continue
        const line=row(list)
        reopen(line,t,t.name+' · '+pose(t)+' · '+score(t))
        el('small',t.actor+' · '+short(t.id),line)
      }
      const selected=list.querySelector('[aria-current=true]')
      if (selected) list.scrollTop=selected.offsetTop-list.offsetTop-45
    } else {
      for(const j of judgments) {
        const item=el('article','',list)
        el('strong',j.actor+' · '+j.disposition+(j.use?' · '+j.use:''),item)
        el('p',j.reason,item)
        const prior=judgments.find(prev=>prev.id===j.supersedes)
        if(prior)el('small','Previous · '+prior.disposition+' · '+prior.reason,item)
        for(const id of j.trials) if(byId.has(id)) reopen(item,byId.get(id),'Open '+short(id))
        describe(item,'Evidence · '+new Date(j.created*1000).toLocaleString(),j)
      }
    }
  }
  async compareRevisions() {
    const {job,key}=this.ctx
    const body=panel('Compare revisions · '+this.summary.name)
    const previous=await api('/api/'+key+'/join?batch='+job.parent)
    const prior=previous.result.summaries.find(s=>s.name===this.summary.name)
    if(!prior) return el('p','Earlier target unavailable',body)
    const before=await this.fetch('search/'+prior.search)
    const edit=job.plan.edit
    if(edit) describe(body,'Source correction',edit,true)
    if(job.plan.withhold) el('p','Withheld patch · '+job.plan.withhold,body)
    const pairs=el('div','',body)
    pairs.className='comparison'
    for(const [label,run,item,search] of [['Earlier',previous,prior,before],['Current',job,this.summary,this.search]]) {
      const col=el('div','',pairs)
      el('strong',label+' · '+short(run.id),col)
      const id=item.trial
      if (id) {
        const data=await this.fetch('trial/'+id)
        const image=canvas(col,'Projection · '+label)
        const object=await this.object('object',data.target.id)
        crop(image,object,{...data,threshold:run.plan.threshold},this.layers,this.index,'Occupancy')
        const link=el('a',data.source.name+' · '+pose(data.trial),col)
        link.href='/?'+new URLSearchParams({collection:key,batch:run.id,view:'virtual',trial:id})
        el('p',score(data.trial),col)
      } else el('p','No eligible cut',col)
      el('p','Review position · '+(item.positions?.refined ?? '—'),col)
      for(const l of search.links) {
        el('div',(l.baseline || '×')+' · '+l.name+' · '+l.serial,col)
      }
      for (const j of search.judgments) {
        el('p',j.actor+' · '+j.disposition+' · '+j.reason,col)
        if (j.actor==='researcher' && j.trials.length) {
          const link=el('a','Open cited trial',col)
          link.href='/?'+new URLSearchParams({collection:key,batch:run.id,view:'virtual',trial:j.trials[0]})
          if(run===previous) el('small','Earlier evidence · needs review',col)
        }
      }
    }
  }
  why() {
    const body=panel('Why this match?')
    const {decision,followup}=this.summary
    const {trials,links}=this.search
    const link=links.find(l=>l.source===this.base.source.id)
    const other=links.find(l=>l.baseline && l!==link)
    for(const item of [link,other].filter(Boolean)) {
      const t=trials.find(t=>t.id===item.best)
      button(body,item.name+' · '+pose(t)+' · '+score(t),()=>{$('panel').close();this.selectTrial(t.id)})
      metadata(body,{'Baseline':item.baseline,'Learned':item.learned,'Serial support':item.serial,
        'Tied poses':item.ties.length,'Gap IoU':fmt(t.metric.iou),'Previous link':item.previous || '—'})
      describe(body,'Score contributions',t.metric.contributions || t.metric.exclusion,true)
    }
    if(followup) {
      const t=trials.find(t=>t.id===followup)
      const parent=trials.find(t=>t.id===decision.parent)
      el('p',decision.distinction+' · '+decision.choice.expected,body)
      el('p','Parent '+score(parent)+' → '+score(t),body)
      button(body,'Open parent',()=>{$('panel').close();this.selectTrial(parent.id)})
      button(body,'Agent · '+t.name+' · '+score(t),()=>{$('panel').close();this.selectTrial(t.id)})
    }
    describe(body,'Agent request',decision)
    describe(body,'Ordering',this.summary.orders)
  }
  effect() {
    const body=panel('What changed?')
    const {positions,votes}=this.summary
    if(positions) metadata(body,{'TEM only':positions.TEM,'Baseline':positions.baseline,'Learned':positions.learned,
                                'Refined':positions.refined,'Shuffled':positions.shuffled})
    else el('p','No interruption review position recorded.',body)
    el('p','Acquired widths are unchanged. Serial evidence is from unpaired tissue.',body)
    for(const name of this.summary.orders.refined.slice(0,3)) {
      const l=this.search.links.find(l=>l.name===name)
      button(body,name+' · '+l.serial,()=>{$('panel').close();this.selectTrial(l.best)})
    }
    if(this.summary.followup) button(body,'Agent follow-up',()=>{$('panel').close();this.selectTrial(this.summary.followup)})
    describe(body,'Support votes',votes,true)
    describe(body,'Effects',this.search.effects)
  }
  async activity() {
    const body=panel('Search activity')
    const {summary}=this
    const controls=row(body)
    const live=el('div','',body)
    const feed=el('div','',body)
    const job=this.ctx.job
    let cursor=0,following=false,shown
    const refresh=async()=>{
      if(!following || !live.isConnected) return
      // This second view never binds to the researcher's cut, camera or drafts.
      const current=await api('/api/'+this.ctx.key+'/join?batch='+job.id)
      if(!following || !live.isConnected) return
      const searches=results(current).summaries
      const last=searches.findLast(s=>s.followup)
      const selected=current.state==='completed' && summary ? summary : last
      live.querySelector('p').textContent=current.state+' · '+current.stage
      if(!selected || selected.followup===shown) return
      const data=await this.fetch('trial/'+selected.followup)
      const observation=await this.object('object',data.target.id)
      if(!following || !live.isConnected) return
      shown=selected.followup
      const old=live.querySelector('article')
      old?.remove()
      const card=el('article','',live)
      el('strong',data.trial.actor+' · '+selected.name+' / '+data.source.name,card)
      const pair=el('div','',card)
      pair.className='comparison'
      const layers={raw:true,mask:true,edges:true}
      crop(canvas(pair,'Agent target'),observation,null,layers)
      crop(canvas(pair,'Agent projection'),observation,{...data,threshold:current.plan.threshold},layers,null,'Occupancy')
      el('p',pose(data.trial)+' · '+score(data.trial),card)
      el('p',selected.decision.distinction,card)
      button(card,'Open agent trial',()=>{
        $('panel').close()
        this.selectTrial(selected.followup)
      })
    }
    if(job.id && (job.state!=='completed' || (summary ? summary.followup : results(job).summaries.some(s=>s.followup)))) {
      const follow=button(controls,'Follow agent',async()=>{
        following=!following
        follow.textContent=following?'Return to my view':'Follow agent'
        if(!following) {
          $('panel').close()
          return
        }
        el('p','Waiting for a recorded follow-up…',live)
        await refresh()
      })
    }
    button(controls,'Run controls',this.ctx.showRun)
    if(summary) describe(live,summary.name+' · '+summary.decision.status,summary.decision)
    const update=async()=>{
      const events=await this.fetch('events?after='+cursor)
      if(!feed.isConnected || !$('panel').open) return
      for(const event of events) {
        cursor=event.sequence
        if(event.payload.batch!==job.id) continue
        const item=describe(feed,event.actor+' · '+event.kind,event.payload)
        feed.prepend(item)
      }
      if(following && events.length) await refresh()
      this.eventTimer=setTimeout(()=>update().catch(e=>notify(e.message)),2000)
    }
    await update()
  }
}
