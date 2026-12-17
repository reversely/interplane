// Orthographic view of the source traces. The numerical section uses
// a signed-distance volume. This ruled mesh visualizes station correspondence.
const clamp = (x, a, b) => Math.max(a, Math.min(b, x))
const distance = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1])
const mint = '#87f5d3', gold = '#ffc16e', muted = '#a4b6c6', warn = '#ffada5'
const rad = Math.PI / 180

// Match scipy gaussian_filter1d(sigma=1, mode='reflect') then np.gradient.
// Coordinates are along and across the selected anchor and in serial depth, in nm.
function localFrame(anchor, station, pitch) {
  const last = anchor.length - 1
  function smooth(k) {
    const out = [0,0]
    for (let i=-4; i<=4; i++) {
      const j = ((k+i)%(2*anchor.length)+2*anchor.length)%(2*anchor.length)
      const p = anchor[j>last ? 2*last-j+1 : j]
      const w = Math.exp(-i*i/2)
      out[0] += p[0]*w
      out[1] += p[1]*w
    }
    return out
  }
  const a=smooth(Math.max(0,station-1)), b=smooth(Math.min(last,station+1))
  const len=distance(a,b)
  const tx=(b[0]-a[0])/len, ty=(b[1]-a[1])/len
  const [x0,y0]=anchor[station]
  return ([x,y], [dx,dy], z) => {
    const u=(x+dx-x0)*pitch, v=(y+dy-y0)*pitch
    return [tx*u+ty*v,ty*u-tx*v,z]
  }
}

