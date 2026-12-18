import {$,api,el,panel,notify} from './ui.js'
import {Geometry} from './geometry.js'
import {fmt,button,selection,toggle,describe,canvas,crop,chart,width,edges} from './plots.js'
import {results} from './workbench.js'

function correct(ctx,object,index) {
  const serial=!!object.faces
  const {job,state,commission}=ctx
  const body=panel('Correct intercept · '+object.name)
  const edit=serial ? {source:object.id,face:state.plane} : {target:object.id}
  const station=selection(body,'Station',job.plan.stations.map((v,i)=>({id:String(i),name:'Station '+(i+1)+' · '+v+' nm'})),String(index))
  const inputs=['Left edge · nm','Right edge · nm'].map(label=>{
    const input=el('input','',el('label',label,body))
    Object.assign(input,{type:'number',step:'any',required:true})
    return input
  })
  station.onchange=()=>{
    const ends=edges(object.features,+station.value)
    inputs.forEach((v,i)=>v.value=ends[i]??'')
  }
  station.onchange()
  button(body,'Review correction',()=>{
    if(!inputs.every(v=>v.reportValidity())) return
    commission({parent:job.id,edit:{...edit,row:+station.value,left:+inputs[0].value,right:+inputs[1].value}})
  })
  if(serial) button(body,'Reject contour link',()=>commission({parent:job.id,edit:{...edit,delta:0}}))
}

