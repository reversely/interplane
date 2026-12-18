import * as T from '/three.module.min.js'

const V = T.Vector3
const { clamp, smoothstep } = T.MathUtils
const halfDepth = 0.27 // Display units only. No measured z pitch is available.
const halfHeight = 480 / 1024
const $ = (selector) => document.querySelector(selector)
const screen = $('#volume')

function shaded(vertexShader, fragmentShader, uniforms) {
  return new T.ShaderMaterial({
    uniforms,
    vertexShader,
    fragmentShader,
    transparent: true,
    depthWrite: false,
    side: T.DoubleSide,
    forceSinglePass: true
  })
}

const planar = `
  varying vec2 st;
  void main(){
    st = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
  }`

// Blend the camera's sampling level with fine image detail. The edge is
// calculated in screen pixels to remain legible when the stack turns.
const faceShader = `
  varying vec2 st;
  uniform sampler2D image;
  uniform float brightness, alpha;
  void main(){
    vec2 border = min(st, 1.-st) / fwidth(st);
    float rim = 1.-smoothstep(.05,1.35,min(border.x,border.y));
    float fine = texture2D(image,st,-.45).r;
    float base = texture2D(image,st,1.).r;
    float lum = clamp((mix(base,fine,.58)-.18)*1.65,.015,1.);
    vec3 color = mix(vec3(.026,.074,.096),vec3(.93,.97,.98),pow(lum,1.25));
    color *= 1.14-.43*distance(st,vec2(.58,.45));
    color = mix(color*brightness,vec3(.81,.95,1.),rim*.8);
    gl_FragColor = vec4(color, mix(alpha, min(1.,alpha*2.),rim));
  }`

const surfaceVertex = `
  varying vec2 st;
  varying vec3 n;
  varying float distanceToCut;
  uniform float slope;
  void main(){
    st = uv;
    distanceToCut = slope>1. ? 1. : position.y-position.x*slope;
    n = normalMatrix * normal;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.);
  }`

const surfaceShader = `
  varying vec2 st;
  varying vec3 n;
  varying float distanceToCut;
  uniform float alpha, phase;
  void main(){
    vec3 normal = normalize(n);
    float rim = pow(1.-abs(normal.z),2.);
    float diffuse = abs(dot(normal,normalize(vec3(.6,.7,.35))));
    float shine = pow(abs(dot(normal,normalize(vec3(-.35,.15,1.)))),7.);
    float thread = pow(.5+.5*cos(6.283*st.x*115.),5.);
    float level = pow(.5+.5*cos(6.283*st.y*8.),5.);
    float wave = exp(-pow(abs(st.x - phase)*12.,2.));
    vec3 c = mix(vec3(.0,.25,.28),vec3(.13,.99,.77),diffuse*.78+shine*.22);
    c += vec3(.51,.48,.37)*(rim+.23*thread+.18*level+.5*wave);
    float d = abs(distanceToCut)/max(fwidth(distanceToCut),.0001);
    c = mix(c, vec3(.31,.17,.05),.68*(1.-smoothstep(1.,4.,d)));
    float gold = 1.-smoothstep(.65,1.85,d);
    gl_FragColor = vec4(mix(c,vec3(1.,.82,.38),gold),alpha*(.77+.18*rim+.05*thread));
  }`

function band(a, b) {
  const geometry = new T.PlaneGeometry(1, 1, a.length - 1, 1)
  const { position } = geometry.attributes
  for (const [j, p] of a.concat(b).entries()) position.setXYZ(j, p.x, p.y, p.z)
  geometry.computeVertexNormals()
  return geometry
}

function contour(points, radius, color, opacity) {
  const geometry = new T.TubeGeometry(new T.CatmullRomCurve3(points), points.length, radius, 6, false)
  const material = new T.MeshBasicMaterial({ color, opacity, transparent: true, depthWrite: false })
  return new T.Mesh(geometry, material)
}

// Each line segment is an actual triangle/plane intersection. Coordinates
// are shared by the gold Three.js line and the orthogonal SVG view.
export function intersect(bands, slope) {
  const segments = []
  const a = new V(),
    b = new V(),
    c = new V()
  function edge(p, q) {
    const d = p.y - p.x * slope,
      e = q.y - q.x * slope
    if (d > 0 !== e > 0) segments.push(p.clone().lerp(q, d / (d - e)))
  }
  for (const geometry of bands) {
    const {
      index,
      attributes: { position }
    } = geometry
    for (let i = 0; i < index.count; i += 3) {
      a.fromBufferAttribute(position, index.getX(i))
      b.fromBufferAttribute(position, index.getX(i + 1))
      c.fromBufferAttribute(position, index.getX(i + 2))
      edge(a, b)
      edge(b, c)
      edge(c, a)
    }
  }
  return segments
}