export function geometry(canvas, {
  traces, shifts, pose, face, selection, anchorTrace, faces, pitch, poseFields,
  rotation=[-.58,.52], onRotate, onPose, onStation
}) {
  const g=canvas.getContext('2d'), station=pose.station
  const first=Math.max(0,station-25), end=Math.min(anchorTrace.length,station+26)
  const active=faces.indexOf(face), omit=faces.indexOf(pose.omit)
  const anchor=faces.indexOf(pose.anchor), last=faces.length-1
  if(anchor<0 || !(pitch>0) || !(pose.ribbon>0)) throw new Error('Select a calibrated anchor and ribbon width')
  const frame=localFrame(anchorTrace, station, pitch)
  const rows=traces.map((trace,i)=>{
    const delta=shifts[i].map((v,k)=>v-shifts[anchor][k])
    return trace.slice(first,end).map(p=>frame(p,delta,(i-anchor)*pose.spacing))
  })
  let [az,el]=rotation, {angle,depth}=pose
  let W,H, scale, centre, handles, projected, drag, hover
  const signal=new AbortController()
  const listen=(event,fn)=>canvas.addEventListener(event,fn,{signal:signal.signal})
  const previous=[canvas.style.touchAction,canvas.style.cursor]
  canvas.style.touchAction='none'
  canvas.style.cursor='grab'

  function path(points, stroke, width=1, fill=null, dash=[]) {
    g.beginPath()
    for (const [x,y] of points) g.lineTo(x,y)
    if (fill) {
      g.closePath()
      g.fillStyle=fill
      g.fill()
    }
    if (stroke) {
      g.lineWidth=width
      g.strokeStyle=stroke
      g.setLineDash(dash)
      g.stroke()
      g.setLineDash([])
    }
  }
  function text(x,y,value,color=muted,align='left',bold=false) {
    g.textAlign=align
    g.font=(bold?'650 ':'500 ')+'12px Instrument, system-ui, sans-serif'
    g.lineWidth=3
    g.strokeStyle='#0b1119'
    g.strokeText(value,x,y)
    g.fillStyle=color
    g.fillText(value,x,y)
  }
  function dot([x,y],r,color) {
    g.beginPath()
    g.arc(x,y,r,0,Math.PI*2)
    g.fillStyle=color
    g.fill()
    g.lineWidth=1.7
    g.strokeStyle='#08141c'
    g.stroke()
  }
  function draw() {
    if (!W || !H) return
    g.lineJoin='round'
    g.lineCap='round'
    g.textBaseline='middle'
    const sa=Math.sin(az), ca=Math.cos(az), se=Math.sin(el), ce=Math.cos(el)
    const s=Math.sin(angle*rad), c=Math.cos(angle*rad)
    const plane=(u,v,w=0)=>[v,u*c-w*s,depth+u*s+w*c]
    const square=w=>[plane(400,-200,w),plane(400,200,w),plane(-400,200,w),plane(-400,-200,w)]
    const view=([t,n,z])=>{
      const d=-sa*t+ca*n
      return [ca*t+sa*n, -ce*z-se*d, ce*d-se*z]
    }
    const half=pose.slab/2
    if (!drag || drag.mode==='rotate') {
      const hull=[...rows.flat(),...square(half),...square(-half)].map(view)
      const limits=[0,1].map(i=>{
        const vals=hull.map(p=>p[i])
        return [Math.min(...vals), Math.max(...vals)]
      })
      scale=Math.min(...limits.map(([lo,hi],i)=>Math.max(20,(i?H-100:W-102))/(hi-lo)))
      centre=limits.map(([lo,hi],i)=>(i?H:W)/2-scale*(lo+hi)/2)
    }
    const project=p=>{
      const [x,y,d]=view(p)
      return [centre[0]+scale*x,centre[1]+scale*y,d]
    }
    projected=rows.map(row=>row.map(project))
    const back=g.createRadialGradient(W/2,H*.46,0,W/2,H*.46,Math.max(W,H)*.63)
    back.addColorStop(0,'#142531')
    back.addColorStop(1,'#080e15')
    g.fillStyle=back
    g.fillRect(0,0,W,H)
    const base=square(-half).map(project), top=square(half).map(project)
    if (half) {
      path(base,'#ffc16e88',1,'#ffbe531a',[4,3])
      for(let i=0;i<4;i++) path([base[i],top[i]],'#ffca7e85')
    }

    // Far-to-near painter order with translucent contour overlays.
    const patches=[]
    for(let i=0;i<last;i++){
      if (i===omit || i+1===omit) continue
      for(let j=1;j<end-first;j++){
        const p=[projected[i][j-1],projected[i][j],projected[i+1][j],projected[i+1][j-1]]
        const a=rows[i][j-1], b=rows[i][j], d=rows[i+1][j]
        const k=(b[1]-a[1])/Math.max(1,Math.hypot(b[0]-a[0],b[1]-a[1]))
        const light=clamp(.18+.09*i-.19*k+.15*(d[1]-b[1])/pose.spacing,0,1)
        const color=`rgb(${21+32*light},${93+93*light},${89+67*light})`
        patches.push({p,color,d:p.reduce((sum,q)=>sum+q[2],0)})
      }
    }
    for (const {p,color} of patches.sort((a,b)=>b.d-a.d)) path(p,color,.9,color)
    for (let j=0;j<end-first;j++) {
      const marked=j===station-first
      if (!marked && (j+first)%5) continue
      for (let i=0;i<last;i++) {
        if(i===omit || i+1===omit) continue
        path([projected[i][j],projected[i+1][j]],marked?'#e1fff9aa':'#a1ffe239',marked?1.6:1)
      }
    }
    projected.forEach((row,i)=>{
      if (i===omit) {
        path(row,warn,1.3,null,[4,5])
        return
      }
      path(row,i===active?mint:'#91f8d7b0',i===active?2.4:1.1)
      if(selection?.view===faces[i]) {
        const {x,y,w,h}=selection
        traces[i].slice(first,end).forEach(([u,v],j)=>{
          if(u>=x && u<x+w && v>=y && v<y+h) dot(row[j],2.8,'#b6c9ff')
        })
      }
    })
    if(anchor!==omit){
      const [along,normal,z]=rows[anchor][station-first]
      const span=[-1,1].map(sign=>project([along,normal+sign*pose.ribbon/2,z]))
      path(span,'#fff',2)
      for(const p of span) dot(p,2.5,'#fff')
    }
    if(half) path(top,'#ffd08999',1,'#ffb43121')
    const mid=square(0).map(project)
    path(mid,gold,1.6,'#ffb1322b')
    path([plane(400,0),plane(-400,0)].map(project),'#ffe0aa99',1,null,[4,4])
    path([plane(0,200),plane(0,-200)].map(project),'#ffe0aa99',1,null,[4,4])
    for (let i=0;i<faces.length;i++) {
      if(i!==omit) dot(projected[i][station-first],i===active?4.5:2.6,i===active?'#ffffff':mint)
    }
    if(hover?.station!=null) dot(projected[hover.row][hover.station-first],5,'#fff')

    // Endpoint labels fan out to keep adjacent planes distinct when nearly edge-on.
    const labels=[...new Set([0,last,anchor,active,omit])].filter(i=>i>=0 && i<=last).map(i=>{
      const r=projected[i]
      const p=r[0][0]<=r.at(-1)[0]?r[0]:r.at(-1)
      return {i,p,y:p[1]}
    }).sort((a,b)=>a.y-b.y)
    for(let j=1;j<labels.length;j++) labels[j].y=Math.max(labels[j].y,labels[j-1].y+17)
    const excess=Math.max(0,labels.at(-1).y-(H-37))
    for(const {i,p,y} of labels){
      const color=i===omit?warn:i===active?mint:muted
      const x=Math.max(33,p[0]-16)
      path([p,[x+3,y-excess]],color,.9)
      text(x,y-excess,'S'+faces[i],color,'right',i===active)
    }

    handles={angle:mid[0],depth:mid[2]}
    // At edge-on views pick the other diagonal if both corner grips coincide.
    if(distance(mid[0],mid[2])<45) handles={angle:mid[1],depth:mid[3]}
    for(const [name,[x,y]] of Object.entries(handles)){
      const lit=hover?.mode===name || drag?.mode===name
      const r=lit?8:6
      if(name==='angle') dot([x,y],r,lit?'#fff0c5':gold)
      else path([[x-r-1,y],[x,y-r-1],[x+r+1,y],[x,y+r+1]],'#10141d',1.7,lit?'#fff0c5':gold)
      const up=y<(handles.angle[1]+handles.depth[1])/2
      const value=name==='angle'?`Tilt  ${angle}°`:`Depth  ${depth} nm`
      text(clamp(x,52,W-52),clamp(y+(up?-19:19),36,H-35),value,gold,'center',true)
    }
    text(14,18,`S${pose.anchor}  ·  #${station}  ·  ${pose.ribbon} nm ribbon`,mint,'left',true)
    text(W-14,18,omit>=0?`S${pose.omit} omitted  ·  unsupported`:`${pose.slab} nm slab`,omit>=0?warn:gold,'right')
    const nm=[50,100,200,500,1000].find(n=>n*scale>=44) || 1000
    path([[14,H-20],[14,H-15],[14+nm*scale,H-15],[14+nm*scale,H-20]],muted,1.4)
    text(21+nm*scale,H-17,`${nm} nm`)
    const hint=hover?.station!=null?`Select station ${hover.station}`:
      drag?.mode==='rotate'?'Rotating view':W<430?'Drag to orbit':'Drag to orbit  ·  Drag gold handles to cut'
    text(W-14,H-17,hint,muted,'right')
  }


  function mouse(e) {
    const rect=canvas.getBoundingClientRect()
    return [e.clientX-rect.left,e.clientY-rect.top]
  }
  function pick(p) {
    for (const [mode,q] of Object.entries(handles)) if(distance(p,q)<=14) return {mode}
    let hit={mode:'rotate'}, nearest=10
    projected.forEach((row,i)=>{
      if(i===omit) return
      row.forEach((q,j)=>{
        const d=distance(q,p)
        if(d<nearest) {
          hit={mode:'rotate',row:i,station:first+j}
          nearest=d
        }
      })
    })
    return hit
  }
  listen('pointerdown',e=>{
    if(!handles || e.button!==0 || drag) return
    const p=mouse(e)
    canvas.setPointerCapture(e.pointerId)
    drag={...pick(p),id:e.pointerId,p,az,el,angle,depth}
    hover=null
    canvas.style.cursor=drag.mode==='rotate'?'grabbing':'ns-resize'
    draw()
  })
  listen('pointermove',e=>{
    if (!handles) return
    const p=mouse(e)
    if(!drag){
      const hit=pick(p)
      if(hover?.mode===hit.mode && hover?.station===hit.station && hover?.row===hit.row) return
      hover=hit
      canvas.style.cursor=hit.mode!=='rotate'?'ns-resize':hit.station!=null?'pointer':'grab'
      draw()
      return
    }
    if(e.pointerId!==drag.id || (!drag.moved && distance(p,drag.p)<3)) return
    drag.moved=true
    const dx=p[0]-drag.p[0], dy=p[1]-drag.p[1]
    if (drag.mode==='angle') {
      angle=clamp(Math.round(drag.angle-dy*90/Math.max(60,400*scale)),
                  poseFields.angle.minimum,poseFields.angle.maximum)
    } else if (drag.mode==='depth') {
      depth=clamp(Math.round(drag.depth-dy/(scale*Math.cos(el))),
                  poseFields.depth.minimum,poseFields.depth.maximum)
    } else {
      az=drag.az+dx*.009
      el=clamp(drag.el+dy*.008,-1.36,1.36)
      onRotate?.([az,el])
    }
    draw()
  })
  function release(e,cancelled) {
    if (!drag || drag.id!==e.pointerId) return
    const prior=drag
    drag=null
    canvas.style.cursor='grab'
    if(canvas.hasPointerCapture(e.pointerId)) canvas.releasePointerCapture(e.pointerId)
    if(cancelled) {
      angle=prior.angle
      depth=prior.depth
    }
    draw()
    if(cancelled) return
    if(!prior.moved && prior.station!=null) onStation?.(prior.station)
    if(angle!==prior.angle || depth!==prior.depth) onPose?.({...pose,angle,depth})
  }
  listen('pointerleave',()=>{
    if (!drag && hover) {
      hover=null
      draw()
    }
  })
  listen('pointerup',e=>release(e,false))
  listen('pointercancel',e=>release(e,true))
  listen('lostpointercapture',e=>release(e,true))
  function resize(){
    W=canvas.clientWidth
    H=canvas.clientHeight
    const ratio=Math.min(3,window.devicePixelRatio||1)
    canvas.width=Math.round(W*ratio)
    canvas.height=Math.round(H*ratio)
    g.setTransform(ratio,0,0,ratio,0,0)
    draw()
  }
  const observer=new ResizeObserver(resize)
  observer.observe(canvas)
  resize()
  return ()=>{
    observer.disconnect()
    signal.abort()
    if(drag && canvas.hasPointerCapture(drag.id)) canvas.releasePointerCapture(drag.id)
    ;[canvas.style.touchAction,canvas.style.cursor]=previous
  }
}
