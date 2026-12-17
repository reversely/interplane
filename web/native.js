const $=id=>document.getElementById(id)
const images=new Map()
export async function pixels(key){
 if(!images.has(key)){
  let img=new Image()
  img.src='/api/image/'+key
  images.set(key,img.decode().then(()=>{
   let c=document.createElement('canvas')
   c.width=img.width;c.height=img.height
   let g=c.getContext('2d',{willReadFrequently:true})
   g.drawImage(img,0,0)
   if(key.includes('-')){
    let a=g.getImageData(0,0,c.width,c.height)
    const col=key.endsWith('-mask')?[255,189,91,128]:[50,234,193,135]
    for(let i=0;i<a.data.length;i+=4)a.data.set(a.data[i]?[...col]:[0,0,0,0],i)
    g.putImageData(a,0,0)
   }
   return c
  }))
 }
 return images.get(key)
}
export function chart(canvas,lines,max,units,cursor=-1){
 const g=canvas.getContext('2d'),w=canvas.clientWidth,h=canvas.clientHeight
 if(!w||!h)return
 canvas.width=w*2;canvas.height=h*2;g.scale(2,2)
 const y=v=>h-20-(h-40)*v/max
 g.font='12px Instrument, sans-serif'
 for(const t of [0,.5,1]){
  g.fillStyle='#33404b';g.fillRect(54,y(t*max),w-69,1)
  g.fillStyle='#afbbc7';g.fillText(Math.round(t*max)+' '+units,8,y(t*max)+4)
 }
 for(const [i,line] of lines.entries()){
  g.strokeStyle=['#77ebce','#ffbd69','#a7bbff'][i];g.lineWidth=1.7
  g.setLineDash(i===2?[4,3]:[]);g.beginPath()
  let first=true
  line.forEach((v,j)=>{
   if(v===null){first=true;return}
   let u=54+j*(w-69)/(line.length-1)
   if(cursor===j){g.fillStyle='#fff';g.fillRect(u,10,1,h-20)}
   if(first)g.moveTo(u,y(v));else g.lineTo(u,y(v))
   first=false
  })
  g.stroke()
 }
}
export function viewer(s,cat,callbacks){
 const canvas=$('image'),g=canvas.getContext('2d')
 let scale=1,ox=0,oy=0,stamp=0,drag=null,selected=0
 const view=()=>s.tab==='serial'?s.face:s.view
 const clamp=(v,max)=>Math.max(0,Math.min(max-1,Math.round(v)))
 function coords(e){
  const r=canvas.getBoundingClientRect(),[,,w,h]=cat.fields[view()].crop
  return [clamp((e.clientX-r.left-ox)/scale,w),clamp((e.clientY-r.top-oy)/scale,h)]
 }
 function path(points,color,dash=[]){
  g.strokeStyle=color;g.setLineDash(dash);g.beginPath()
  for(const [x,y] of points)g.lineTo(x,y)
  g.stroke();g.setLineDash([])
 }
 const layers=['drawing','mask','trace','alternate','align']
 async function draw(){
  if($('native').hidden)return
  const id=++stamp,key=view(),serial=s.tab==='serial',meta=cat.fields[key]
  const [left,top,W,H]=meta.crop
  const img=await pixels(key)
  const layersOn=[]
  if(!serial&&s.mask)layersOn.push(await pixels(key+'-prediction'))
  if(!serial&&s.drawing)layersOn.push(await pixels(key+'-mask'))
  if(id!==stamp)return
  const w=canvas.clientWidth,h=canvas.clientHeight
  canvas.width=w*2;canvas.height=h*2;g.scale(2,2)
  scale=Math.min(w/W,h/H)*s.zoom
  ox=w/2-scale*s.cx;oy=h/2-scale*s.cy
  g.save();g.translate(ox,oy);g.scale(scale,scale)
  g.imageSmoothingEnabled=scale<2
  for(const a of [img,...layersOn])g.drawImage(a,0,0)
  g.lineWidth=2/scale
  if(serial){
   const pts=callbacks.trace(key)
   if(s.trace)path(pts,'#6af6d4')
   if(s.alternate&&s.proposal?.face===key){
    const changes=new Map(s.proposal.points.map(([i,x,y])=>[i,[x,y]]))
    const proposal=s.proposal.indices.map(i=>changes.get(i)||pts[i])
    path(proposal,'#b1baff',[6/scale,4/scale])
   }
   if(s.showRidge&&cat.independent){
    let segment=[]
    for(const xy of [...cat.independent.paths[key],null]){
     if(xy)segment.push(xy)
     else{if(segment.length>1)path(segment,'#ff938e',[9/scale,4/scale]);segment=[]}
    }
   }
   if(s.draft?.face===key){
    const d=s.draft.points
    path(pts.map(([u,v],i)=>d[i]||[u,v]),'#ffc26e')
   }
   if(s.cursorPoint?.face===key){
    const [x,y]=s.cursorPoint.xy
    path([[x-10,y],[x+10,y]],'#fff');path([[x,y-10],[x,y+10]],'#fff')
   }
   if(s.station!=null){const [x,y]=s.draft?.face===key&&s.draft.points[s.station]||pts[s.station]
   g.beginPath();g.arc(x,y,6/scale,0,2*Math.PI);g.fillStyle='#ffc16e';g.fill();g.strokeStyle='#22190b';g.stroke()}
  }
  let a=s.roi
  if(a?.view===key){
   g.strokeStyle='#ffcf7e';g.lineWidth=1.6/scale;g.strokeRect(a.x,a.y,a.w,a.h)
   g.fillStyle='#ffd486'
   for(const x of [a.x,a.x+a.w])for(const y of [a.y,a.y+a.h])g.fillRect(x-3/scale,y-3/scale,6/scale,6/scale)
   const y=a.y+Math.floor(a.h/2)
   path([[a.x,y],[a.x+a.w,y]],'#a1b8ff',[5/scale,3/scale])
   const values=gather(img,a)
   chart($('plot'),[values],255,'')
   $('profileInfo').textContent=values.length+' samples · '+((a.w-1)*meta.pitch).toFixed(1)+' nm · native Y '+(top+y)
   $('selection').textContent=a.w+' × '+a.h+' px'
  }else $('selection').textContent=serial&&s.station!=null?'Station '+s.station:''
  g.restore()
  let length=[10,20,50,100,200,500,1000,2000].filter(x=>x/meta.pitch*scale<112).pop()||10
  g.fillStyle='#101924df';g.fillRect(11,h-47,125,37);g.fillStyle='white';g.font='12px Instrument,sans-serif'
  g.fillText(length+' nm',19,h-30);g.fillRect(19,h-23,length/meta.pitch*scale,3)
  const o=$('overview'),ctx=o.getContext('2d')
  ctx.drawImage(img,0,0,o.width,o.height);ctx.strokeStyle='#ffd080';ctx.lineWidth=2
  ctx.strokeRect(-ox/scale*o.width/W,-oy/scale*o.height/H,w/scale*o.width/W,h/scale*o.height/H)
  $('zoom').textContent=s.zoom.toFixed(1)+'×'
  $('pitch').textContent=meta.pitch.toFixed(3)+' nm/px'
  $('readout').textContent='X '+(left+Math.round(s.cx))+' · Y '+(top+Math.round(s.cy))
  $('overview').hidden=s.zoom<=1
 }
 function gather(img,a){
  const d=img.getContext('2d').getImageData(a.x,a.y+Math.floor(a.h/2),a.w,1).data
  return Array.from({length:a.w},(_,i)=>d[i*4])
 }
 function controls(){
  const serial=s.tab==='serial'
  $('field').innerHTML=Object.entries(cat.fields).filter(([k])=>serial===cat.faces.includes(k)).map(([k,m])=>'<option value="'+k+'">'+(serial?'SBF-SEM · ':'TEM · ')+m.field+'</option>').join('')
  $('field').value=view()
  $('prev').disabled=view()===cat.faces[0];$('next').disabled=view()===cat.faces.at(-1)
  for(const id of ['prev','next','alignLabel'])$(id).hidden=!serial
  for(const id of layers){
   $(id).checked=s[id];$(id).disabled=id==='align'&&!s.pose
   $(id).parentElement.hidden=serial?['drawing','mask'].includes(id):!['drawing','mask'].includes(id)
  }
  for(const el of document.querySelectorAll('[data-tool]')){
   el.hidden=el.dataset.tool==='edit'&&(!serial||!s.pose)
   el.classList.toggle('on',s.tool===el.dataset.tool)
  }
  $('investigate').textContent='Investigate in 3D'
  canvas.style.cursor=s.tool==='pan'?'grab':'crosshair'
  draw().catch(e=>callbacks.notice(e.message))
 }
 function change(key){
  if(!cat.fields[key])return
  if(s.tab==='serial'){
   const p=callbacks.shifts()
   if(s.align){
    s.cx+=p[cat.faces.indexOf(s.face)][0]-p[cat.faces.indexOf(key)][0]
    s.cy+=p[cat.faces.indexOf(s.face)][1]-p[cat.faces.indexOf(key)][1]
   }
   s.face=key
  }else{
   s.view=key;s.cx=cat.fields[key].crop[2]/2;s.cy=cat.fields[key].crop[3]/2;s.zoom=1
  }
  s.roi=null
  callbacks.change()
 }
 $('field').onchange=e=>change(e.target.value)
 $('prev').onclick=()=>change(cat.faces[cat.faces.indexOf(s.face)-1])
 $('next').onclick=()=>change(cat.faces[cat.faces.indexOf(s.face)+1])
 for(const id of layers)$(id).onchange=()=>{s[id]=$(id).checked;callbacks.change()}
 for(const el of document.querySelectorAll('[data-tool]'))el.onclick=()=>{s.tool=el.dataset.tool;controls()}
 function zoom(f,u=canvas.clientWidth/2,v=canvas.clientHeight/2){
  let n=Math.min(32,Math.max(.65,s.zoom*f))
  s.cx+=(u-canvas.clientWidth/2)/scale*(1-s.zoom/n)
  s.cy+=(v-canvas.clientHeight/2)/scale*(1-s.zoom/n)
  s.zoom=n;callbacks.change()
 }
 $('less').onclick=()=>zoom(1/1.35);$('more').onclick=()=>zoom(1.35)
 $('zoom').onclick=()=>{const [,,w,h]=cat.fields[view()].crop;s.cx=w/2;s.cy=h/2;s.zoom=1;callbacks.change()}
 $('overview').onclick=e=>{const [,,w,h]=cat.fields[view()].crop;s.cx=w*e.offsetX/e.target.clientWidth;s.cy=h*e.offsetY/e.target.clientHeight;callbacks.change()}
 canvas.onwheel=e=>{e.preventDefault();zoom(e.deltaY>0?.87:1/.87,e.offsetX,e.offsetY)}
 canvas.onpointerdown=e=>{
  if(!e.isPrimary)return
  canvas.setPointerCapture(e.pointerId)
  drag={at:coords(e),x:e.clientX,y:e.clientY,cx:s.cx,cy:s.cy,tool:e.button===1?'pan':s.tool}
  if(drag.tool==='edit'){
   let [x,y]=drag.at,best=Infinity
   callbacks.trace(view()).forEach(([a,b],i)=>{const d=Math.hypot(a-x,b-y);if(d<best){best=d;selected=i}})
   s.station=selected
  }
 }
 function move(e){
  const [x,y]=coords(e),[left,top]=cat.fields[view()].crop
  $('readout').textContent='X '+(left+x)+' · Y '+(top+y)
  if(!drag)return
  if(drag.tool==='pan'){
   s.cx=drag.cx-(e.clientX-drag.x)/scale;s.cy=drag.cy-(e.clientY-drag.y)/scale
  }else if(drag.tool==='edit'){
   if(s.draft&&s.draft.face!==view()){callbacks.notice('Save or discard the existing path first.');return}
   s.draft??={face:view(),points:{},revision:callbacks.revision()}
   s.draft.points[selected]=[x,y]
  }else{
   const [u,v]=drag.at
   s.roi={view:view(),x:Math.min(u,x),y:drag.tool==='profile'?v:Math.min(v,y),w:Math.abs(x-u)+1,h:drag.tool==='profile'?1:Math.abs(y-v)+1}
  }
  draw()
 }
 canvas.onpointermove=move
 canvas.onpointerup=e=>{if(drag){move(e);drag=null;callbacks.change()}}
 canvas.onlostpointercapture=()=>drag=null
 canvas.onkeydown=e=>{
  if(e.key==='+'||e.key==='=')zoom(1.35)
  if(e.key==='-')zoom(.74)
  if(e.key==='ArrowRight'&&s.tab==='serial')$('next').click()
  if(e.key==='ArrowLeft'&&s.tab==='serial')$('prev').click()
 }
 new ResizeObserver(()=>draw()).observe(canvas)
 return {controls,draw}
}