function section(group, bands, slope) {
  const plane = new T.Mesh(
    new T.PlaneGeometry(1.08, 1.02).rotateX(-Math.PI / 2),
    new T.MeshBasicMaterial({
      color: 0xffcd82,
      transparent: true,
      opacity: 0.18,
      side: T.DoubleSide,
      depthWrite: false
    })
  )
  plane.add(
    new T.LineSegments(
      new T.EdgesGeometry(plane.geometry),
      new T.LineBasicMaterial({ color: 0xffda9d, transparent: true, depthWrite: false })
    )
  )
  plane.renderOrder = 30
  plane.children[0].renderOrder = 31
  group.add(plane)
  function project(selector, tilt) {
    const points = intersect(bands, Math.tan(tilt))
    const xScale = 1024 / Math.cos(tilt)
    $(selector).setAttribute('d', points.map((p, i) =>
      (i % 2 ? 'L' : 'M') + (p.x * xScale).toFixed(2) + ' ' + (p.z * 1024).toFixed(2)
    ).join(''))
  }
  project('#baseline', 0)
  let last
  return (angle) => {
    if (last === angle) return
    last = angle
    plane.visible = angle != null
    slope.value = angle == null ? 2 : Math.tan(T.MathUtils.degToRad(angle))
    if (angle == null) return
    const tilt = T.MathUtils.degToRad(angle)
    plane.rotation.z = tilt
    project('#cut', tilt)
  }
}

function labels() {
  const svg = $('#leaders')
  for (const color of ['#85f5d2', '#e1efef']) {
    svg.insertAdjacentHTML(
      'beforeend',
      `<path stroke="${color}" stroke-width="1" opacity=".8"/>`
    )
  }
  return (index, point, width, height) => {
    const x = ((point.x + 1) * width) / 2,
      y = ((1 - point.y) * height) / 2
    const label = $(index ? '#stack' : '#lamina')
    const leader = svg.children[index]
    const right = index === 1
    const tx = right ? width * 0.94 - label.offsetWidth : width * 0.085
    const ty = height / 2 + (right ? 0.32 : -0.4) * Math.min(height, width * 0.95)
    label.style.left = tx + 'px'
    label.style.top = ty + 'px'
    const end = right ? tx : tx + label.offsetWidth
    const line = ty + label.offsetHeight + 5
    leader.setAttribute(
      'd',
      `M${x} ${y} L${end} ${line} H${right ? tx + label.offsetWidth : tx}`
    )
  }
}

