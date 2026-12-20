/* Anim2D shared library: SVG helpers, 말랑이, pictogram people, seek-driven anime.js timelines.
   Requires vendor/anime.umd.min.js (global `anime`). No Date.now / rAF state anywhere. */
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const C = {
    INK: '#191F28', BLUE: '#1F5BFF', WHITE: '#FFFFFF', SOFT: '#F2F4F6',
    G1: '#8B95A1', G2: '#D1D6DB', PAPER: '#F8F7F4',
  };
  const FONT = "'IBM Plex Sans KR','Noto Sans KR','Malgun Gothic',sans-serif";
  const A = (window.Anim2D = window.Anim2D || {});

  function el(tag, attrs, parent, text) {
    const e = document.createElementNS(NS, tag);
    if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    if (text != null) e.textContent = text;
    return e;
  }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const P = (t, a, b) => clamp((t - a) / (b - a), 0, 1); // 0..1 progress of t within [a,b]
  const eo = (x) => 1 - Math.pow(1 - x, 3);
  const eio = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
  const obk = (x) => { const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); };
  const tf = (e, s) => e.setAttribute('transform', s);

  /* ---------- text helper (>=28px at 1080p; svg is 1:1 px with the 900x600 box) ---------- */
  function text(parent, x, y, str, size, o) {
    o = o || {};
    return el('text', {
      x, y, 'font-size': size || 30, 'font-weight': o.w || 700, fill: o.fill || C.INK,
      'text-anchor': o.anchor || 'middle', 'font-family': FONT, 'dominant-baseline': o.base || 'central',
      'letter-spacing': o.ls || '-0.01em',
    }, parent, str);
  }

  /* ---------- 말랑이: exact paths of gen/malang/base.svg + limbs as ink strokes ---------- */
  // Local coordinates: 200x200 art box, feet anchor at (100, 206). Legs reach from y=182 to y=206.
  function Mascot(parent) {
    const g = el('g', null, parent);
    const armsBack = el('g', { stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round', fill: 'none' }, g);
    const aL = el('line', null, armsBack), aR = el('line', null, armsBack);
    const legs = el('g', { stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', fill: 'none' }, g);
    const lL = el('path', null, legs), lR = el('path', null, legs);
    const body = el('g', null, g);
    el('path', { d: 'M28 164C28 112 58 74 100 74C142 74 172 112 172 164C172 180 150 186 100 186C50 186 28 180 28 164Z', fill: '#fff', stroke: C.INK, 'stroke-width': 6, 'stroke-linejoin': 'round' }, body);
    const eyes = el('g', null, body);
    const eO = el('g', null, eyes);
    const eyeL = el('g', null, eO), eyeR = el('g', null, eO);
    el('ellipse', { cx: 78, cy: 0, rx: 6, ry: 8, fill: C.INK }, eyeL); el('circle', { cx: 79.8, cy: -3, r: 2.3, fill: '#fff' }, eyeL);
    el('ellipse', { cx: 122, cy: 0, rx: 6, ry: 8, fill: C.INK }, eyeR); el('circle', { cx: 123.8, cy: -3, r: 2.3, fill: '#fff' }, eyeR);
    const happy = el('path', { d: 'M70 0C76.7 -7.3 83.3 -7.3 90 0M110 0C116.7 -7.3 123.3 -7.3 130 0', stroke: C.INK, 'stroke-width': 5, 'stroke-linecap': 'round', fill: 'none' }, eyes);
    const smile = el('path', { d: 'M92 12C97 18 103 18 108 12', stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round', fill: 'none' }, eyes);
    const tk = el('g', null, body);
    el('path', { d: 'M119.9 45.4L73 55.4C69.7 56 67.7 59.2 68.4 62.5L72.9 84C73.6 87.2 76.8 89.3 80.1 88.6L127 78.6C130.3 78 132.3 74.8 131.6 71.5L127.1 50C126.4 46.8 123.2 44.7 119.9 45.4Z', fill: C.BLUE, stroke: C.INK, 'stroke-width': 5 }, tk);
    el('path', { d: 'M109.5 53.7L109.8 55.5M114 75.3L113.6 73.5M110.6 59.1L111.4 62.7M112.1 66.3L112.9 69.9', stroke: '#fff', 'stroke-width': 3 }, tk);
    el('circle', { cx: 90.2, cy: 69.1, r: 5, fill: '#fff' }, tk);
    const front = el('g', null, g); // held objects, drawn in front, local coords
    const armsFront = el('g', { stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round', fill: 'none' }, g);
    const fL = el('line', null, armsFront), fR = el('line', null, armsFront);

    const SH = { L: [42, 140], R: [158, 140] }, ARM = 36;
    function armEnd(side, a, len) { // a deg: 0 = down, 90 = sideways out, 180 = straight up; in local coords
      const r = (a * Math.PI) / 180, s = side === 'L' ? -1 : 1, p = SH[side];
      len = len || ARM; return [p[0] + s * len * Math.sin(r), p[1] + len * Math.cos(r)];
    }
    const base = { x: 0, y: 0, k: 1, sx: 1, sy: 1, rot: 0, flip: 1, armL: 12, armR: 12, armFront: 0, reach: 36, walk: 0, amp: 0, leg: 1, bob: 0, eye: 0, happy: 0, smile: 0, blinkT: -1, look: 0, lean: 0, sit: 0 };
    function set(o) {
      const s = Object.assign({}, base, o);
      // eyes
      const bl = s.blinkT >= 0 && s.blinkT < 0.16 ? Math.sin((s.blinkT / 0.16) * Math.PI) : 0;
      const ey = 134 + (s.look < 0 ? 0 : 0);
      eO.setAttribute('opacity', s.happy > 0.5 ? 0 : 1); happy.setAttribute('opacity', s.happy > 0.5 ? 1 : 0);
      eyes.setAttribute('transform', 'translate(' + (s.look * 3) + ',' + (ey) + ')');
      eyeL.setAttribute('transform', 'translate(0,0) scale(1,' + (1 - 0.9 * bl) + ')');
      eyeR.setAttribute('transform', 'translate(0,0) scale(1,' + (1 - 0.9 * bl) + ')');
      smile.setAttribute('opacity', s.smile);
      // legs (walk phase in cycles)
      const ph = s.walk * Math.PI * 2, A_ = s.amp;
      const sit = s.sit;
      function leg(path, hx, sg) {
        const sw = Math.sin(ph + sg * Math.PI) * 15 * A_, lift = Math.max(0, Math.cos(ph + sg * Math.PI)) * 9 * A_;
        const fy = 206 - lift - sit * 10, fx = hx + sw + sit * sg * 10;
        path.setAttribute('d', 'M' + hx + ' 182L' + fx + ' ' + fy + 'l' + (sit ? 9 : 7 * s.flip * 0 + 7) + ' 0');
      }
      leg(lL, 78, 0); leg(lR, 122, 1);
      legs.setAttribute('opacity', s.leg);
      const bobY = -Math.abs(Math.sin(ph)) * 4 * A_ + s.bob + sit * 10;
      body.setAttribute('transform', 'translate(0,' + bobY + ')');
      // arms follow body bob
      function arm(a, b, side, ang) {
        const p = SH[side], e = armEnd(side, ang, s.reach);
        a.setAttribute('x1', p[0]); a.setAttribute('y1', p[1] + bobY); a.setAttribute('x2', e[0]); a.setAttribute('y2', e[1] + bobY);
        b.setAttribute('x1', p[0]); b.setAttribute('y1', p[1] + bobY); b.setAttribute('x2', e[0]); b.setAttribute('y2', e[1] + bobY);
      }
      const swingL = Math.sin(ph) * 28 * A_, swingR = -Math.sin(ph) * 28 * A_;
      const aLd = s.armL + swingL, aRd = s.armR + swingR;
      arm(aL, fL, 'L', aLd); arm(aR, fR, 'R', aRd);
      // armFront: 1 => draw arms in front of body (e.g. holding something), else behind
      aL.setAttribute('opacity', s.armFront > 0.5 ? 0 : 1); aR.setAttribute('opacity', s.armFront > 0.5 ? 0 : 1);
      fL.setAttribute('opacity', s.armFront > 0.5 ? 1 : 0); fR.setAttribute('opacity', s.armFront > 0.5 ? 1 : 0);
      tf(g, 'translate(' + s.x + ',' + s.y + ') rotate(' + s.rot + ') scale(' + (s.k * s.flip * s.sx) + ',' + (s.k * s.sy) + ') translate(-100,-206)');
      set.last = { armL: armEnd('L', aLd, s.reach), armR: armEnd('R', aRd, s.reach), bobY: bobY };
      return set.last;
    }
    // local->container helper not needed: held objects live in `front`
    return { g, front, body, set, armEnd, tk };
  }

  /* ---------- Pictogram person: ink pill, no face. Feet anchor at (0,0). ---------- */
  function Person(parent, o) {
    o = o || {};
    const fill = o.fill || '#fff';
    const g = el('g', null, parent);
    const legs = el('g', { stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round', fill: 'none' }, g);
    const l1 = el('line', null, legs), l2 = el('line', null, legs);
    const body = el('g', null, g);
    el('rect', { x: -15, y: -64, width: 30, height: 50, rx: 15, fill, stroke: C.INK, 'stroke-width': 3.5 }, body);
    el('circle', { cx: 0, cy: -80, r: 11, fill, stroke: C.INK, 'stroke-width': 3.5 }, body);
    if (o.bag) el('rect', { x: o.bag > 0 ? 8 : -22, y: -52, width: 14, height: 22, rx: 5, fill: C.BLUE, stroke: C.INK, 'stroke-width': 3 }, body);
    const arm = el('line', { x1: 0, y1: -55, x2: 0, y2: -35, stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round', opacity: 0 }, g);
    function set(s) {
      s = Object.assign({ x: 0, y: 0, k: 1, flip: 1, walk: 0, amp: 0, op: 1, bob: 0, armUp: 0, rot: 0 }, s);
      const ph = s.walk * Math.PI * 2;
      const a = Math.sin(ph) * 9 * s.amp, b = -a;
      l1.setAttribute('x1', -6); l1.setAttribute('y1', -15); l1.setAttribute('x2', -6 + a); l1.setAttribute('y2', -Math.max(0, -Math.cos(ph)) * 4 * s.amp);
      l2.setAttribute('x1', 6); l2.setAttribute('y1', -15); l2.setAttribute('x2', 6 + b); l2.setAttribute('y2', -Math.max(0, Math.cos(ph)) * 4 * s.amp);
      const by = s.bob - Math.abs(Math.sin(ph)) * 2.5 * s.amp;
      body.setAttribute('transform', 'translate(0,' + by + ')');
      if (s.armUp > 0) { arm.setAttribute('opacity', 1); arm.setAttribute('x2', 14 * s.armUp * s.flip * 0 + 16 * s.armUp); arm.setAttribute('y2', -55 - 22 * s.armUp + 20); arm.setAttribute('transform', 'translate(0,' + by + ')'); } else arm.setAttribute('opacity', 0);
      g.setAttribute('opacity', s.op);
      tf(g, 'translate(' + s.x + ',' + s.y + ') rotate(' + s.rot + ') scale(' + (s.k * s.flip) + ',' + s.k + ')');
    }
    return { g, set };
  }

  /* ---------- seek-driven timeline ----------
     tracks: { prop: [[t, value, ease?], ...] } with t in seconds, ease names from anime.js
     All props live on state object S; one anime tween (keyframes) per prop. */
  function buildTimeline(S, tracks, duration) {
    const params = {};
    for (const p in tracks) {
      const ks = tracks[p].slice().sort((a, b) => a[0] - b[0]);
      S[p] = ks[0][1];
      const kf = []; let tp = 0, vp = ks[0][1];
      for (const [t, v, e] of ks) {
        const d = Math.round((t - tp) * 1000);
        if (d > 0 || kf.length === 0) {
          kf.push({ to: v, duration: Math.max(1, d), ease: d > 0 && vp !== v ? e || 'inOutQuad' : 'linear' });
          tp = t; vp = v;
        } else { kf.push({ to: v, duration: 1, ease: 'linear' }); }
      }
      if (tp < duration) kf.push({ to: vp, duration: Math.round((duration - tp) * 1000), ease: 'linear' });
      params[p] = kf;
    }
    const tl = anime.createTimeline({ autoplay: false, defaults: { duration: 1 } });
    tl.add(S, params, 0);
    return tl;
  }

  /* register(name, W, H, duration, setup)
     setup(svg, S, helpers) -> { tracks, draw(S, t) } ; draw must be a pure function of (S, t). */
  function register(name, W, H, duration, setup) {
    A[name] = {
      W, H, duration,
      mount(container, opts) {
        const svg = el('svg', { xmlns: NS, viewBox: '0 0 ' + W + ' ' + H, width: '100%', height: '100%', style: 'overflow:' + ((opts && opts.overflow) || 'hidden') + ';display:block' });
        container.appendChild(svg);
        const S = {};
        const api = setup(svg, S);
        const tl = buildTimeline(S, api.tracks, duration);
        let last = null;
        function render(t) {
          t = clamp(t, 0, duration);
          tl.seek(t * 1000);
          api.draw(S, t);
          return t;
        }
        render(0);
        return { render, duration, svg, state: S, destroy() { svg.remove(); } };
      },
    };
    return A[name];
  }

  let _u = 0; const uid = () => 'a2d' + (++_u);
  A.lib = { uid, C, FONT, el, text, clamp, lerp, P, eo, eio, obk, tf, Mascot, Person, register, buildTimeline };
})();
