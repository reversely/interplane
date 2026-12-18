import {clamp} from './viewer.js'

const radians = degrees => degrees*Math.PI/180
const sub = (a,b) => a.map((v,i)=>v-b[i])
const cross = ([x,y,z],[u,v,w]) => [y*w-z*v,z*u-x*w,x*v-y*u]
const sum = (a,b) => a.map((v,i)=>v+b[i])
const scale = (a,s) => a.map(v=>v*s)

// Same y then x rotation as the scientific renderer. Only used during a drag.
function local(p) {
  const a=radians(p.angle), b=radians(p.tilt)
  const c=Math.cos(a), s=Math.sin(a), u=Math.cos(b), v=Math.sin(b)
  return [[c,0,-s,p.shift],[-v*s,u,-v*c,p.along],[u*s,v,u*c,p.depth]]
}
function square(x,y,z) {return [[-x,-y,z],[x,-y,z],[x,y,z],[-x,y,z]]}

export class Geometry {
  constructor(canvas,mesh,source,camera,events) {
    Object.assign(this,{canvas,mesh,source,camera,events})
    this.home = {yaw:-.48,pitch:.92,x:0,y:0,zoom:1,opacity:.8,mode:'Combined',planes:true}
    for(const [k,v] of Object.entries(this.home)) camera[k] ??= v
    this.resize = new ResizeObserver(()=>this.paint())
    this.resize.observe(canvas)
    canvas.onwheel = e=>{
      e.preventDefault()
      camera.zoom = clamp(camera.zoom*Math.exp(-e.deltaY*.0015),.2,10)
      this.paint()
      events.changed()
    }
    canvas.onpointerdown = e=>{
      canvas.setPointerCapture(e.pointerId)
      const hit = this.hit(e)
      if (hit?.face) return events.face(hit.face)
      this.drag = {mode: hit?.mode || (e.shiftKey || e.button===1 ? 'pan':'orbit'),
                   x:e.clientX,y:e.clientY,start:{...camera},pose:{...this.pose}}
    }
    canvas.onpointermove = e=>{
      const d=this.drag
      if (!d) {
        canvas.style.cursor=this.hit(e)?'pointer':'grab'
        return
      }
      const dx=e.clientX-d.x, dy=e.clientY-d.y
      if (d.mode==='orbit') Object.assign(camera,{yaw:d.start.yaw+dx*.011,pitch:d.start.pitch+dy*.011})
      else if (d.mode==='pan') Object.assign(camera,{x:d.start.x+dx,y:d.start.y+dy})
      else {
        const delta = d.mode==='depth' ? -dy/this.scale : d.mode==='angle' ? dx*.45 : -dy*.45
        events.move(d.mode,Math.round(d.pose[d.mode]+delta),false)
      }
      this.paint()
    }
    canvas.onpointerup = canvas.onpointercancel = ()=>{
      const d=this.drag
      this.drag=null
      if (!d) return
      if (['pan','orbit'].includes(d.mode)) events.changed()
      else events.move(d.mode,this.pose[d.mode],true)
    }
    canvas.ondblclick = ()=>{ Object.assign(camera,this.home); this.paint(); events.changed() }
  }