export function volume(traces, images, invalidate) {
  const renderer = new T.WebGLRenderer({ canvas: screen, alpha: true, antialias: true })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
  const scene = new T.Scene()
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.01, 10)
  camera.position.z = 3
  const model = new T.Group()
  scene.add(model)
  const lines = traces.map((trace, i) =>
    trace.map(([x, y]) => new V((x - 512) / 1024, halfDepth * (1 - i / 3), (y - 480) / 1024))
  )
  const layers = [],
    bands = []
  const phase = { value: 0 },
    slope = { value: 2 }
  for (const [i, row] of lines.entries()) {
    const level = row[0].y
    const order = 4 * (6 - i)
    const texture = new T.Texture(images[i])
    texture.needsUpdate = true
    texture.anisotropy = Math.min(renderer.capabilities.getMaxAnisotropy(), 4)
    const ink = shaded(planar, faceShader, {
      image: { value: texture },
      brightness: { value: 1 },
      alpha: { value: 1 }
    })
    const face = new T.Mesh(new T.PlaneGeometry(1, 2 * halfHeight).rotateX(-Math.PI / 2), ink)
    face.position.y = level
    face.renderOrder = order
    const stroke = contour(row, 0.0055, 0x8bffdf, 1)
    const halo = contour(row, 0.012, 0x10f7be, 0.28)
    halo.material.blending = T.AdditiveBlending
    stroke.renderOrder = order + 2
    halo.renderOrder = order + 1
    model.add(face, stroke, halo)
    let sheet
    if (i > 0) {
      const geometry = band(lines[i - 1], row)
      bands.push(geometry)
      sheet = new T.Mesh(
        geometry,
        shaded(surfaceVertex, surfaceShader, { alpha: { value: 1 }, phase, slope })
      )
      sheet.renderOrder = order + 3
      model.add(sheet)
    }
    layers.push({ face, ink, stroke, halo, sheet })
  }
  const cut = section(model, bands, slope)
  const place = labels()
  let width,
    height,
    yaw,
    pitch,
    drag,
    manual
  function reset() {
    yaw = -0.67
    pitch = 0.52
    manual = false
    invalidate()
  }
  reset()
  $('#home').onclick = reset
  function turn(x, y) {
    if (!manual) {
      yaw = model.rotation.y
      pitch = model.rotation.x
    }
    yaw += x
    pitch = clamp(pitch + y, 0.08, 1.54)
    manual = true
    invalidate()
  }
  screen.onpointerdown = (e) => {
    if (!e.isPrimary) return
    screen.setPointerCapture(e.pointerId)
    drag = e
  }
  screen.onpointermove = (e) => {
    if (!drag || drag.pointerId !== e.pointerId) return
    turn((e.clientX - drag.clientX) * 0.007, (e.clientY - drag.clientY) * 0.006)
    drag = e
  }
  screen.onlostpointercapture = () => (drag = null)
  screen.onkeydown = (e) => {
    const step = { ArrowRight: [0.12, 0], ArrowLeft: [-0.12, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[
      e.key
    ]
    if (step) {
      e.preventDefault()
      e.stopPropagation()
      turn(...step)
    }
  }
  new ResizeObserver(() => {
    width = screen.clientWidth
    height = screen.clientHeight
    if (!width || !height) return
    renderer.setSize(width, height, false)
    const span = Math.max(1.59 / width, 1.36 / height)
    camera.right = (width * span) / 2
    camera.left = -camera.right
    camera.top = (height * span) / 2
    camera.bottom = -camera.top
    camera.updateProjectionMatrix()
    invalidate()
  }).observe(screen)
  let lastChapter
  return function draw(chapter, value, t, progress) {
    if (!width || !height) return
    if (chapter !== lastChapter) reset()
    const serial = chapter === 3,
      slicing = chapter === 4
    const active = 31 - value
    // Keep the stack oblique beside the front-facing image.
    const transition = slicing ? smoothstep(t, 0, 1.2) : 0
    const angle = yaw + 0.43 * transition + Math.sin(t * 0.8) * 0.08
    model.rotation.set(
      manual ? pitch : pitch + 0.025 * Math.sin(t * 0.8),
      manual ? yaw : angle,
      0,
      'XYZ'
    )
    phase.value = t * 0.45 - 0.25
    for (const [i, { face, ink, stroke, halo, sheet }] of layers.entries()) {
      const selected = serial && i === active
      const above = serial && i < active
      const animate = selected || (chapter === 0 && i === 0)
      const fraction = animate ? progress : Number(slicing || progress > 0)
      for (const { geometry } of [stroke, halo]) {
        const { tubularSegments, radialSegments } = geometry.parameters
        geometry.setDrawRange(0, Math.floor(tubularSegments * fraction) * radialSegments * 6)
      }
      face.visible = transition < 1
      ink.uniforms.brightness.value = selected ? 1.18 : i === 0 ? 1.18 : 0.87 - i * 0.045
      ink.uniforms.alpha.value = (above ? 0.035 : selected ? 0.99 : i === 0 ? 0.91 : 0.32) * (1 - transition)
      stroke.material.opacity = above ? 0.09 : selected ? 1 : i === 0 ? 1 : slicing ? 0.4 : 0.94
      halo.material.opacity = above ? 0.025 : selected ? 0.52 : i === 0 ? 0.4 : 0.22
      if (sheet) sheet.material.uniforms.alpha.value = serial ? 0.14 * progress : slicing ? 1 : 0.93
    }
    cut(slicing ? value : null)
    renderer.render(scene, camera)
    const project = (p) => p.clone().applyMatrix4(model.matrixWorld).project(camera)
    if (!slicing) {
      const anchor = serial ? new V(-0.5, lines[active][0].y, 0.1) : lines[0][85]
      place(0, project(anchor), width, height)
      $('#leaders').children[1].style.display = serial ? 'none' : ''
      if (!serial) place(1, project(new V(0.5, -halfDepth * 0.67, 0.24)), width, height)
    }
    lastChapter = chapter
  }
}