export function inspectNative(ctx) {
  const {state,job,key,viewers,changed,selectObject,bench,navigate}=ctx
  const bar=$('objects'),side=$('inspector')
  bar.replaceChildren()
  side.replaceChildren()
  const serial=state.environment==='serial'
  const options=serial ? results(job).sources : results(job).targets.filter(t=>t.field===state.active)
  const object=options.find(t=>t.id===(serial?state.patch:state.interval))
  const face=object?.faces?.find(f=>f.name===state.plane)
  const frame=face?.frame || object?.frame
  const layers=state.layers ||= {pixels:true,edges:true,intercepts:true,gaps:true,interval:true}
  const invalidate=()=>{changed();viewers.forEach(v=>v.invalidate())}
  const base='/api/'+key+'/join/'
  let index=state.station ?? Math.floor((job.plan?.stations.length || 0)/2)
  let dead=false,geometry
  if(options.length) {
    const select=selection(bar,'Observation',options,object?.id,serial?'Choose a patch':'Choose an interval')
    select.onchange=()=>{
      const item=options.find(t=>t.id===select.value)
      if(item) selectObject(item,serial?state.plane:null)
      else {if(serial)state.patch=null;else state.interval=null;navigate(state.environment)}
    }
  }
  if(object) {
    button(bar,serial?'Create virtual section':'Investigate in 3D',()=>{
      if(serial) {state.cut={source:object.id};navigate('virtual')}
      else bench.selectTarget(object.id)
    }).className='primary'
    if(serial) toggle(bar,'Hold aligned position',state.track,v=>{state.track=v;changed()})
    if(job.state==='completed') button(bar,'Correct intercept',()=>correct(ctx,object,index))
    if(state.cut?.trial) button(bar,'Return to trial',()=>navigate('virtual'))
  }
  const masks=new Map()
  const hasMask=viewers.some(v=>results(job).predictions[v.record.name])
  const ensure=()=>{
    for (const v of viewers) {
      const name=v.record.name
      if(!layers.mask || !results(job).predictions[name] || masks.has(name)) continue
      const img=new Image()
      masks.set(name,img)
      img.onload=()=>{if(!dead)v.invalidate()}
      img.onerror=()=>{if(!dead)notify('Mask unavailable · '+name)}
      img.src=base+'mask/'+job.id+'/'+name
    }
  }
  for (const [k,title] of Object.entries({pixels:'Pixels',...(hasMask?{mask:'Segmentation'}:{}),
    ...(object ? {interval:'Region',...(!serial?{edges:'Edges',intercepts:'Intercepts',gaps:'Gaps'}:{})}:{})})) {
    toggle(bar,title,layers[k],v=>{layers[k]=v;state.raw=false;ensure();invalidate()})
  }
  ensure()
  for(const viewer of viewers) {
    viewer.events.paint=(c,x,y,z)=>{
      const img=masks.get(viewer.record.name)
      if(layers.mask && img?.naturalWidth) c.drawImage(img,x,y,img.width*z,img.height*z)
      if(!object || viewer.record.name!==state.active) return
      const xy=(u,v)=>frame.map(([a,b,t],i)=>(i?y:x)+(a*u+b*v+t+.5)*z)
      const line=(pts,color,w)=>{
        c.strokeStyle=color
        c.lineWidth=w
        c.beginPath()
        for(const pt of pts)c.lineTo(...xy(...pt))
        c.stroke()
      }
      if(layers.interval) {
        const rx=job.plan.transverse_nm/2, ry=job.plan.interval_nm/2
        line([[-rx,-ry],[rx,-ry],[rx,ry],[-rx,ry],[-rx,-ry]],'#b1baff',1.5)
      }
      if(serial)return
      const f=object.features
      job.plan.stations.forEach((v,i)=>{
        const ends=edges(f,i)
        if(layers.gaps && f.gaps.includes(i)) line([[-20,v],[20,v]],'#ff759b',3)
        if(!ends.length) return
        if(layers.intercepts) line(ends.map(u=>[u,v]),i===index?'#fff':'#ffffff66',i===index?3:1)
        if(layers.edges) for(const u of ends) line([[u,v-job.plan.spacing_nm/2],[u,v+job.plan.spacing_nm/2]],'#76e5c6',2)
      })
    }
  }
  side.hidden=!object
  if(object) {
    el('h2',object.name+(serial?' · Reconstruction':' · Mask measurements'),side)
    const note=el('p','',side)
    const load=async()=>{
      const data=await api(base+'object/'+object.id)
      if(dead)return
      if(serial) {
        note.textContent=(job.plan.assumed_step?'Assumed ':'')+object.spacing[0]+' nm step · z '+face.z+' nm · '+(face.supported?'Tracked':'Unsupported')+' · Shift '+face.shift.map(fmt).join(', ')+' px'
        const surface=await api(base+'surface/'+object.id)
        if(dead)return
        const graph=canvas(side,'Serial reconstruction')
        graph.classList.add('model')
        geometry=new Geometry(graph,surface,object,state.serialCamera ||= {},{changed,face:name=>selectObject(object,name)})
        geometry.face=face.name
        geometry.paint()
        el('small','Aligned crop · '+face.name,side)
        crop(canvas(side,'Aligned section'),data,null,{raw:true,mask:true},null,'Acquired',object.faces.indexOf(face))
      } else {
        const f=object.features
        const picture=canvas(side,'Measured boundaries')
        const graph=canvas(side,'Thickness along trace')
        const intensity=canvas(side,'Transverse intensity')
        const value=el('p','',side)
        const render=()=>{
          const stations=data.stations
          note.textContent='Apparent width · '+width(f,index)+' · '+f.gaps.length+' gap samples'
          crop(picture,data,null,{raw:true,mask:true,edges:true,ray:true},index)
          chart(graph,stations,f,null,index,i=>{
            if(i===index)return
            state.station=index=i
            render()
            invalidate()
          })
          const raw=data.raw[Math.round((data.raw.length-1)/2+stations[index]/data.crop_pixel)]
          intensity.width=raw.length*2;intensity.height=100
          const c=intensity.getContext('2d')
          c.strokeStyle='#c0d5e5';c.beginPath()
          raw.forEach((n,i)=>c.lineTo(i*2,98-n/255*96));c.stroke()
          c.fillStyle='#76e5c6'
          for(const x of edges(f,index)) c.fillRect(intensity.width/2+2*x/data.crop_pixel-1,0,2,100)
          const [a,b,d]=[index-1,index,index+1].map(i=>f.centres[i])
          const dy=job.plan.spacing_nm
          const k=[a,b,d].every(Number.isFinite)?(d-2*b+a)/dy**2/(1+((d-a)/(2*dy))**2)**1.5:null
          value.textContent='Distance '+(stations[index]-stations[0])+' nm · Edges '+(edges(f,index).map(fmt).join(' / ') || '—')+
            ' nm · Curvature '+(k==null?'—':fmt(k*1000))+' /µm'
        }
        render()
        el('small','Width by distance (nm) · Transverse intensity (display values) · Uncertainty uncalibrated',side)
        describe(side,'Station support and exclusions',f)
      }
      describe(side,'Revision and coordinates',object)
    }
    load().catch(e=>{note.textContent=e.message})
  }
  return ()=>{dead=true;geometry?.destroy()}
}
