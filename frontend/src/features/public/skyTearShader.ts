export const HALDEN_ASSETS = {
  skyFull: '/images/halden/sky-full.webp',
  skyPlaceholder: '/images/halden/sky-placeholder.webp',
  painting: '/images/halden/painting.webp',
  hand: '/images/halden/hand.webp',
  statues: '/images/halden/statues.webp',
  nightSky: '/images/halden/night-sky.webp',
  avatars: '/images/halden/avatars.webp',
} as const

const VERTEX_SHADER_SOURCE = `
attribute vec2 aPos;
varying vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`

const FRAGMENT_SHADER_SOURCE = `
precision highp float;

varying vec2 vUv;

uniform sampler2D uSky;
uniform sampler2D uUnder;
uniform sampler2D uHand;
uniform vec2 uRes;
uniform vec2 uSkySize;
uniform vec2 uUnderSize;
uniform float uTime;
uniform float uOpen;
uniform float uHandDrop;
uniform float uHandAlpha;
uniform int uMode;
uniform vec2 uPointer;
uniform float uPointerActive;
uniform vec4 uTears[18];
uniform float uSplitSweep;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
    mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 4; i++) {
    v += a * noise(p);
    p *= 2.02;
    a *= 0.5;
  }
  return v;
}

float smin(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return min(a, b) - h * h * k * 0.25;
}

float smax(float a, float b, float k) {
  return -smin(-a, -b, k);
}

vec2 coverUv(vec2 uv, vec2 res, vec2 texSize, float zoom, vec2 offset) {
  float viewAspect = res.x / max(res.y, 1.0);
  float texAspect = texSize.x / max(texSize.y, 1.0);
  vec2 scale = vec2(1.0);
  if (viewAspect > texAspect) {
    scale.y = texAspect / viewAspect;
  } else {
    scale.x = viewAspect / texAspect;
  }
  vec2 centered = (uv - 0.5) * scale / zoom + 0.5 + offset;
  return clamp(centered, 0.001, 0.999);
}

float computeField(vec2 p, float aspect) {
  float field = -1.0;

  if (uMode == 0) {
    vec2 holeCenter = vec2(0.0, -0.03);
    vec2 d = p - holeCenter;
    d.x /= 0.86;
    float baseR = 0.235 * max(uOpen, 0.0001);
    float irreg = (fbm(d * 4.5 + 1.7) - 0.5) * 0.16;
    float baseField = (baseR + irreg * min(uOpen, 1.0)) - length(d);
    if (uOpen <= 0.001) {
      baseField = -1.0;
    }
    field = baseField;
  } else {
    float splitX = mix(aspect * 0.58, aspect * 0.10, uSplitSweep);
    float slant = p.y * 0.14;
    float rag = (fbm(vec2(p.y * 3.8 + 2.1, 1.4)) - 0.5) * 0.34;
    field = p.x - (splitX + slant + rag);
  }

  for (int i = 0; i < 18; i++) {
    vec4 t = uTears[i];
    if (t.z > 0.0001 && t.w > 0.0) {
      float tearField = t.z - length(p - t.xy);
      field = smax(field, tearField, 0.045);
    }
  }

  if (uPointerActive > 0.5) {
    float liveField = 0.075 - length(p - uPointer);
    field = smax(field, liveField, 0.045);
  }

  float edgeNoise =
    (noise(p * 13.0 + 3.1) - 0.5) * 0.10 +
    (noise(p * 42.0 + 7.4) - 0.5) * 0.044 +
    (noise(p * 120.0 + 11.2) - 0.5) * 0.012;

  return field + edgeNoise;
}

void main() {
  float aspect = uRes.x / max(uRes.y, 1.0);
  vec2 p = (vUv - 0.5) * vec2(aspect, 1.0);

  float skyDrift = sin(uTime * 6.2831853 / 120.0) * 0.012;
  vec2 skyFlow = vec2(
    noise(vUv * 2.5 + vec2(uTime * 0.02, 0.0)) - 0.5,
    noise(vUv * 2.5 + vec2(0.0, uTime * 0.02) + 5.2) - 0.5
  ) * 0.006;
  vec2 skyOffset = vec2(skyDrift, 0.0) + skyFlow + uPointer * 0.006;
  vec2 skyUv = coverUv(vec2(vUv.x, 1.0 - vUv.y), uRes, uSkySize, 1.06, skyOffset);
  vec3 skyCol = texture2D(uSky, skyUv).rgb;

  vec2 underOffset = -uPointer * 0.016;
  float underZoom = uMode == 0 ? 1.10 : 1.06;
  vec2 underUv = coverUv(vec2(vUv.x, 1.0 - vUv.y), uRes, uUnderSize, underZoom, underOffset);
  vec3 underCol = texture2D(uUnder, underUv).rgb;

  float field = computeField(p, aspect);

  // Inside hole shadow
  float holeMask = smoothstep(-0.002, 0.002, field);
  float innerRim = smoothstep(0.0, 0.075, max(field, 0.0));
  vec3 insideCol = underCol * mix(0.42, 1.0, innerRim);

  // Paper edge: white torn core & lifted lip shadow
  float coreW = mix(0.007, 0.023, noise(p * 28.0 + 4.3));
  float outsideDist = max(-field, 0.0);
  float coreMask = (1.0 - holeMask) * (1.0 - smoothstep(coreW * 0.72, coreW, outsideDist));

  float fibre = noise(p * 190.0) * 0.05;
  vec3 paperCore = vec3(0.984, 0.980, 0.965) - fibre;
  float rimDark = 1.0 - smoothstep(0.0, 0.0035, outsideDist);
  paperCore *= mix(1.0, 0.84, rimDark);

  float lipDist = max(outsideDist - coreW, 0.0);
  float lipShadow = (1.0 - smoothstep(0.0, 0.05, lipDist)) * 0.13;
  float lipHighlight = (1.0 - smoothstep(0.0, 0.006, lipDist)) * 0.08;
  vec3 outerSky = skyCol * (1.0 - lipShadow) + lipHighlight;

  vec3 col = mix(outerSky, paperCore, coreMask);
  col = mix(col, insideCol, holeMask);

  // Hand overlay in hero mode
  if (uMode == 0 && uHandAlpha > 0.001) {
    vec2 handCenter = vec2(0.045, -0.03 - 0.165 + uHandDrop);
    vec2 handLocal = (p - handCenter) / 0.5 + 0.5;
    vec2 handUv = vec2(handLocal.x, 1.0 - handLocal.y);

    // Shadow cast onto the paper outside the hole
    vec2 shadowLocal = ((p - vec2(-0.012, 0.015)) - handCenter) / 0.5 + 0.5;
    vec2 shadowUv = vec2(shadowLocal.x, 1.0 - shadowLocal.y);
    if (shadowUv.x >= 0.0 && shadowUv.x <= 1.0 && shadowUv.y >= 0.0 && shadowUv.y <= 1.0) {
      float sAlpha = texture2D(uHand, shadowUv).a * uHandAlpha;
      float wristFadeS = 1.0 - smoothstep(0.45, 0.95, shadowLocal.x) * smoothstep(0.45, 0.95, shadowLocal.y);
      col *= 1.0 - sAlpha * wristFadeS * (1.0 - holeMask) * 0.42;
    }

    if (handUv.x >= 0.0 && handUv.x <= 1.0 && handUv.y >= 0.0 && handUv.y <= 1.0) {
      vec4 handTex = texture2D(uHand, handUv);
      float wristFade = 1.0 - smoothstep(0.45, 0.95, handLocal.x) * smoothstep(0.45, 0.95, handLocal.y);
      float hAlpha = handTex.a * wristFade * uHandAlpha;
      vec3 handLit = handTex.rgb * mix(1.0, 0.62, holeMask);
      col = mix(col, handLit, hAlpha);
    }
  }

  // Animated film grain (+-0.9%)
  float grain = (hash(vUv * uRes + fract(uTime * 17.3) * 100.0) - 0.5) * 0.018;
  col += grain;

  gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
`

