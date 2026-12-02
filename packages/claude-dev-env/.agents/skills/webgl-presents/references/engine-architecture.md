# Engine Architecture Reference

Modular building blocks for constructing a single-file WebGL2 + Three.js data presentation deck.

## 1. HTML Shell and Presenter CSS

Keep the DOM minimal with one full-bleed WebGL2 `<canvas id="stage">` and one pass-through `<div id="ui">` for presenter overlays.

```html
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Data Presentation</title>
<style>
:root {
  --bg: #ffffff;
  --panel: rgba(16, 18, 24, 0.92);
  --text: #f2f4f8;
  --dim: #a4abb8;
  --sel: #2b5cff;
  color-scheme: dark;
}
html, body { height: 100%; margin: 0; overflow: hidden; background: var(--bg); color: var(--text); font: 15px/1.5 system-ui, sans-serif; }
#stage { position: fixed; inset: 0; width: 100%; height: 100%; display: block; outline: none; touch-action: none; }
#ui { position: fixed; inset: 0; pointer-events: none; }
#ui > * { pointer-events: auto; }
body.idle { cursor: none; }
.notes { position: absolute; left: 0; right: 0; bottom: 0; padding: 18px 24px; background: var(--panel); display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 32px; }
.notes p { margin: 0; max-width: 70ch; font-size: 18px; white-space: pre-line; }
.notes .meta { color: var(--dim); font-variant-numeric: tabular-nums; text-align: right; }
.over { position: absolute; inset: 0; background: rgba(12, 13, 17, 0.96); overflow: auto; padding: 40px; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr)); gap: 22px; align-content: start; }
.over button { all: unset; cursor: pointer; display: grid; gap: 8px; }
.over .th { aspect-ratio: 16 / 9; background: #222 center / cover; outline: 2px solid transparent; outline-offset: 3px; }
.over button:hover .th, .over button[aria-current="true"] .th { outline-color: var(--sel); }
.help { position: absolute; right: 24px; bottom: 24px; background: var(--panel); padding: 18px 22px; display: grid; grid-template-columns: auto auto; gap: 4px 20px; }
.toast { position: absolute; left: 50%; bottom: 34px; transform: translateX(-50%); background: var(--panel); padding: 8px 16px; transition: opacity 0.4s; }
.load { position: absolute; inset: 0; background: #fff; color: #404040; display: grid; place-content: center; gap: 14px; }
.load div { width: min(320px, 70vw); height: 14px; border: 1px solid #9a9a9a; background: #eee; }
.load i { display: block; height: 100%; width: 0; background: #3f6fb5; }
</style>
</head>
<body>
<canvas id="stage" tabindex="0" aria-label="Presentation stage"></canvas>
<div id="ui"></div>
<script>
window.__FONTS = {};
window.__ASSETS = {};
</script>
<script>
(() => {
})();
</script>
</body>
</html>
```

## 2. Easing, Deterministic PRNG, and GLSL3 Prelude

Provide consistent math primitives on both CPU (JavaScript) and GPU (GLSL 300 es) so data curves and shader transitions share identical timing curves.