  hit(e) {return this.handles?.find(h=>Math.hypot(h.x-e.offsetX,h.y-e.offsetY)<13)}
  destroy() {this.resize.disconnect()}
  paint() {
    const {mesh,source,camera:c,canvas,pose:p}=this
    const w=canvas.clientWidth,h=canvas.clientHeight,d=devicePixelRatio
    if (!w || !h) return
    const ctx=canvas.getContext('2d')
    canvas.width=w*d
    canvas.height=h*d
    ctx.scale(d,d)
    const [rx,ry,rz]=mesh.extent
    const s=this.scale=Math.min(w,h*1.3)*.417/Math.max(rx,ry,rz)*c.zoom
    const co=Math.cos(c.yaw),si=Math.sin(c.yaw),a=Math.cos(c.pitch),b=Math.sin(c.pitch)
    const project=([x,y,z])=>[w/2+c.x+s*(x*co-y*si),h/2+c.y+s*((x*si+y*co)*a-z*b),(x*si+y*co)*b+z*a]
    const path=(points,stroke,fill,width=1)=>{
      ctx.beginPath()
      for (const [x,y] of points) ctx.lineTo(x,y)
      if (fill) { ctx.closePath(); ctx.fillStyle=fill; ctx.fill() }
      if (stroke) {ctx.lineWidth=width; ctx.strokeStyle=stroke; ctx.stroke()}
    }
    this.handles=[]
    ctx.font='11px Consolas,monospace'
    for (const face of source.faces) {
      const selected=this.face===face.name
      if (!c.planes && !selected) continue
      if (!face.supported) ctx.setLineDash([4,6])
      path(square(rx,ry,face.z).map(project),selected?'#ffc481':face.supported?'#61889955':'#db766e88',
           selected?'#ffc48118':'#60829705')
      ctx.setLineDash([])
    }
    if(c.mode!=='Contours') {
      const points=mesh.vertices.map(project)
      const triangles=mesh.triangles.map(([i,j,k])=>{
        const v=points[i],u=points[j],t=points[k]
        const n=cross(sub(u,v),sub(t,v))
        n[2]/=s
        const light=Math.abs((n[0]*.23-n[1]*.54+n[2]*.8)/(Math.hypot(...n)||1))
        return {shape:[v,u,t],depth:v[2]+u[2]+t[2],color:'hsl(171 44% '+(22+light*42)+'%)'}
      }).sort((a,b)=>a.depth-b.depth)
      ctx.globalAlpha=c.opacity
      for(const t of triangles) path(t.shape,t.color,t.color,.85)
      ctx.globalAlpha=1
    }
    source.faces.forEach((f,i)=>{
      const selected=this.face===f.name
      if(c.mode!=='Surface' || selected) for(const contour of mesh.contours[i]) {
        path(contour.map(([x,y])=>project([x,y,f.z])),selected?'#ffd59a':'#b9f6dcba',null,selected?2.4:1)
      }
      if (c.planes || selected) {
        const [x,y]=project([-rx,-ry,f.z])
        ctx.fillStyle=selected?'#ffc481':f.supported?'#c2d4d9':'#ff9289'
        ctx.fillText(f.name,x-32,y+3)
        this.handles.push({x:x-19,y,face:f.name})
      }
    })
    if (p) {
      const m=this.matrix || local(p)
      const at=([x,y,z])=>project(m.slice(0,3).map(r=>r[0]*x+r[1]*y+r[2]*z+r[3]))
      const [x,y]=this.size
      for (const z of p.slab ? [-p.slab/2,p.slab/2] : [0]) {
        path(square(x,y,z).map(at),'#ffbf68','#ffaf4430',1.6)
      }
      for(const [u,v] of square(x,y,0)) path([at([u,v,-p.slab/2]),at([u,v,p.slab/2])],'#ffbf68')
      // Intersect each calibrated mesh triangle with the committed/preview plane.
      const localVertices=mesh.vertices.map(v=>[0,1,2].map(i=>
        m.slice(0,3).reduce((total,r,j)=>total+r[i]*(v[j]-r[3]),0)))
      ctx.save()
      path(square(x,y,0).map(at),null,'#00000001')
      ctx.clip()
      for (const tri of mesh.triangles) {
        const cuts=[]
        tri.forEach((v,k)=>{
          const l=localVertices[v],r=localVertices[tri[(k+1)%3]]
          if ((l[2]<0)!==(r[2]<0)) cuts.push(at(sum(l,scale(sub(r,l),l[2]/(l[2]-r[2])))))
        })
        if(cuts.length===2) path(cuts,'#ffebaa',null,2.6)
      }
      ctx.restore()
      if(this.row != null) {
        const z=p.slab/2
        path([at([-x,this.row,0]),at([x,this.row,0])],'#fff',null,1.3)
        if (this.centre!=null) path([at([this.centre,this.row,-z]),at([this.centre,this.row,z])],'#ff72bc',null,3)
      }
      for(const [mode,label,v] of [['angle','↻',[x,0,0]],['tilt','↕',[0,y,0]],['depth','Z',[0,0,0]]]) {
        const [u,t]=at(v)
        this.handles.unshift({mode,x:u,y:t})
        ctx.beginPath();ctx.arc(u,t,10,0,Math.PI*2)
        ctx.fillStyle='#ffc481';ctx.fill()
        ctx.fillStyle='#201507';ctx.font='bold 14px system-ui';ctx.fillText(label,u-5,t+5)
      }
    }
    const origin=project([0,0,0])
    ;['X','Y','Z'].forEach((label,i)=>{
      const axis=[0,0,0]
      axis[i]=28/s
      const [u,v]=sub(project(axis),origin)
      const color=['#ff9f90','#76e5c6','#a7baff'][i]
      path([[45,h-46],[45+u,h-46+v]],color,null,2)
      ctx.fillStyle=color
      ctx.fillText(label,41+u*1.3,h-43+v*1.3)
    })
  }
}