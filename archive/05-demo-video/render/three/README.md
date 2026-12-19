# Scene3D: the "Jamsil night" 3D module (three.js r187, MIT)

A low-poly world: a stadium on the left, a subway entrance with a gate on the right, a 5x2 alley grid with 7 shops, and 2,400 instanced pills for the crowd. The page draws no text.
The orthographic camera eases between shots. Everything is deterministic: `render(shot, t)` gives the same pixels for any t, called in any order.

## Files
- `vendor/three.iife.min.js`: three r187 bundled as a classic script that sets `window.THREE`, so it works from `file://`. ES modules from `file://` are blocked by CORS in Chromium, so no import map is used.
- `vendor/three.module.js`, `vendor/three.core.js`, `vendor/LICENSE`: the original npm build, kept for reference.
- `scene3d.js`: the module. It is a classic script that sets `window.Scene3D`. If `THREE` is missing, it auto-loads `vendor/three.iife.min.js` from next to itself.
- `demo.html`: a standalone test page (`?shot=surge|waves|home&dsf=2&capture&bg=transparent`). It exposes `window.ready`, `render(t)` and `renderShot(shot,t)`.
- `tools/shots.py`: stills, timing and a determinism check. `tools/mp4.py SHOT out.mp4 [dsf] [sub]` writes a preview mp4.
- `previews/surge.mp4`, `previews/waves.mp4`, `previews/home.mp4`: 30 fps, 1080p, rendered at dsf 2, no subframes.

## Interface
```js
const s = await Scene3D.mount(containerEl, { width:1920, height:1080, dsf:2, background:'paper' /* or 'transparent' */ });
s.render(shotName, t);   // 'surge' | 'waves' | 'home', t = shot-local seconds; renders synchronously
s.shots                  // { surge:{duration:6.5}, waves:{duration:10, waveTimes:[0.3,2.6,4.9]}, home:{duration:4.5} }
s.waveTimes              // [0.3, 2.6, 4.9]: release moment of wave 1/2/3 (waves-local seconds)
s.shopLightTimes         // per-shop time each window turns blue (waves-local s; >10 = lights during "home")
s.canvas                 // the WebGL canvas (preserveDrawingBuffer:true)
```
`Scene3D.shots` and `Scene3D.waveTimes` are also available before mount.

| shot | length | what happens |
|---|---|---|
| surge | 6.5 s | The full stadium empties between 0.15 and 1.6 s. Everyone walks the rim, goes out the exits and down the avenue. A dense queue piles up at the station gate and by about 6 s reaches back along the whole avenue toward the stadium (gate throughput is 120 per second against 2,400 arrivals). The shops stay grey. |
| waves | 10 s | Three zones leave at 0.3, 2.6 and 4.9 s, each spread over about 0.9 s. About 36% of each wave turns blue and peels into the alleys. Shop windows turn accent blue one by one, and blue route lines trace each path. The station queue stays short, a few rows at the gate (throughput 280 per second). |
| home | 4.5 s | Continues the waves simulation (t = 10 + t). The camera pulls up and back. Thin blue lines run from the shops out to 9 home clusters at the map edges, with small blue pills travelling along them. |

The top-left of the frame is left as empty paper for the text overlay.

## Embedding in the comp
```html
<div id="s3d" style="position:absolute;inset:0;width:1920px;height:1080px"></div>
<script src="three/vendor/three.iife.min.js"></script>
<script src="three/scene3d.js"></script>
```
```js
// ready step
window.s3d = await Scene3D.mount(document.getElementById('s3d'), {width:1920, height:1080, dsf: DSF, background:'transparent'});
// in each shot's update(tLocal)
s3d.render('waves', tLocal);   // sync wave callouts to s3d.waveTimes
```
Pass the same `dsf` as Playwright's `device_scale_factor` so the canvas stays sharp. The canvas buffer is `width*dsf` by `height*dsf`, displayed at CSS size.

## Performance (headless Chromium with SwiftShader, 1920x1080, dsf 2)
- mount, including the crowd simulation precompute: about 0.7 s
- `render()` JS call: under 1 ms. Most of the per-frame cost is the SwiftShader rasterise and screenshot: about 650 ms per frame including `#stage` screenshot at dsf 2 (about 270 ms at dsf 1).
- Determinism: waves t=5.3 rendered before and after surge, home and waves frames gives a max pixel difference of 0.