```js
const TAU = Math.PI * 2;
const clamp = (x, lo = 0, hi = 1) => (x < lo ? lo : x > hi ? hi : x);
const mix = (a, b, t) => a + (b - a) * t;
const remap = (e0, e1, x) => clamp((x - e0) / (e1 - e0));
const smooth3 = x => (x = clamp(x), x * x * (3 - 2 * x));
const smooth5 = x => (x = clamp(x), x * x * x * (x * (x * 6 - 15) + 10));

const ease = {
  lin: x => clamp(x),
  in2: x => (x = clamp(x), x * x),
  out2: x => (x = clamp(x), 1 - (1 - x) * (1 - x)),
  in3: x => Math.pow(clamp(x), 3),
  out3: x => 1 - Math.pow(1 - clamp(x), 3),
  io3: x => (x = clamp(x), x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
  out4: x => 1 - Math.pow(1 - clamp(x), 4),
  io4: x => (x = clamp(x), x < 0.5 ? 8 * x ** 4 : 1 - Math.pow(-2 * x + 2, 4) / 2),
  outBack: (x, k = 1.4) => (x = clamp(x) - 1, 1 + (k + 1) * x * x * x + k * x * x),
  spring: (x, freq = 1.6, damp = 5) => (x = clamp(x, 0, 10), 1 - Math.exp(-damp * x) * Math.cos(TAU * freq * x))
};

function mulberry32(seed = 1) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const GLSL_HASH = `
float hash11(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float hash12(vec2 p){vec3 p3=fract(vec3(p.xyx)*.1031);p3+=dot(p3,p3.yzx+33.33);return fract((p3.x+p3.y)*p3.z);}
float hash13(vec3 p3){p3=fract(p3*.1031);p3+=dot(p3,p3.zyx+31.32);return fract((p3.x+p3.y)*p3.z);}
vec2 hash22(vec2 p){vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));p3+=dot(p3,p3.yzx+33.33);return fract((p3.xx+p3.yz)*p3.zy);}
`;

const GLSL_NOISE = GLSL_HASH + `
float vnoise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);return mix(mix(hash12(i),hash12(i+vec2(1,0)),f.x),mix(hash12(i+vec2(0,1)),hash12(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,s=0.;mat2 m=mat2(.8,.6,-.6,.8);for(int i=0;i<5;i++){s+=a*vnoise(p);p=m*p*2.03;a*=.5;}return s;}
`;

const GLSL_SDF = `
float sdBox(vec3 p,vec3 b){vec3 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);}
float sdBox2(vec2 p,vec2 b){vec2 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,q.y),0.);}
float sdRound2(vec2 p,vec2 b,float r){vec2 q=abs(p)-b+r;return length(max(q,0.))+min(max(q.x,q.y),0.)-r;}
float sdSeg2(vec2 p,vec2 a,vec2 b){vec2 pa=p-a,ba=b-a;float h=clamp(dot(pa,ba)/dot(ba,ba),0.,1.);return length(pa-ba*h);}
float smin(float a,float b,float k){float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}
`;

const GLSL_COLOR = `
vec3 toLin(vec3 c){return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));}
vec3 toSrgb(vec3 c){c=max(c,0.);return mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));}
float luma(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
`;
```

## 3. WebGL2 Graphics Core (`createGfx`) with Bloom, AgX/ACES, and Dithering

`createGfx` wraps `THREE.WebGLRenderer`, fullscreen-triangle GLSL3 passes, owner-tracked `WebGLRenderTarget` parking, a 6-mip Karis-weighted 13-tap downsample / 9-tap tent upsample bloom pyramid, AgX/ACES tone mapping, and 8-bit dithered presentation.

```js
function createGfx(canvas, { headless = false } = {}) {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: false,
    alpha: false,
    stencil: false,
    powerPreference: "high-performance",
    preserveDrawingBuffer: headless
  });
  renderer.autoClear = false;
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.debug.checkShaderErrors = true;

  const gl = renderer.getContext();
  gl.getExtension("EXT_color_buffer_float");
  gl.getExtension("EXT_color_buffer_half_float");
  gl.getExtension("OES_texture_float_linear");

  const triGeo = new THREE.BufferGeometry();
  triGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const emptyCam = new THREE.Camera();
  const targets = new Set();

  const PASS_VERT = `precision highp float; in vec3 position; out vec2 vUv; void main(){ vUv=position.xy*.5+.5; gl_Position=vec4(position.xy,0.,1.); }`;
  const PASS_FRAG_HEAD = `precision highp float; precision highp int; precision highp sampler2D; precision highp sampler3D; in vec2 vUv; out vec4 o; uniform vec2 uRes; uniform float uTime;\n`;

  const gfx = {
    THREE, r: renderer, gl, W: 2, H: 2, aspect: 1, q: 1, owner: null,
    target({ scale = 1, w = 0, h = 0, samples = 0, depth = false, depthTexture = false, type = THREE.HalfFloatType, filter = THREE.LinearFilter, wrap = THREE.ClampToEdgeWrapping, mips = false } = {}) {
      const rt = new THREE.WebGLRenderTarget(
        w || Math.max(1, Math.round(gfx.W * scale)),
        h || Math.max(1, Math.round(gfx.H * scale)),
        { samples, depthBuffer: depth || depthTexture, type, minFilter: mips ? THREE.LinearMipmapLinearFilter : filter, magFilter: filter, wrapS: wrap, wrapT: wrap, generateMipmaps: mips }
      );
      if (depthTexture) rt.depthTexture = new THREE.DepthTexture(rt.width, rt.height, THREE.UnsignedIntType);
      rt._scale = scale; rt._fixed = Boolean(w); rt._owner = gfx.owner; rt._parked = false;
      targets.add(rt);
      return rt;
    },
    park(owner, parked) {
      for (const rt of targets) {
        if (rt._owner === owner && !rt._fixed && rt._parked !== parked) {
          rt._parked = parked;
          rt.setSize(parked ? 2 : Math.max(1, Math.round(gfx.W * rt._scale)), parked ? 2 : Math.max(1, Math.round(gfx.H * rt._scale)));
        }
      }
    },
    resize(renderW, renderH, displayW = renderW, displayH = renderH) {
      gfx.W = renderW; gfx.H = renderH; gfx.aspect = renderW / renderH;
      renderer.setSize(displayW, displayH, false);
      for (const rt of targets) {
        if (!rt._fixed && !rt._parked) rt.setSize(Math.max(1, Math.round(renderW * rt._scale)), Math.max(1, Math.round(renderH * rt._scale)));
      }
    },
    pass(fragBody, uniformsIn = {}, { blending = THREE.NoBlending, defines = {}, transparent = false } = {}) {
      const uniforms = { uRes: { value: new THREE.Vector2() }, uTime: { value: 0 } };
      for (const key in uniformsIn) {
        const val = uniformsIn[key];
        uniforms[key] = val && typeof val === "object" && "value" in val ? val : { value: val };
      }
      const defineHeader = Object.entries(defines).map(([k, v]) => `#define ${k} ${v}\n`).join("");
      const material = new THREE.RawShaderMaterial({
        vertexShader: PASS_VERT, fragmentShader: PASS_FRAG_HEAD + defineHeader + fragBody,
        uniforms, glslVersion: THREE.GLSL3, depthTest: false, depthWrite: false, blending, transparent
      });
      const mesh = new THREE.Mesh(triGeo, material);
      mesh.frustumCulled = false;
      const scene = new THREE.Scene();
      scene.add(mesh);
      scene.matrixWorldAutoUpdate = false;
      return {
        u: uniforms, material,
        render(target, clear = false) {
          uniforms.uRes.value.set(target ? target.width : gfx.W, target ? target.height : gfx.H);
          renderer.setRenderTarget(target);
          if (clear) renderer.clear();
          renderer.render(scene, emptyCam);
        },
        dispose() { material.dispose(); }
      };
    },
    draw(scene, camera, target, { clear = true, color = null, alpha = 1 } = {}) {
      renderer.setRenderTarget(target);
      if (clear) {
        renderer.setClearColor(color !== null ? color : 0x000000, color !== null ? alpha : 1);
        renderer.clear(true, true, false);
      }
      renderer.render(scene, camera);
    },
    time(fn, iterations = 12) {
      const pixel = new Uint8Array(4);
      const sync = () => { renderer.setRenderTarget(null); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel); };
      fn(); sync();
      const t0 = performance.now();
      for (let i = 0; i < iterations; i++) fn();
      sync();
      return (performance.now() - t0) / iterations;
    }
  };

  const copyPass = gfx.pass("uniform sampler2D tA; void main(){ o=texture(tA,vUv); }", { tA: null });
  gfx.copy = (src, dst) => { copyPass.u.tA.value = src.texture || src; copyPass.render(dst); };

  const MIP_COUNT = 6;
  const downMips = [], upMips = [];
  for (let i = 0; i < MIP_COUNT; i++) {
    const scale = 1 / (2 << i);
    downMips.push(gfx.target({ scale }));
    upMips.push(gfx.target({ scale }));
  }

  const bloomDown = gfx.pass(`
    uniform sampler2D tA; uniform vec2 uPx; uniform float uThr, uFirst;
    vec3 s(vec2 d){
      vec3 c = min(max(texture(tA, vUv + d * uPx).rgb, 0.), vec3(400.));
      if(uFirst > .5){
        float l = max(c.r, max(c.g, c.b));
        c *= max(0., l - uThr) / max(l, 1e-4);
        c /= 1. + dot(c, vec3(.2126, .7152, .0722)) * .12;
      }
      return c;
    }
    void main(){
      vec3 c = s(vec2(0)) * .125;
      c += (s(vec2(-1,-1)) + s(vec2(1,-1)) + s(vec2(-1,1)) + s(vec2(1,1))) * .125;
      c += (s(vec2(-2,0)) + s(vec2(2,0)) + s(vec2(0,-2)) + s(vec2(0,2))) * .0625;
      c += (s(vec2(-2,-2)) + s(vec2(2,-2)) + s(vec2(-2,2)) + s(vec2(2,2))) * .03125;
      o = vec4(c, 1.);
    }`, { tA: null, uPx: new THREE.Vector2(), uThr: 1, uFirst: 0 });

  const bloomUp = gfx.pass(`
    uniform sampler2D tA, tB; uniform vec2 uPx; uniform float uR;
    void main(){
      vec3 c = vec3(0);
      for(int y=-1; y<=1; y++) for(int x=-1; x<=1; x++){
        float w = (x==0 ? 2. : 1.) * (y==0 ? 2. : 1.);
        c += w * texture(tA, vUv + vec2(x, y) * uPx).rgb;
      }
      o = vec4(texture(tB, vUv).rgb + c / 16. * uR, 1.);
    }`, { tA: null, tB: null, uPx: new THREE.Vector2(), uR: 1 });

  const gradePass = gfx.pass(GLSL_COLOR + GLSL_HASH + `
    uniform sampler2D tA, tB;
    uniform float uExp, uBloom, uTone, uCon, uSat, uVig, uGrain, uCA, uHal;
    vec3 agx(vec3 v){
      const mat3 M = mat3(.842479,.042328,.042376,.078434,.878469,.078434,.079224,.079166,.879143);
      v = M * v;
      v = (clamp(log2(max(v, 1e-10)), -12.47393, 4.026069) + 12.47393) / 16.5;
      vec3 x2 = v * v, x4 = x2 * x2;
      v = 15.5*x4*x2 - 40.14*x4*v + 31.96*x4 - 6.868*x2*v + .4298*x2 + .1191*v - .00232;
      const mat3 I = mat3(1.196879,-.052897,-.052972,-.098021,1.151903,-.098043,-.099030,-.098961,1.151074);
      return pow(max(I * v, 0.), vec3(2.2));
    }
    vec3 aces(vec3 x){ return clamp((x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14), 0., 1.); }
    void main(){
      vec2 d = vUv - .5;
      vec3 c = uCA > 0. ? vec3(texture(tA, vUv - d*dot(d,d)*uCA).r, texture(tA, vUv).g, texture(tA, vUv + d*dot(d,d)*uCA).b) : texture(tA, vUv).rgb;
      c = max(c, 0.) + texture(tB, vUv).rgb * uBloom * vec3(1. + uHal*.35, 1., 1. - uHal*.35);
      c *= uExp;
      if(uTone > 1.5) c = aces(c); else if(uTone > .5) c = agx(c);
      c = toSrgb(c);
      c = (c - .5) * uCon + .5;
      c = mix(vec3(luma(c)), c, uSat);
      c *= 1. - uVig * smoothstep(.25, 1.05, length(d * vec2(uRes.x / uRes.y, 1.) * 1.1));
      if(uGrain > 0.) c += (hash13(vec3(gl_FragCoord.xy, fract(uTime*7.3)*97.)) - .5) * uGrain * (1. - abs(luma(c) - .5));
      o = vec4(clamp(c, 0., 1.), 1.);
    }`, { tA: null, tB: null, uExp: 1, uBloom: 0, uTone: 1, uCon: 1, uSat: 1, uVig: 0, uGrain: 0, uCA: 0, uHal: 0 });

  gfx.post = (src, dst, opts = {}) => {
    const { exposure = 1, bloom = 0, threshold = 1, radius = 0.85, tone = "agx", contrast = 1, saturation = 1, vignette = 0, grain = 0, ca = 0, halation = 0, time = 0 } = opts;
    if (bloom > 0) {
      let cur = src;
      for (let i = 0; i < MIP_COUNT; i++) {
        bloomDown.u.tA.value = cur.texture;
        bloomDown.u.uPx.value.set(1 / cur.width, 1 / cur.height);
        bloomDown.u.uFirst.value = i === 0 ? 1 : 0;
        bloomDown.u.uThr.value = threshold;
        bloomDown.render(downMips[i]);
        cur = downMips[i];
      }
      let acc = downMips[MIP_COUNT - 1];
      for (let i = MIP_COUNT - 2; i >= 0; i--) {
        bloomUp.u.tA.value = acc.texture;
        bloomUp.u.tB.value = downMips[i].texture;
        bloomUp.u.uPx.value.set(1 / acc.width, 1 / acc.height);
        bloomUp.u.uR.value = radius;
        bloomUp.render(upMips[i]);
        acc = upMips[i];
      }
    }
    const u = gradePass.u;
    u.tA.value = src.texture; u.tB.value = upMips[0].texture;
    u.uExp.value = exposure; u.uBloom.value = bloom / MIP_COUNT * 1.6;
    u.uTone.value = tone === "aces" ? 2 : tone === "agx" ? 1 : 0;
    u.uCon.value = contrast; u.uSat.value = saturation; u.uVig.value = vignette;
    u.uGrain.value = grain; u.uCA.value = ca; u.uHal.value = halation; u.uTime.value = time;
    gradePass.render(dst);
  };

  const presentPass = gfx.pass(GLSL_HASH + `
    uniform sampler2D tA; uniform float uBlack;
    void main(){
      vec3 c = texture(tA, vUv).rgb * (1. - uBlack);
      float n = hash13(vec3(gl_FragCoord.xy, fract(uTime)*61.)) + hash13(vec3(gl_FragCoord.xy, fract(uTime)*61.+7.)) - 1.;
      vec3 d = c + n / 255.;
      o = vec4(all(greaterThan(c, vec3(.9985))) ? vec3(1.) : d, 1.);
    }`, { tA: null, uBlack: 0 });

  gfx.present = (srcTarget, time = 0, blackout = 0) => {
    presentPass.u.tA.value = srcTarget.texture;
    presentPass.u.uTime.value = time;
    presentPass.u.uBlack.value = blackout;
    presentPass.render(null);
  };

  return gfx;
}
```

## 4. Virtual 1920x1080 Coordinate View and 3D-to-2D Projection

Use `createView` so overlays, labels, and pointer hitboxes operate in fixed `1920x1080` coordinates across any aspect ratio.

```js
function createView() {
  const cam = new THREE.OrthographicCamera(0, 1920, 0, 1080, -10, 10);
  const view = {
    x0: 0, y0: 0, w: 1920, h: 1080, x1: 1920, y1: 1080, scale: 1, ppu: 1, cam,
    resize(pxW, pxH) {
      const s = Math.min(pxW / 1920, pxH / 1080);
      view.scale = view.ppu = s;
      view.w = pxW / s; view.h = pxH / s;
      view.x0 = (1920 - view.w) / 2; view.y0 = (1080 - view.h) / 2;
      view.x1 = view.x0 + view.w; view.y1 = view.y0 + view.h;
      cam.left = view.x0; cam.right = view.x1; cam.top = view.y0; cam.bottom = view.y1;
      cam.updateProjectionMatrix();
    },
    toClip(vx, vy) { return [(vx - view.x0) / view.w * 2 - 1, 1 - (vy - view.y0) / view.h * 2]; },
    fromClip(cx, cy) { return [view.x0 + (cx * 0.5 + 0.5) * view.w, view.y0 + (0.5 - cy * 0.5) * view.h]; }
  };
  return view;
}

