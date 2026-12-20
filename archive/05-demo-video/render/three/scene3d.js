/* N차로 3D scene module — "Jamsil night" low-poly world.
 * Classic script (works from file://). Needs window.THREE (vendor/three.iife.min.js);
 * if missing, it loads it from ./vendor next to this file.
 *
 *   const s = await Scene3D.mount(el, {width:1920, height:1080, dsf:2, background:'paper'|'transparent'});
 *   s.render('surge'|'waves'|'home', tSeconds);   // synchronous, deterministic
 *   s.shots   -> {surge:{duration}, waves:{duration, waveTimes}, home:{duration}}
 *   s.waveTimes -> [w1, w2, w3]  (shot-local seconds in "waves")
 */
(function () {
  'use strict';
  var SCRIPT_SRC = (document.currentScript && document.currentScript.src) || '';

  var C = {
    paper: '#F8F7F4', white: '#FFFFFF', bldg2: '#E5E8EB', ink: '#191F28',
    accent: '#1F5BFF', grey: '#8B95A1', grey2: '#D1D6DB', lot: '#EFEEEA'
  };
  var FPS = 30;
  var SHOTS = {
    surge: { duration: 6.5 },
    waves: { duration: 10.0, waveTimes: [0.3, 2.6, 4.9] },
    home: { duration: 4.5 }
  };

  function loadThree() {
    if (window.THREE) return Promise.resolve(window.THREE);
    var base = SCRIPT_SRC ? SCRIPT_SRC.replace(/[^\/]*$/, '') : './';
    return new Promise(function (res, rej) {
      var s = document.createElement('script');
      s.src = base + 'vendor/three.iife.min.js';
      s.onload = function () { res(window.THREE); };
      s.onerror = rej;
      document.head.appendChild(s);
    });
  }

  function rng(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function smooth(x) { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); }
  function easeIO(x) { x = clamp(x, 0, 1); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
  function lerp(a, b, k) { return a + (b - a) * k; }

  /* ---------------- world layout ---------------- */
  var STAD = { x: -38, z: 4, rIn: 5.2, rOut: 11, h: 3.6 };
  var AVE = { z0: 10.2, z1: 17.8, zc: 14, x0: -26, x1: 43 };
  var LANES = [-10, 0, 10, 20];
  var LANE_W = 2.4, ALLEY_Z = -6;
  var GATE_X = 43.2;
  function standY(r) { return 0.55 + (r - STAD.rIn) / (STAD.rOut - STAD.rIn) * STAD.h; }

  // shops: box [x0,x1]x[z0,z1], h, door point, lane used from avenue, face
  var SHOPS = [
    { b: [-5.0, -1.6, 2.0, 8.4], h: 2.2, face: '+x', door: [-0.4, 5.2], lane: 0, wave: 0 },
    { b: [5.2, 8.6, -4.6, 1.0], h: 2.4, face: '+x', door: [9.6, -1.8], lane: 10, wave: 0 },
    { b: [15.2, 18.6, 3.0, 8.4], h: 2.2, face: '+x', door: [19.6, 5.7], lane: 20, wave: 0 },
    { b: [-8.6, -4.6, -11.5, -7.4], h: 2.3, face: '+z', door: [-6.6, -6.2], lane: -10, wave: 1 },
    { b: [1.6, 5.2, -11.5, -7.4], h: 2.2, face: '+z', door: [3.4, -6.2], lane: 0, wave: 1 },
    { b: [14.6, 18.4, -11.5, -7.4], h: 2.4, face: '+z', door: [16.5, -6.2], lane: 20, wave: 2 },
    { b: [21.6, 25.2, -11.5, -7.4], h: 2.2, face: '+z', door: [23.4, -6.2], lane: 20, wave: 2 }
  ];
  function shopRoute(s) { // polyline from plaza to door (x,z pairs)
    var pts = [[-22, 12.4], [s.lane, 12.4]];
    if (s.face === '+x') { pts.push([s.lane, s.door[1]]); pts.push([s.door[0], s.door[1]]); }
    else { pts.push([s.lane, ALLEY_Z]); pts.push([s.door[0], ALLEY_Z]); }
    return pts;
  }
  var HOMES = [[-92, -52], [-38, -66], [18, -70], [70, -58], [104, -16], [100, 40], [44, 60], [-28, 62], [-96, 26]].map(function (h) { return [h[0] * 1.05, h[1] * 1.1]; });

  /* ---------------- crowd simulation (precomputed, deterministic) ---------------- */
  var N = 2400;
  function simulate(mode, tEnd) {
    var R = rng(mode === 'surge' ? 1101 : 2202);
    var steps = Math.ceil(tEnd * FPS) + 1;
    var pos = new Float32Array(steps * N * 3), vis = new Float32Array(steps * N), blue = new Float32Array(steps * N);
    var ag = [];
    var exits = [-60, -20, 20, 60, 100].map(function (d) { return d * Math.PI / 180; });
    var wt = SHOTS.waves.waveTimes;
    var shopCount = SHOPS.map(function () { return 0; });
    var shopT = SHOPS.map(function () { return { start: 1e9, door: 1e9 }; });
    for (var i = 0; i < N; i++) {
      var a = R() * Math.PI * 2 - Math.PI;
      var r = 5.9 + Math.sqrt(R()) * 4.6;
      var seat = [STAD.x + Math.cos(a) * r, standY(r) + 0.3, STAD.z + Math.sin(a) * r];
      var deg = a * 180 / Math.PI;
      var zone = (deg >= -60 && deg < 60) ? 0 : (deg >= 60 && deg < 180) ? 1 : 2;
      var rel, toShop = -1;
      var lat = (R() * 2 - 1) * 3.3;
      if (mode === 'surge') { rel = 0.15 + R() * 1.4; }
      else {
        rel = wt[zone] + R() * 0.9;
        if (R() < 0.36) {
          var cand = SHOPS.map(function (s, k) { return k; }).filter(function (k) { return SHOPS[k].wave === zone; });
          if (zone > 0 && R() < 0.3) cand = [0, 1, 2];
          toShop = cand[Math.floor(R() * cand.length)];
        }
      }
      // waypoints: rim at own angle -> along rim to nearest exit -> outside -> plaza
      var best = exits[0], bd = 1e9;
      exits.forEach(function (e) { var d = Math.abs(Math.atan2(Math.sin(a - e), Math.cos(a - e))); if (d < bd) { bd = d; best = e; } });
      var wp = [];
      var rimR = STAD.rOut - 0.5, rimY = standY(rimR) + 0.3;
      var da = Math.atan2(Math.sin(best - a), Math.cos(best - a));
      var nArc = Math.max(1, Math.ceil(Math.abs(da) / 0.3));
      for (var k = 0; k <= nArc; k++) {
        var aa = a + da * k / nArc;
        wp.push([STAD.x + Math.cos(aa) * rimR, rimY, STAD.z + Math.sin(aa) * rimR]);
      }
      wp.push([STAD.x + Math.cos(best) * (STAD.rOut + 4.5), 0.3, STAD.z + Math.sin(best) * (STAD.rOut + 4.5)]);
      var plazaIdx = wp.length;
      wp.push([-22, 0.3, AVE.zc + lat * 0.8]);
      var cluster = null;
      if (toShop >= 0) {
        var s = SHOPS[toShop];
        var route = shopRoute(s);
        var j = (R() * 2 - 1) * 0.7;
        wp.push([s.lane + j, 0.3, AVE.zc + lat * 0.25]);
        for (var q = 2; q < route.length; q++) wp.push([route[q][0] + (q === route.length - 1 ? 0 : j), 0.3, route[q][1] + (q === route.length - 1 ? 0 : j * 0.6)]);
        var idx = shopCount[toShop]++;
        if (idx < 18) { // stays outside, small cluster on the lane in front of the door
          var ang = R() * Math.PI * 2, rr = 0.5 + Math.sqrt(R()) * 1.3;
          var cx = s.door[0] + (s.face === '+x' ? 0.9 : 0), cz = s.door[1] + (s.face === '+z' ? 0.9 : 0);
          cluster = [cx + Math.cos(ang) * rr * (s.face === '+x' ? 0.55 : 1), 0.3, cz + Math.sin(ang) * rr * (s.face === '+z' ? 0.55 : 1)];
          wp.push(cluster);
        }
      } else {
        wp.push([GATE_X - 0.6, 0.3, AVE.zc + lat]);
      }
      ag.push({ p: seat.slice(), wp: wp, wi: 0, rel: rel, sp: (20 + R() * 6), rimSp: 13 + R() * 3, state: 0, toShop: toShop,
        plazaIdx: plazaIdx, stay: !!cluster, vis: 1, blue: 0, lat: lat, jx: (R() - 0.5) * 0.24, jz: (R() - 0.5) * 0.24, slot: -1 });
    }
    // queue
    var queue = [], served = 0, cap = 0, MU = mode === "surge" ? 120 : 280, COLS = 13;
    function slotPos(k, g) {
      var row = Math.floor(k / COLS), col = g.slot >= 0 ? g.slot % COLS : k % COLS;
      return [GATE_X - 0.8 - row * 0.5 + g.jx, 0.3, AVE.z0 + 0.5 + col * 0.52 + g.jz];
    }
    function moveTo(g, tgt, d) {
      var dx = tgt[0] - g.p[0], dy = tgt[1] - g.p[1], dz = tgt[2] - g.p[2];
      var L = Math.sqrt(dx * dx + dy * dy + dz * dz);
      if (L <= d) { g.p[0] = tgt[0]; g.p[1] = tgt[1]; g.p[2] = tgt[2]; return d - L; }
      g.p[0] += dx / L * d; g.p[1] += dy / L * d; g.p[2] += dz / L * d; return -1;
    }
    var dt = 1 / FPS;
    for (var st = 0; st < steps; st++) {
      var t = st * dt;
      var qLen = queue.length - served;
      var tailX = GATE_X - 0.8 - Math.ceil(Math.max(qLen, 0) / COLS) * 0.5 - 0.4;
      for (var n = 0; n < N; n++) {
        var g = ag[n];
        if (g.state === 0 && t >= g.rel) g.state = 1;
        if (g.state === 1) { // walking waypoints
          var d = (g.wi < g.plazaIdx ? g.rimSp : g.sp) * dt;
          while (d > 0 && g.wi < g.wp.length) {
            var rem = moveTo(g, g.wp[g.wi], d);
            if (rem >= 0) {
              if (g.wi === g.plazaIdx && g.toShop >= 0) shopT[g.toShop].start = Math.min(shopT[g.toShop].start, t);
              g.wi++; d = rem;
            } else d = 0;
          }
          if (g.toShop >= 0 && g.wi >= g.plazaIdx + 1) g.blue = Math.min(1, g.blue + dt / 0.35);
          if (g.toShop < 0 && g.wi > g.plazaIdx && (g.p[0] >= tailX || g.wi >= g.wp.length)) { g.state = 2; g.slot = queue.length; queue.push(n); }
          if (g.toShop >= 0 && g.wi >= g.wp.length) {
            shopT[g.toShop].door = Math.min(shopT[g.toShop].door, t);
            g.state = g.stay ? 5 : 4;
          }
        } else if (g.state === 2) { // in queue
          var rank = g.slot - served;
          moveTo(g, slotPos(Math.max(rank, 0), g), 7 * dt);
        } else if (g.state === 3) { // served: into station
          if (moveTo(g, [GATE_X + 3.5, 0.3, g.p[2]], 6 * dt) >= 0 || g.p[0] > GATE_X + 1) g.vis = Math.max(0, g.vis - dt / 0.3);
        } else if (g.state === 4) { // entered shop
          g.vis = Math.max(0, g.vis - dt / 0.3);
        }
      }
      // serve
      cap += MU * dt;
      while (cap >= 1 && served < queue.length) {
        var f = ag[queue[served]];
        var sp = slotPos(0, f);
        if (Math.abs(f.p[0] - sp[0]) > 6) break;
        f.state = 3; served++; cap -= 1;
      }
      if (served >= queue.length) cap = Math.min(cap, 1);
      var o = st * N;
      for (n = 0; n < N; n++) {
        g = ag[n];
        pos[(o + n) * 3] = g.p[0]; pos[(o + n) * 3 + 1] = g.p[1]; pos[(o + n) * 3 + 2] = g.p[2];
        vis[o + n] = g.vis; blue[o + n] = g.blue;
      }
    }
    return { steps: steps, pos: pos, vis: vis, blue: blue, shopT: shopT };
  }

  /* ---------------- mount ---------------- */
  async function mount(container, opts) {
    opts = opts || {};
    var THREE = await loadThree();
    var W = opts.width || 1920, H = opts.height || 1080, dsf = opts.dsf || 1;
    var transparent = opts.background === 'transparent';

    var renderer = new THREE.WebGLRenderer({ antialias: true, alpha: transparent, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(dsf);
    renderer.setSize(W, H);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.shadowMap.autoUpdate = true;
    if (transparent) renderer.setClearColor(0x000000, 0); else renderer.setClearColor(new THREE.Color(C.paper), 1);
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.width = W + 'px';
    renderer.domElement.style.height = H + 'px';
    container.appendChild(renderer.domElement);

    var scene = new THREE.Scene();
    var cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 1, 2000);

    // lights: soft sky + one key light with soft shadows
    scene.add(new THREE.HemisphereLight(0xffffff, new THREE.Color('#E9E7E1'), 2.1));
    var key = new THREE.DirectionalLight(0xffffff, 1.55);
    key.position.set(-40, 90, 60);
    key.target.position.set(0, 0, 0);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.radius = 6;
    key.shadow.bias = -0.0008;
    var sc = key.shadow.camera; sc.left = -150; sc.right = 150; sc.top = 110; sc.bottom = -110; sc.near = 10; sc.far = 300;
    scene.add(key); scene.add(key.target);

    var M = {
      white: new THREE.MeshLambertMaterial({ color: C.white }),
      bldg2: new THREE.MeshLambertMaterial({ color: C.bldg2 }),
      lot: new THREE.MeshLambertMaterial({ color: C.lot }),
      grey2: new THREE.MeshLambertMaterial({ color: C.grey2 }),
      ink: new THREE.MeshLambertMaterial({ color: C.ink }),
      field: new THREE.MeshLambertMaterial({ color: '#E7EAE6' }),
      edge: new THREE.LineBasicMaterial({ color: C.ink, transparent: true, opacity: 0.16 }),
      route: new THREE.MeshBasicMaterial({ color: C.accent, side: THREE.DoubleSide }),
      shadow: new THREE.ShadowMaterial({ opacity: 0.075 })
    };

    function addEdges(mesh) {
      var e = new THREE.LineSegments(new THREE.EdgesGeometry(mesh.geometry, 20), M.edge);
      e.position.copy(mesh.position); e.rotation.copy(mesh.rotation);
      scene.add(e); return e;
    }
    function box(x0, x1, z0, z1, y0, h, mat, opt) {
      var m = new THREE.Mesh(new THREE.BoxGeometry(x1 - x0, h, z1 - z0), mat);
      m.position.set((x0 + x1) / 2, y0 + h / 2, (z0 + z1) / 2);
      m.castShadow = !(opt && opt.noCast); m.receiveShadow = true;
      scene.add(m);
      if (!(opt && opt.noEdge)) addEdges(m);
      return m;
    }

    // shadow catcher ground (paper stays paper; only soft shadows show)
    var gnd = new THREE.Mesh(new THREE.PlaneGeometry(600, 600), M.shadow);
    gnd.rotation.x = -Math.PI / 2; gnd.receiveShadow = true; scene.add(gnd);

    var R = rng(77);
    // ---- block lots + buildings
    var cellsX = [[-14.2, -11.2], [-8.8, -1.2], [1.2, 8.8], [11.2, 18.8], [21.2, 28.8]];
    var rowsZ = [[-4.8, 8.8], [-20.4, -7.2]];
    rowsZ.forEach(function (rz, ri) {
      cellsX.forEach(function (cx) {
        box(cx[0], cx[1], rz[0], rz[1], 0, 0.14, M.lot, { noCast: true, noEdge: true });
        var mx = (cx[1] - cx[0]) > 4 ? (cx[0] + cx[1]) / 2 + (R() - 0.5) * 1.2 : null;
        var mz = (rz[0] + rz[1]) / 2 + (R() - 0.5) * 2;
        var subs = [];
        var xs = mx === null ? [[cx[0], cx[1]]] : [[cx[0], mx], [mx, cx[1]]];
        var zs = [[rz[0], mz], [mz, rz[1]]];
        xs.forEach(function (sx) { zs.forEach(function (sz) { subs.push([sx[0] + 0.25, sx[1] - 0.25, sz[0] + 0.25, sz[1] - 0.25]); }); });
        subs.forEach(function (b) {
          var cxm = (b[0] + b[1]) / 2, czm = (b[2] + b[3]) / 2;
          var hit = SHOPS.some(function (s) { return cxm > s.b[0] - 0.5 && cxm < s.b[1] + 0.5 && czm > s.b[2] - 1.5 && czm < s.b[3] + 1.5 || (s.b[0] < b[1] && s.b[1] > b[0] && s.b[2] < b[3] && s.b[3] > b[2]); });
          var h = ri === 1 ? 3 + R() * 5.5 : 2.2 + R() * 3.4;
          if (hit) {
            // trim this sub-lot around the shop: small low building on remaining part
            return;
          }
          box(b[0], b[1], b[2], b[3], 0.14, h, R() < 0.55 ? M.white : M.bldg2);
        });
      });
    });
    // fillers next to shops so lots don't look empty
    [[-8.4, -5.6, 2.0, 8.4, 3.6], [1.6, 4.8, -4.6, 1.0, 4.2], [11.6, 14.8, 3.0, 8.4, 3.2], [-4.2, -1.6, -11.5, -7.4, 4.8],
      [5.6, 8.4, -11.5, -7.4, 3.4], [11.6, 14.2, -11.5, -7.4, 5.2], [25.6, 28.4, -11.5, -7.4, 3.8], [-8.4, -1.6, -4.4, 1.6, 2.8],
      [1.6, 8.4, 1.4, 8.4, 3.0], [-8.4, -1.6, -20.0, -12.0, 6.2], [1.6, 8.4, -20.0, -12.0, 5.0], [11.6, 18.4, -20.0, -12.0, 7.0],
      [21.6, 28.4, -20.0, -12.0, 4.6], [11.6, 14.8, -4.4, 2.6, 4.0], [15.2, 18.4, -4.4, 2.6, 2.6], [21.6, 28.4, -4.4, 8.4, 3.4]
    ].forEach(function (f, k) { box(f[0], f[1], f[2], f[3], 0.14, f[4], k % 3 === 1 ? M.bldg2 : M.white); });

    // ---- shops
    var shopMeshes = SHOPS.map(function (s) {
      var bodyMat = new THREE.MeshLambertMaterial({ color: C.grey2 });
      box(s.b[0], s.b[1], s.b[2], s.b[3], 0.14, s.h, bodyMat);
      // awning-free flat roof slab
      box(s.b[0] - 0.15, s.b[1] + 0.15, s.b[2] - 0.15, s.b[3] + 0.15, 0.14 + s.h, 0.22, M.white);
      var winMat = new THREE.MeshBasicMaterial({ color: C.grey });
      var win;
      if (s.face === '+x') {
        win = new THREE.Mesh(new THREE.BoxGeometry(0.08, s.h * 0.58, (s.b[3] - s.b[2]) * 0.74), winMat);
        win.position.set(s.b[1] + 0.05, 0.14 + s.h * 0.42, (s.b[2] + s.b[3]) / 2);
      } else {
        win = new THREE.Mesh(new THREE.BoxGeometry((s.b[1] - s.b[0]) * 0.74, s.h * 0.58, 0.08), winMat);
        win.position.set((s.b[0] + s.b[1]) / 2, 0.14 + s.h * 0.42, s.b[3] + 0.05);
      }
      scene.add(win);
      return { body: bodyMat, win: winMat };
    });

    // ---- stadium (low-poly bowl)
    var prof = [[STAD.rIn, 0], [STAD.rIn, 0.55], [STAD.rOut - 0.3, 0.55 + STAD.h], [STAD.rOut + 0.4, 0.55 + STAD.h], [STAD.rOut + 0.4, 0]]
      .map(function (p) { return new THREE.Vector2(p[0], p[1]); });
    var bowlG = new THREE.LatheGeometry(prof, 32);
    var bowl = new THREE.Mesh(bowlG, new THREE.MeshLambertMaterial({ color: C.white, side: THREE.DoubleSide, flatShading: true }));
    bowl.position.set(STAD.x, 0, STAD.z); bowl.castShadow = true; bowl.receiveShadow = true; scene.add(bowl);
    var rimE = new THREE.LineSegments(new THREE.EdgesGeometry(bowlG, 35), M.edge); rimE.position.copy(bowl.position); scene.add(rimE);
    var field = new THREE.Mesh(new THREE.CylinderGeometry(STAD.rIn, STAD.rIn, 0.1, 32), M.field);
    field.position.set(STAD.x, 0.05, STAD.z); field.receiveShadow = true; scene.add(field);
    var plaza = new THREE.Mesh(new THREE.CylinderGeometry(STAD.rOut + 3.2, STAD.rOut + 3.2, 0.1, 40), M.lot);
    plaza.position.set(STAD.x, 0.0, STAD.z); plaza.receiveShadow = true; scene.add(plaza);

    // ---- avenue edge lots (sidewalk strips) and station
    box(AVE.x0, 41.5, AVE.z1 + 0.3, AVE.z1 + 8.2, 0, 0.14, M.lot, { noCast: true, noEdge: true });
    // low buildings across the avenue
    var fx = -20;
    var RF = rng(9);
    while (fx < 38) {
      var w = 4 + RF() * 5;
      box(fx, Math.min(fx + w, 40), AVE.z1 + 2.8, AVE.z1 + 7.5, 0.14, 0.5 + RF() * 0.6, RF() < 0.5 ? M.white : M.bldg2);
      fx += w + 1.2;
    }
    // station
    box(44.2, 56, 4, 24, 0, 0.14, M.lot, { noCast: true, noEdge: true });
    box(46.4, 55, 6, 22, 0.14, 4.8, M.white);
    box(46.0, 55.4, 5.6, 22.4, 4.94, 0.3, M.bldg2);
    // entrance canopy + gate frame
    box(GATE_X + 0.2, 46.4, 9.6, 18.4, 3.2, 0.32, M.white);
    box(GATE_X + 0.2, GATE_X + 0.7, 9.6, 10.1, 0.14, 3.1, M.bldg2);
    box(GATE_X + 0.2, GATE_X + 0.7, 17.9, 18.4, 0.14, 3.1, M.bldg2);
    for (var gi = 0; gi < 7; gi++) {
      var gz = 10.6 + gi * 1.15;
      box(GATE_X + 0.25, GATE_X + 1.4, gz, gz + 0.28, 0.14, 1.0, M.grey2, { noEdge: true });
    }
    // dark stair opening
    box(GATE_X + 1.6, 46.3, 10.4, 17.6, 0.12, 0.06, new THREE.MeshBasicMaterial({ color: '#C9CED4' }), { noCast: true, noEdge: true });

    // ---- homes at the edges (seen in "home")
    var RH = rng(31);
    var homeGroup = new THREE.Group(); scene.add(homeGroup);
    var _sceneAdd = scene.add.bind(scene);
    scene.add = function (o) { return homeGroup.add(o); };
    HOMES.forEach(function (hp) {
      var n = 5 + Math.floor(RH() * 4);
      box(hp[0] - 8, hp[0] + 8, hp[1] - 6, hp[1] + 6, 0, 0.14, M.lot, { noCast: true, noEdge: true });
      for (var k = 0; k < n; k++) {
        var x = hp[0] + (RH() - 0.5) * 12, z = hp[1] + (RH() - 0.5) * 8;
        var hw = 1.6 + RH() * 0.8, hh = 1.4 + RH() * 0.8;
        box(x - hw, x + hw, z - 1.4, z + 1.4, 0.14, hh, RH() < 0.6 ? M.white : M.bldg2);
        var roof = new THREE.Mesh(new THREE.CylinderGeometry(1.75, 1.75, hw * 2, 3), M.white);
        roof.rotation.z = Math.PI / 2; roof.scale.set(1, 1, 0.55);
        roof.position.set(x, 0.14 + hh + 0.4, z); roof.castShadow = true; scene.add(roof); addEdges(roof);
      }
    });

    scene.add = _sceneAdd;
    // ---- ribbons (route lines)
    function ribbon(pts, width, y) {
      // pts: [[x,z],...]; returns mesh with reveal(dist)
      var samp = [], cum = [0];
      for (var i = 0; i < pts.length - 1; i++) {
        var a = pts[i], b = pts[i + 1], L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.ceil(L / 0.3));
        for (var k = 0; k < n; k++) samp.push([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n]);
      }
      samp.push(pts[pts.length - 1]);
      for (i = 1; i < samp.length; i++) cum.push(cum[i - 1] + Math.hypot(samp[i][0] - samp[i - 1][0], samp[i][1] - samp[i - 1][1]));
      var P = [], I = [];
      for (i = 0; i < samp.length; i++) {
        var p0 = samp[Math.max(0, i - 1)], p1 = samp[Math.min(samp.length - 1, i + 1)];
        var dx = p1[0] - p0[0], dz = p1[1] - p0[1], l = Math.hypot(dx, dz) || 1;
        var nx = -dz / l * width / 2, nz = dx / l * width / 2;
        P.push(samp[i][0] + nx, y, samp[i][1] + nz, samp[i][0] - nx, y, samp[i][1] - nz);
        if (i > 0) { var v = i * 2; I.push(v - 2, v - 1, v, v - 1, v + 1, v); }
      }
      var g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
      g.setIndex(I);
      var m = new THREE.Mesh(g, M.route); m.renderOrder = 2; scene.add(m);
      var total = cum[cum.length - 1];
      return {
        mesh: m, total: total,
        reveal: function (d) {
          if (d <= 0) { m.visible = false; return; }
          m.visible = true;
          var n = 0; while (n < cum.length - 1 && cum[n + 1] <= d) n++;
          g.setDrawRange(0, n * 6);
        },
        at: function (d) { // point along polyline
          d = clamp(d, 0, total);
          var n = 0; while (n < cum.length - 2 && cum[n + 1] < d) n++;
          var k = (d - cum[n]) / ((cum[n + 1] - cum[n]) || 1);
          return [lerp(samp[n][0], samp[n + 1][0], k), lerp(samp[n][1], samp[n + 1][1], k)];
        }
      };
    }
    var shopRibbons = SHOPS.map(function (s, i) {
      var pts = shopRoute(s).map(function (p, k) { return k < 2 ? [p[0], p[1] - 1.8 + i * 0.0] : p; });
      pts[pts.length - 1] = s.door;
      return ribbon(pts, 0.26, 0.1 + i * 0.001);
    });
    var homeRibbons = [];
    var homeFor = [0, 7, 2, 3, 1, 4, 5, 8, 6]; // home index per line (9 lines, shop = k%7)
    HOMES.forEach(function (hp, k) {
      var s = SHOPS[k % 7];
      var front = hp[1] > 0;
      var zb = front ? 21.4 + (k % 3) * 1.2 : -22.0 - (k % 4) * 1.3;
      var laneX = s.face === '+x' ? s.lane : s.door[0];
      var start = s.face === '+x' ? [s.lane, s.door[1]] : [s.door[0], ALLEY_Z];
      var pts = [s.door, start];
      if (front && Math.abs(hp[0]) > 90) zb = hp[1];
      pts.push([laneX, zb]); pts.push([hp[0], zb]); pts.push([hp[0], hp[1] + (front ? -3 : 3)]);
      homeRibbons.push(ribbon(pts, 0.42, 0.12));
    });

    // ---- crowd
    var pillG = new THREE.CapsuleGeometry(0.17, 0.34, 2, 6);
    var crowdMat = new THREE.MeshLambertMaterial({ color: 0xffffff });
    var crowd = new THREE.InstancedMesh(pillG, crowdMat, N);
    crowd.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    crowd.frustumCulled = false;
    scene.add(crowd);
    var NDOT = 9 * 6;
    var dots = new THREE.InstancedMesh(new THREE.CapsuleGeometry(0.3, 0.5, 2, 6), new THREE.MeshLambertMaterial({ color: C.accent }), NDOT);
    dots.frustumCulled = false; scene.add(dots);
    var cInk = new THREE.Color(C.ink), cBlue = new THREE.Color(C.accent), tmpC = new THREE.Color();
    var mtx = new THREE.Matrix4(), q = new THREE.Quaternion(), vP = new THREE.Vector3(), vS = new THREE.Vector3();

    var sims = { surge: simulate('surge', SHOTS.surge.duration + 0.5), waves: simulate('waves', SHOTS.waves.duration + SHOTS.home.duration + 0.5) };

    function applyCrowd(sim, t) {
      var f = clamp(t * FPS, 0, sim.steps - 1), i0 = Math.floor(f), i1 = Math.min(i0 + 1, sim.steps - 1), k = f - i0;
      var o0 = i0 * N, o1 = i1 * N;
      for (var n = 0; n < N; n++) {
        var a = (o0 + n) * 3, b = (o1 + n) * 3;
        var v = lerp(sim.vis[o0 + n], sim.vis[o1 + n], k);
        vP.set(lerp(sim.pos[a], sim.pos[b], k), lerp(sim.pos[a + 1], sim.pos[b + 1], k), lerp(sim.pos[a + 2], sim.pos[b + 2], k));
        vS.setScalar(v < 0.02 ? 0 : v);
        mtx.compose(vP, q, vS);
        crowd.setMatrixAt(n, mtx);
        tmpC.copy(cInk).lerp(cBlue, lerp(sim.blue[o0 + n], sim.blue[o1 + n], k));
        crowd.setColorAt(n, tmpC);
      }
      crowd.instanceMatrix.needsUpdate = true;
      if (crowd.instanceColor) crowd.instanceColor.needsUpdate = true;
    }
    var cGrey = new THREE.Color(C.grey), cGrey2 = new THREE.Color(C.grey2), cWhite = new THREE.Color(C.white);
    function applyShops(sim, t) {
      SHOPS.forEach(function (s, i) {
        var lit = sim ? smooth((t - sim.shopT[i].door) / 0.4) : 0;
        shopMeshes[i].win.color.copy(cGrey).lerp(cBlue, lit);
        shopMeshes[i].body.color.copy(cGrey2).lerp(cWhite, lit);
      });
    }
    function applyShopRoutes(sim, t, full) {
      shopRibbons.forEach(function (rb, i) {
        if (!sim) { rb.reveal(0); return; }
        var st = sim.shopT[i];
        if (full) { rb.reveal(st.door < 1e8 ? rb.total + 1 : 0); return; }
        var p = (t - st.start) / Math.max(0.3, st.door - st.start);
        rb.reveal(st.start > 1e8 ? 0 : clamp(p, 0, 1) * (rb.total + 0.5));
      });
    }

    // camera rig
    var CAMS = {
      surge: function (t) { var k = easeIO(t / SHOTS.surge.duration); return { tx: lerp(-1, 3, k), tz: lerp(-3.5, -2.5, k), vh: lerp(68, 62, k), el: 38, az: 24 }; },
      waves: function (t) { var k = easeIO(t / SHOTS.waves.duration); return { tx: lerp(-1, 5, k), tz: lerp(-3.5, -5, k), vh: lerp(68, 58, k), el: lerp(38, 42, k), az: lerp(24, 20, k) }; },
      home: function (t) { var k = easeIO(t / SHOTS.home.duration); return { tx: lerp(5, 2, k), tz: lerp(-5, -4, k), vh: lerp(58, 120, k), el: lerp(42, 60, k), az: lerp(20, 14, k) }; }
    };
    function setCam(c) {
      var asp = W / H;
      cam.left = -c.vh * asp / 2; cam.right = c.vh * asp / 2; cam.top = c.vh / 2; cam.bottom = -c.vh / 2;
      var el = c.el * Math.PI / 180, az = c.az * Math.PI / 180, D = 400;
      cam.position.set(c.tx + Math.sin(az) * Math.cos(el) * D, Math.sin(el) * D, c.tz + Math.cos(az) * Math.cos(el) * D);
      cam.lookAt(c.tx, 0, c.tz);
      cam.updateProjectionMatrix();
    }

    function homeDots(t, on) {
      var idx = 0;
      homeRibbons.forEach(function (rb, k) {
        for (var j = 0; j < 6; j++) {
          var t0 = 0.5 + k * 0.12 + j * 0.28;
          var u = (t - t0) / 2.6;
          var v = on ? smooth(u / 0.08) * (1 - smooth((u - 0.92) / 0.08)) : 0;
          if (u < 0 || u > 1) v = 0;
          var p = rb.at(easeIO(clamp(u, 0, 1)) * rb.total);
          vP.set(p[0], 0.5, p[1]); vS.setScalar(v);
          mtx.compose(vP, q, vS); dots.setMatrixAt(idx++, mtx);
        }
      });
      dots.instanceMatrix.needsUpdate = true;
    }

    function render(shot, t) {
      t = Math.max(0, +t || 0);
      if (!CAMS[shot]) shot = 'surge';
      setCam(CAMS[shot](t));
      homeGroup.visible = shot !== 'surge';
      if (shot === 'surge') {
        applyCrowd(sims.surge, t); applyShops(null, t); applyShopRoutes(null, t);
        homeRibbons.forEach(function (r) { r.reveal(0); }); homeDots(t, false);
      } else if (shot === 'waves') {
        applyCrowd(sims.waves, t); applyShops(sims.waves, t); applyShopRoutes(sims.waves, t);
        homeRibbons.forEach(function (r) { r.reveal(0); }); homeDots(t, false);
      } else {
        var tw = SHOTS.waves.duration + t;
        applyCrowd(sims.waves, tw); applyShops(sims.waves, tw); applyShopRoutes(sims.waves, tw, true);
        homeRibbons.forEach(function (r, k) { var u = easeIO((t - 0.3 - k * 0.12) / 2.4); r.reveal(u * (r.total + 0.5)); });
        homeDots(t, true);
      }
      renderer.render(scene, cam);
      var gl = renderer.getContext(); gl.finish && gl.finish();
    }

    return {
      render: render,
      canvas: renderer.domElement,
      shots: SHOTS,
      waveTimes: SHOTS.waves.waveTimes.slice(),
      shopLightTimes: sims.waves.shopT.map(function (s) { return s.door; }),
      renderer: renderer
    };
  }

  window.Scene3D = { mount: mount, shots: SHOTS, waveTimes: SHOTS.waves.waveTimes.slice() };
})();
