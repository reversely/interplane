import {el,tones} from './ui.js'
import {clamp} from './viewer.js'

export const fmt = v => Number.isFinite(v) ? String(+v.toFixed(2)) : '—'
export const width = (f,i) => f.widths[i] == null ? f.flags[i] : fmt(f.widths[i])+' nm'
export function edges(f,i) {
  if (f?.widths[i] == null) return []
  return [-1,1].map(sign=>f.centres[i]+sign*f.widths[i]/2)
}
export function button(parent,text,click) {
  const node = el('button',text,parent)
  node.onclick = async()=>{ try {await click()} catch(e) { const p = el('p',e.message,parent);p.className='error' } }
  return node
}
export function selection(parent,label,options,id,hint) {
  const node = el('select','',parent)
  node.setAttribute('aria-label',label)
  if (hint) node.add(new Option(hint,''))
  for (const o of options) node.add(new Option(o.name,o.id))
  node.value = id || ''
  return node
}
export function toggle(parent,label,value,change) {
  const node=el('label','',parent)
  const check=el('input','',node)
  check.type='checkbox'
  check.checked=value
  check.onchange=()=>change(check.checked)
  el('span',label,node)
  return check
}
export function describe(parent,label,data,open=false) {
  const details=el('details','',parent)
  el('summary',label,details)
  el('pre',JSON.stringify(data,null,2),details)
  details.open=open
  return details
}

export function canvas(parent,label) {
  const node=el('canvas','',parent)
  node.setAttribute('aria-label',label)
  node.className='image'
  return node
}

// Render in local nanometres. Rows are acquired stations, columns follow the
// actual trial pitch. Unsupported samples stay distinct from empty membrane.
export function crop(node,object,cut,layers,index,mode='Acquired',face=null) {
  const {crop_pixel:pixel,stations}=object
  const raw=face==null?object.raw:object.raw[face]
  const mask=face==null?object.mask:object.mask[face]
  const r=object.record
  const rows=raw.length, cols=raw[0].length
  const sz=2
  node.width=cols*sz
  node.height=rows*sz
  const ctx=node.getContext('2d')
  const image=ctx.createImageData(cols,rows)
  const projection=cut?.projection
  const dx=cut?.trial.pose.pixel
  const predicted=mode!=='Acquired'
  const d=stations[1]-stations[0]
  for(let y=0;y<rows;y++) {
    const j=Math.round(((y-(rows-1)/2)*pixel-stations[0])/d)
    for(let x=0;x<cols;x++) {
      let value=layers.raw ? raw[y][x] : 16
      let rgb=[value,value,value]
      if (layers.mask && mask[y][x]) rgb=[value*.42,135+value*.4,108+value*.42]
      if(predicted) {
        const i=Math.round((x-(cols-1)/2)*pixel/dx+(projection[0].length-1)/2)
        if(mode!=='Overlay') rgb=[13,20,26]
        if (projection[j] && i>=0 && i<projection[j].length) {
          const occupancy=projection[j][i]
          if(occupancy==null) rgb=(x+y)%6<3?[103,61,72]:[60,39,46]
          else if(mode==='Difference') {
            const a=!!mask[y][x],b=occupancy>=cut.threshold
            rgb=a===b?(a?[159,166,172]:[17,23,28]):a?[81,217,189]:[255,174,78]
          } else if(mode==='Overlay') {
            if(occupancy>=cut.threshold) rgb=[255,170+value*.2,65]
          } else {
            const o=mode==='Mask'?Number(occupancy>=cut.threshold):occupancy
            rgb=[22+233*o,30+161*o,39+68*o]
          }
        }
      }
      image.data.set([...rgb,255],(y*cols+x)*4)
    }
  }
  const tmp=document.createElement('canvas')
  tmp.width=cols;tmp.height=rows;tmp.getContext('2d').putImageData(image,0,0)
  ctx.imageSmoothingEnabled=false
  ctx.drawImage(tmp,0,0,node.width,node.height)
  ctx.translate(node.width/2,node.height/2)
  ctx.scale(sz/pixel,sz/pixel)
  const profile=predicted ? cut.trial.profile : r.features
  if(!profile) return
  for (const [i,y] of stations.entries()) {
    if(layers.edges) {
      ctx.fillStyle=predicted?'#fff4cc':'#83fada'
      for(const x of edges(profile,i)) ctx.fillRect(x-pixel/2,y-d/2,pixel,d)
      if(profile.gaps.includes(i)) {
        ctx.fillStyle='#fc869f'
        ctx.fillRect(-cols*pixel*.45,y-d/2,15,d)
      }
    }
    if (i===index && layers.ray) {
      const ends=edges(profile,i)
      ctx.fillStyle='#ffffff77'
      ctx.fillRect(-cols*pixel/2,y-1.5,cols*pixel,3)
      ctx.fillStyle='#fff'
      if(ends.length) ctx.fillRect(ends[0],y-2.5,ends[1]-ends[0],5)
    }
  }
}

export function chart(node,stations,acquired,predicted,index,onSelect) {
  const w=node.width=1000,h=node.height=184
  const ctx=node.getContext('2d')
  const profiles=[acquired,predicted]
  const high=Math.max(1,...profiles.flatMap(p=>p?.widths||[]))
  const x=i=>85+i*(w-133)/(stations.length-1)
  const y=v=>h-42-(h-60)*v/high
  ctx.font='20px Consolas,monospace'
  for(const v of [0,high/2,high]) {
    ctx.fillStyle='#a8bac4'
    ctx.fillText(fmt(v),2,y(v)+6)
    ctx.fillStyle='#35414a'
    ctx.fillRect(x(0),y(v),w-120,1)
  }
  stations.forEach((v,i)=>{
    if (i%5===0) {
      ctx.fillStyle='#a8bac4'
      ctx.fillText(String(v-stations[0]),x(i)-10,h-8)
    }
    if (i===index) {ctx.fillStyle='#ffffff66';ctx.fillRect(x(i)-1,5,2,h-42)}
  })
  profiles.forEach((p,k)=>{
    if(!p) return
    ctx.fillStyle=ctx.strokeStyle=tones[k*2]
    ctx.lineWidth=3
    ctx.beginPath()
    p.widths.forEach((v,i)=>{
      if(v==null) {
        ctx.fillText(p.gaps.includes(i)?'×':'·',x(i)-5,132-19*k)
        return
      }
      if (p.widths[i-1]==null) ctx.moveTo(x(i),y(v))
      else ctx.lineTo(x(i),y(v))
      ctx.fillRect(x(i)-3,y(v)-3,6,6)
    })
    ctx.stroke()
  })
  node.tabIndex=0
  const select=i=>onSelect(clamp(i,0,stations.length-1))
  node.onpointermove=node.onclick=e=>select(Math.round((e.offsetX*w/node.clientWidth-85)*(stations.length-1)/(w-133)))
  node.onkeydown=e=>{
    if (['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.stopPropagation();e.preventDefault()
      select(index+(e.key==='ArrowLeft'?-1:1))
    }
  }
}