function projectBoundsToView(points3D, camera3D, view) {
  let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
  const scratch = new THREE.Vector3();
  for (const pt of points3D) {
    scratch.copy(pt).project(camera3D);
    const vx = view.x0 + (scratch.x * 0.5 + 0.5) * view.w;
    const vy = view.y0 + (-scratch.y * 0.5 + 0.5) * view.h;
    minX = Math.min(minX, vx); minY = Math.min(minY, vy);
    maxX = Math.max(maxX, vx); maxY = Math.max(maxY, vy);
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
}
```

## 5. Font Registration, Instanced GPU Glyph Atlas (`TextBlock`), and SDF `SelectBox`

Load base64 fonts into `document.fonts` before constructing text blocks:

```js
async function loadEmbeddedFonts(specs, fallbackPrefix = "fonts/") {
  const registry = window.__FONTS || {};
  await Promise.all(specs.map(async ([family, file, descriptors]) => {
    const src = registry[file] || fallbackPrefix + file;
    const face = new FontFace(family, `url(${src})`, descriptors);
    await face.load();
    document.fonts.add(face);
  }));
}
```

Each `TextBlock` packs glyphs into a 2D canvas atlas scaled by `Math.min(ppu * raster, 6)` and draws all characters in one `InstancedBufferGeometry` call using a 24-float `InstancedInterleavedBuffer` (`iRect`, `iUv`, `iT`, `iF`, `iC`, `iX`) with premultiplied alpha (`CustomBlending`, `OneFactor`, `OneMinusSrcAlphaFactor`):

```glsl
// TextBlock Vertex Shader (GLSL 300 es)
precision highp float;
in vec2 position;
in vec4 iRect, iUv, iT, iF, iC, iX;
uniform mat4 projectionMatrix, modelViewMatrix;
uniform float uFlip;
out vec2 vUv, vP;
out vec4 vC, vF, vClip;
flat out vec4 vCell;
void main(){
  vec2 c = iRect.xy + iRect.zw * .5;
  vec2 q = position * iRect.zw * iX.xy * iT.z;
  q.x += -q.y * iF.w;
  float s = sin(iT.w), k = cos(iT.w);
  q = vec2(q.x * k - q.y * s, q.x * s + q.y * k);
  vec2 p = c + q + iT.xy;
  vP = p;
  vUv = iUv.xy + (position + .5) * iUv.zw;
  vCell = vec4(iUv.xy, iUv.xy + iUv.zw);
  vC = iC; vF = iF; vClip = vec4(iX.zw, 0., 0.);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p.x, uFlip > .5 ? -p.y : p.y, 0., 1.);
}