interface Tear {
  x: number
  y: number
  maxRadius: number
  age: number
  duration: number
}

export interface SkyTearControllerOptions {
  canvas: HTMLCanvasElement
  mode: 'hero' | 'night'
  skyUrl: string
  underUrl: string
  handUrl?: string
  reducedMotion: boolean
  onReady?: () => void
  onFirstPointerMove?: () => void
  onFallback?: () => void
}

function compileShader(gl: WebGLRenderingContext, type: number, source: string): WebGLShader | null {
  const shader = gl.createShader(type)
  if (!shader) return null
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader)
    return null
  }
  return shader
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error(`Failed to load texture: ${url}`))
    img.src = url
  })
}

function createTexture(gl: WebGLRenderingContext, image: HTMLImageElement): WebGLTexture | null {
  const tex = gl.createTexture()
  if (!tex) return null
  gl.bindTexture(gl.TEXTURE_2D, tex)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image)
  return tex
}

function easeOutQuartOvershoot(t: number): number {
  const clamped = Math.max(0, Math.min(1, t))
  const inv = 1 - clamped
  const base = 1 - inv * inv * inv * inv
  const overshoot = Math.sin(clamped * Math.PI) * 0.045 * (1 - clamped)
  return base + overshoot
}

export function mountSkyTearShader(options: SkyTearControllerOptions): () => void {
  const { canvas, mode, skyUrl, underUrl, handUrl, reducedMotion, onReady, onFirstPointerMove, onFallback } = options

  const gl = canvas.getContext('webgl', { alpha: false, antialias: false, powerPreference: 'high-performance' })
  if (!gl) {
    onFallback?.()
    return () => {}
  }

  const vs = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER_SOURCE)
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SOURCE)
  if (!vs || !fs) {
    onFallback?.()
    return () => {}
  }

  const program = gl.createProgram()
  if (!program) {
    onFallback?.()
    return () => {}
  }

  gl.attachShader(program, vs)
  gl.attachShader(program, fs)
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    onFallback?.()
    return () => {}
  }

  gl.useProgram(program)

  const buffer = gl.createBuffer()
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer)
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW)

  const aPos = gl.getAttribLocation(program, 'aPos')
  gl.enableVertexAttribArray(aPos)
  gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0)

  const uSky = gl.getUniformLocation(program, 'uSky')
  const uUnder = gl.getUniformLocation(program, 'uUnder')
  const uHand = gl.getUniformLocation(program, 'uHand')
  const uRes = gl.getUniformLocation(program, 'uRes')
  const uSkySize = gl.getUniformLocation(program, 'uSkySize')
  const uUnderSize = gl.getUniformLocation(program, 'uUnderSize')
  const uTime = gl.getUniformLocation(program, 'uTime')
  const uOpen = gl.getUniformLocation(program, 'uOpen')
  const uHandDrop = gl.getUniformLocation(program, 'uHandDrop')
  const uHandAlpha = gl.getUniformLocation(program, 'uHandAlpha')
  const uMode = gl.getUniformLocation(program, 'uMode')
  const uPointer = gl.getUniformLocation(program, 'uPointer')
  const uPointerActive = gl.getUniformLocation(program, 'uPointerActive')
  const uTears = gl.getUniformLocation(program, 'uTears')
  const uSplitSweep = gl.getUniformLocation(program, 'uSplitSweep')

  let destroyed = false
  let ready = false
  let visible = true
  let rafId = 0
  let readyTimestamp = 0
  let lastFrameTime = performance.now()
  let hasMoved = false

  const tears: Tear[] = []
  const tearBuffer = new Float32Array(18 * 4)
  let pointerX = 0
  let pointerY = 0
  let pointerActive = false
  let lastSpawnX = 0
  let lastSpawnY = 0
  let hasSpawnOrigin = false

  const skySize: [number, number] = [1920, 1080]
  const underSize: [number, number] = [1920, 1080]

  const resize = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5)
    const rect = canvas.getBoundingClientRect()
    const w = Math.max(1, Math.round(rect.width * dpr))
    const h = Math.max(1, Math.round(rect.height * dpr))
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w
      canvas.height = h
    }
    gl.viewport(0, 0, canvas.width, canvas.height)
  }

  const toAspectCoords = (clientX: number, clientY: number): [number, number] => {
    const rect = canvas.getBoundingClientRect()
    const aspect = rect.width / Math.max(rect.height, 1)
    const nx = ((clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * aspect
    const ny = 0.5 - (clientY - rect.top) / Math.max(rect.height, 1)
    return [nx, ny]
  }

  const addTear = (x: number, y: number, maxRadius: number, duration: number) => {
    if (reducedMotion) return
    if (tears.length >= 18) {
      tears.shift()
    }
    tears.push({ x, y, maxRadius, age: 0, duration })
  }

  const onPointerMove = (e: PointerEvent) => {
    const [x, y] = toAspectCoords(e.clientX, e.clientY)
    pointerX = x
    pointerY = y
    pointerActive = true

    if (!hasMoved) {
      hasMoved = true
      onFirstPointerMove?.()
    }

    if (!hasSpawnOrigin) {
      lastSpawnX = x
      lastSpawnY = y
      hasSpawnOrigin = true
      return
    }

    const dist = Math.hypot(x - lastSpawnX, y - lastSpawnY)
    if (dist >= 0.055) {
      lastSpawnX = x
      lastSpawnY = y
      const radius = 0.085 + Math.random() * 0.03
      const duration = mode === 'hero' ? 6.5 : 7.5
      addTear(x, y, radius, duration)
    }
  }

  const onPointerLeave = () => {
    pointerActive = false
    hasSpawnOrigin = false
  }

  const onPointerDown = (e: PointerEvent) => {
    const [x, y] = toAspectCoords(e.clientX, e.clientY)
    pointerX = x
    pointerY = y
    pointerActive = true
    if (!hasMoved) {
      hasMoved = true
      onFirstPointerMove?.()
    }
    addTear(x, y, 0.17, mode === 'hero' ? 8.5 : 7.5)
  }

  canvas.addEventListener('pointermove', onPointerMove)
  canvas.addEventListener('pointerleave', onPointerLeave)
  canvas.addEventListener('pointerdown', onPointerDown)

  const observer = new IntersectionObserver(
    (entries) => {
      visible = entries[0]?.isIntersecting ?? true
      if (visible && ready && !rafId && !reducedMotion) {
        lastFrameTime = performance.now()
        rafId = requestAnimationFrame(render)
      }
    },
    { threshold: 0.01 },
  )
  observer.observe(canvas)

  const resizeObserver = new ResizeObserver(() => {
    resize()
    if (ready && reducedMotion) {
      drawFrame(performance.now(), 0)
    }
  })
  resizeObserver.observe(canvas)

  const drawFrame = (now: number, dt: number) => {
    if (destroyed || !ready) return
    resize()

    const elapsedSinceReady = (now - readyTimestamp) / 1000
    let openFactor = 1.0
    let splitSweep = 1.0

    if (!reducedMotion) {
      if (mode === 'hero') {
        const openT = Math.max(0, (elapsedSinceReady - 0.35) / 1.5)
        openFactor = elapsedSinceReady < 0.35 ? 0 : easeOutQuartOvershoot(openT)
      } else {
        const sweepT = Math.max(0, (elapsedSinceReady - 0.2) / 1.35)
        const inv = 1 - Math.min(1, sweepT)
        splitSweep = 1 - inv * inv * inv * inv
      }
    }

    const hasHand = mode === 'hero' && Boolean(handUrl)
    const handRaw = Math.max(0, Math.min(1, (openFactor - 0.5) * 2.0))
    const handAlpha = hasHand ? (reducedMotion ? 1.0 : handRaw) : 0.0
    const handDrop = hasHand && !reducedMotion ? (1.0 - handRaw) * 0.05 : 0.0

    for (let i = tears.length - 1; i >= 0; i--) {
      tears[i].age += dt
      if (tears[i].age >= tears[i].duration) {
        tears.splice(i, 1)
      }
    }

    tearBuffer.fill(0)
    for (let i = 0; i < tears.length; i++) {
      const t = tears[i]
      const p = t.age / t.duration
      let rScale: number
      if (p < 0.07) {
        rScale = p / 0.07
      } else if (p < 0.35) {
        rScale = 1.0
      } else {
        const fade = (p - 0.35) / 0.65
        const s = 1 - fade * fade * (3 - 2 * fade)
        rScale = s
      }
      tearBuffer[i * 4 + 0] = t.x
      tearBuffer[i * 4 + 1] = t.y
      tearBuffer[i * 4 + 2] = t.maxRadius * rScale
      tearBuffer[i * 4 + 3] = 1.0 - p
    }

    gl.uniform2f(uRes, canvas.width, canvas.height)
    gl.uniform2f(uSkySize, skySize[0], skySize[1])
    gl.uniform2f(uUnderSize, underSize[0], underSize[1])
    gl.uniform1f(uTime, reducedMotion ? 0 : now * 0.001)
    gl.uniform1f(uOpen, openFactor)
    gl.uniform1f(uHandDrop, handDrop)
    gl.uniform1f(uHandAlpha, handAlpha)
    gl.uniform1i(uMode, mode === 'hero' ? 0 : 1)
    gl.uniform2f(uPointer, pointerX, pointerY)
    gl.uniform1f(uPointerActive, pointerActive && !reducedMotion ? 1.0 : 0.0)
    gl.uniform4fv(uTears, tearBuffer)
    gl.uniform1f(uSplitSweep, splitSweep)

    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
  }

  const render = (now: number) => {
    if (destroyed || !visible) {
      rafId = 0
      return
    }
    const dt = Math.min(0.05, Math.max(0, (now - lastFrameTime) / 1000))
    lastFrameTime = now
    drawFrame(now, dt)
    rafId = requestAnimationFrame(render)
  }

  const loaders: Promise<HTMLImageElement>[] = [loadImage(skyUrl), loadImage(underUrl)]
  if (mode === 'hero' && handUrl) {
    loaders.push(loadImage(handUrl))
  }

  Promise.all(loaders)
    .then(([skyImg, underImg, handImg]) => {
      if (destroyed) return
      skySize[0] = skyImg.naturalWidth || 1920
      skySize[1] = skyImg.naturalHeight || 1080
      underSize[0] = underImg.naturalWidth || 1920
      underSize[1] = underImg.naturalHeight || 1080

      const skyTex = createTexture(gl, skyImg)
      const underTex = createTexture(gl, underImg)
      const handTex = handImg ? createTexture(gl, handImg) : null

      gl.activeTexture(gl.TEXTURE0)
      gl.bindTexture(gl.TEXTURE_2D, skyTex)
      gl.uniform1i(uSky, 0)

      gl.activeTexture(gl.TEXTURE1)
      gl.bindTexture(gl.TEXTURE_2D, underTex)
      gl.uniform1i(uUnder, 1)

      if (handTex) {
        gl.activeTexture(gl.TEXTURE2)
        gl.bindTexture(gl.TEXTURE_2D, handTex)
        gl.uniform1i(uHand, 2)
      }

      ready = true
      readyTimestamp = performance.now()
      lastFrameTime = readyTimestamp
      onReady?.()

      drawFrame(readyTimestamp, 0)
      if (!reducedMotion && visible) {
        rafId = requestAnimationFrame(render)
      }
    })
    .catch(() => {
      if (!destroyed) {
        onFallback?.()
      }
    })

  return () => {
    destroyed = true
    if (rafId) cancelAnimationFrame(rafId)
    observer.disconnect()
    resizeObserver.disconnect()
    canvas.removeEventListener('pointermove', onPointerMove)
    canvas.removeEventListener('pointerleave', onPointerLeave)
    canvas.removeEventListener('pointerdown', onPointerDown)
  }
}