// TextBlock Fragment Shader (28-tap Vogel disk blur + line-box clip)
precision highp float;
in vec2 vUv, vP;
in vec4 vC, vF, vClip;
flat in vec4 vCell;
out vec4 o;
uniform sampler2D tA;
uniform vec2 uPx;
uniform float uAlpha, uLinear, uGain, uPpu;
float sampleCell(vec2 u){
  return any(lessThan(u, vCell.xy)) || any(greaterThan(u, vCell.zw)) ? 0. : texture(tA, u).a;
}
void main(){
  if(vF.z > .5 && (vP.y < vClip.x || vP.y > vClip.y)) discard;
  float a, b = vF.y * uPpu;
  if(b < .4) a = sampleCell(vUv);
  else {
    a = 0.; float w = 0.;
    for(int i = 0; i < 28; i++){
      float f = (float(i) + .5) / 28.;
      float r = sqrt(f) * b, t = float(i) * 2.399963, g = exp(-2.2 * f);
      a += g * sampleCell(vUv + vec2(cos(t), sin(t)) * r * uPx);
      w += g;
    }
    a /= w;
  }
  a *= vF.x * uAlpha;
  vec3 c = vC.rgb;
  if(uLinear > .5) c = mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c));
  c *= uGain;
  o = vec4(c * a, a * vC.a);
}
```

For framing chart anomalies or text callouts, render an SDF `SelectBox` quad (`uRect = vec4(x, y, w, h)`) computing box border distance `abs(sdBox2(vP, halfExtents))`, 8 corner/midpoint handle discs (`(-1..1, -1..1)`), optional top rotation stem/knob, and exponential glow falloff.

## 6. Memoized 2x `CanvasTexture` Data Chart Pattern

For crisp 2D axes, tick labels, and parametric curve morphs embedded in WebGL scenes, render at 2x supersampling onto an offscreen canvas and skip redraws when serialized state parameters match the previous frame:

```js
function createMorphingChartTexture(width = 1500, height = 1100) {
  const canvas = document.createElement("canvas");
  canvas.width = width; canvas.height = height;
  const ctx2d = canvas.getContext("2d");
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.NoColorSpace;
  tex.generateMipmaps = false;
  tex.minFilter = THREE.LinearFilter;
  tex.flipY = false;
  let lastKey = "";

  return {
    tex,
    tip: [0, 0],
    draw(morphExp, fadeAxes) {
      const key = `${morphExp.toFixed(3)}:${fadeAxes.toFixed(3)}`;
      if (key === lastKey) return;
      lastKey = key;
      ctx2d.setTransform(2, 0, 0, 2, 0, 0);
      ctx2d.clearRect(0, 0, width / 2, height / 2);
      ctx2d.save();
      ctx2d.globalAlpha = 1 - fadeAxes;
      ctx2d.strokeStyle = "#cfcfcf";
      ctx2d.lineWidth = 1.5;
      for (let i = 0; i <= 5; i++) {
        const y = 460 - i * 70;
        ctx2d.beginPath(); ctx2d.moveTo(80, y); ctx2d.lineTo(680, y); ctx2d.stroke();
      }
      ctx2d.restore();

      ctx2d.strokeStyle = "#2b5cff";
      ctx2d.lineWidth = 4.5;
      ctx2d.lineJoin = "round";
      ctx2d.lineCap = "round";
      ctx2d.beginPath();
      let endX = 680, endY = 120;
      for (let i = 0; i <= 160; i++) {
        const u = i / 160;
        const x = mix(80, 680, u);
        const expY = (Math.exp(5 * u) - 1) / (Math.exp(5) - 1);
        const y = mix(460, 110, mix(u, expY, morphExp));
        if (i === 0) ctx2d.moveTo(x, y); else ctx2d.lineTo(x, y);
        endX = x; endY = y;
      }
      ctx2d.stroke();
      tex.needsUpdate = true;
      this.tip = [endX, endY];
    }
  };
}
```

## 7. Separable 2D Euclidean Distance Transform (CPU SDF Texture)

When extruding or raymarching a 2D shape or metric glyph in GLSL3, rasterize white alpha onto a 2D canvas and run Felzenszwalb-Huttenlocher 1D parabolic lower-envelope passes along columns and rows to build an exact float SDF texture (`THREE.RedFormat`, `THREE.FloatType`) in `O(W * H)` time:

```js
function buildCanvasSdfTexture(label, fontSpecFn, { W = 768, H = 192, size = 150 } = {}) {
  const canvas = document.createElement("canvas");
  canvas.width = W; canvas.height = H;
  const g = canvas.getContext("2d", { willReadFrequently: true });
  g.fillStyle = "#fff";
  g.font = fontSpecFn(size);
  const fit = Math.min(1, (W * 0.94) / g.measureText(label).width);
  g.font = fontSpecFn(size * fit);
  g.textAlign = "center"; g.textBaseline = "alphabetic";
  g.fillText(label, W / 2, H * 0.5 + size * fit * 0.36);

  const rgba = g.getImageData(0, 0, W, H).data;
  const INF = 1e10, total = W * H;
  const outside = new Float64Array(total), inside = new Float64Array(total);
  for (let i = 0; i < total; i++) {
    const a = rgba[i * 4 + 3] / 255;
    if (a >= 1) { inside[i] = 0; outside[i] = INF; }
    else if (a <= 0) { inside[i] = INF; outside[i] = 0; }
    else { inside[i] = Math.max(0, 0.5 - a) ** 2; outside[i] = Math.max(0, a - 0.5) ** 2; }
  }

  const edt1D = (grid, offset, stride, length, v, z, buf) => {
    v[0] = 0; z[0] = -INF; z[1] = INF;
    for (let q = 0; q < length; q++) buf[q] = grid[offset + q * stride];
    for (let q = 1, k = 0; q < length; q++) {
      let s;
      do { const r = v[k]; s = (buf[q] - buf[r] + q * q - r * r) / (q - r) / 2; } while (s <= z[k] && --k > -1);
      k++; v[k] = q; z[k] = s; z[k + 1] = INF;
    }
    for (let q = 0, k = 0; q < length; q++) {
      while (z[k + 1] < q) k++;
      const r = v[k];
      grid[offset + q * stride] = buf[r] + (q - r) * (q - r);
    }
  };

  const maxDim = Math.max(W, H);
  const v = new Int32Array(maxDim), z = new Float64Array(maxDim + 1), buf = new Float64Array(maxDim);
  for (const field of [outside, inside]) {
    for (let x = 0; x < W; x++) edt1D(field, x, W, H, v, z, buf);
    for (let y = 0; y < H; y++) edt1D(field, y * W, 1, W, v, z, buf);
  }

  const sdf = new Float32Array(total);
  for (let i = 0; i < total; i++) sdf[i] = (Math.sqrt(inside[i]) - Math.sqrt(outside[i])) / H;
  const tex = new THREE.DataTexture(sdf, W, H, THREE.RedFormat, THREE.FloatType);
  tex.minFilter = tex.magFilter = THREE.LinearFilter;
  tex.flipY = false; tex.needsUpdate = true;
  return tex;
}
```

## 8. Scene Contract, Homography Portals, and Headless Testing

Solve a 4-corner clip-space quad `[[x0,y0], [x1,y1], [x2,y2], [x3,y3]]` into an inverse projective `THREE.Matrix3` so `portal-in` and `portal-out` transitions zoom smoothly between a chart region and the next full-screen scene:

```js
function solveInverseHomography(quadCorners, outMat3 = new THREE.Matrix3()) {
  const [[h, d], [u, f], [l, c], [a, r]] = quadCorners;
  const p = l - u, x = h - u, v = a - l + u - h;
  const m = c - f, g = d - f, b = r - c + f - d;
  const det = p * g - x * m;
  if (!(Math.abs(det) > 1e-12)) return null;
  const S = (v * g - x * b) / det;
  const M = (p * b - v * m) / det;
  outMat3.set(l - a + S * l, h - a + M * h, a, c - r + S * c, d - r + M * d, r, S, M, 1);
  if (Math.abs(outMat3.determinant()) < 1e-14) return null;
  outMat3.invert();
  const cx = (a + l + u + h) / 4, cy = (r + c + f + d) / 4;
  const el = outMat3.elements;
  if (el[2] * cx + el[5] * cy + el[8] < 0) outMat3.multiplyScalar(-1);
  return outMat3;
}
```

In the portal fragment shader, project `vec3 q = uH * vec3(vUv * 2.0 - 1.0, 1.0); vec2 uv = q.xy / q.z;`, compute anti-aliased quad coverage from `dFdx(uv)` / `dFdy(uv)`, and blend into a linear-space mipmapped copy via `textureGrad(tMip, uv, gx * 0.8, gy * 0.8)` whenever texel-per-pixel derivative exceeds `1.015`.

Each scene implements a uniform contract consumed by the deck controller and `window.__deck.test`:

```js
const exampleScene = {
  id: "metrics",
  title: "Throughput Scaling",
  enterWith: "portal-in",
  hud: { color: "#f2f4f8", font: "monoMed", alpha: 0.75 },
  beats: [
    { dur: 1.4, hold: 2.5, page: "1" },
    { dur: 2.2, delay: 0.15, hold: 3.0, page: "2" }
  ],
  notes: ["Introduce baseline series.", "Advance to reveal divergence."],
  create(ctx) {
    const { gfx } = ctx;
    const overlay = ctx.overlay();
    const heading = ctx.text("Throughput Scaling", { x: 120, y: 110, size: 76, font: "display" });
    overlay.add(heading);
    return {
      async init() {},
      enter(s) {},
      exit(s) {},
      resize() {},
      pointer(kind, vx, vy, s) { return false; },
      portal: {
        in(s) { return { c: [[-0.6, 0.5], [0.6, 0.5], [0.6, -0.5], [-0.6, -0.5]], a: 1 - s.enter, shade: 1 }; }
      },
      update(s) {
        heading.show(s.k(0, 0.0, 1.0, ease.out4), { style: "rise", by: "word", stagger: 0.35 });
      },
      render(target, s) {
        gfx.r.setRenderTarget(target);
        gfx.r.setClearColor(0x101218, 1);
        gfx.r.clear(true, true, false);
        overlay.render(target);
      }
    };
  }
};
```

Expose deterministic inspection methods on `window.__deck.test` and set `window.ready = true` once initialized:

- `await __deck.test.seek(sceneId, beatIndex, secondsIntoBeat, { mx, my })`: Pauses `requestAnimationFrame`, steps simulation at fixed `1/60`s increments up to the target beat and timestamp, and renders one frame.
- `await __deck.test.trans(sceneId, progress01)`: Seeks the predecessor scene to its final beat, starts `scene.enterWith`, steps at `1/60`s to `progress01`, and renders the composite transition frame.
- `__deck.test.perf(sceneId, frames)`: Runs `frames` iterations bookended by `gl.readPixels` synchronization and returns milliseconds per frame.

## 9. Time-Sliced Procedural Web Audio Synthesis (Optional)

When adding UI ticks, scrubber feedback, or ambient data sonification without external audio files:

- Build `AudioBuffer` banks lazily in a background time-sliced work queue (`setTimeout` running generator coroutines `function*` for 3ms per slice) so startup stays non-blocking.
- Synthesize short UI percussive hits (`tick`, `click`, `select`, `whoosh`) using damped sinusoids and zero-delay state-variable biquad filters (`lp`, `bp`, `hp`).
- Synthesize seamless stereo ambient pads by populating harmonic partial bins in frequency domain with random stereo phases above `170 Hz` and running a yielded radix-2 inverse FFT.
- Route sources through `ConvolverNode` (with procedurally generated stereo exponential-noise room/hall impulse responses) -> `DynamicsCompressorNode` -> soft-clip `WaveShaperNode` (`tanh` knee) -> master `GainNode`, unlocking `AudioContext.resume()` on the first pointer or key gesture.
