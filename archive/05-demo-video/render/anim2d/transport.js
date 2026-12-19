/* transport: 말랑이 rides a 따릉이, hops off, walks, a subway car glides in; clock ticks toward last train 23:51.
   One continuous horizontal scroll (world camera). 7.0s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 7.2, GY = 520, SC = 1.15;
  L.register('transport', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }; const CID = L.uid();
    const g = (p) => el('g', null, p || svg);
    const W = g(), UI = g();
    const gFar = g(W), gGround = g(W), gStation = g(W), gRack = g(W), gBike = g(W), gTrainBack = g(W), gM2 = g(W), gTrain = g(W), gM = g(W);

    // ---- far parallax buildings (screen-ish: moves at 0.55) ----
    const far = gFar;
    for (let i = 0; i < 9; i++) {
      const x = i * 300 - 100, h = 150 + ((i * 53) % 90), w = 120 + ((i * 37) % 60);
      el('rect', { x, y: GY - h, width: w, height: h, rx: 6, fill: C.SOFT, stroke: C.G2, 'stroke-width': 3 }, far);
      for (let r = 0; r < 3; r++) for (let c = 0; c < 2; c++) el('rect', { x: x + 20 + c * (w / 2 - 12), y: GY - h + 24 + r * 36, width: 26, height: 18, rx: 3, fill: '#fff', stroke: C.G2, 'stroke-width': 2.5 }, far);
    }
    // ---- ground + lamps (world) ----
    el('rect', { x: -400, y: GY, width: 3600, height: 100, fill: C.SOFT }, gGround);
    el('line', Object.assign({ x1: -400, y1: GY, x2: 3200, y2: GY }, ST), gGround);
    for (let i = 0; i < 14; i++) el('line', { x1: -380 + i * 230, y1: 568, x2: -320 + i * 230, y2: 568, stroke: C.G2, 'stroke-width': 4, 'stroke-linecap': 'round' }, gGround);
    for (let i = 0; i < 6; i++) { const x = 120 + i * 360; el('line', Object.assign({ x1: x, y1: GY, x2: x, y2: GY - 210 }, ST), gGround); el('rect', Object.assign({ x: x - 4, y: GY - 222, width: 40, height: 14, rx: 5, fill: '#fff' }, ST), gGround); }

    // ---- 따릉이 rack ----
    const RACK = 610;
    const rack = g(gRack);
    el('rect', Object.assign({ x: RACK - 90, y: GY - 14, width: 220, height: 14, rx: 5, fill: C.G2 }, ST), rack);
    el('line', Object.assign({ x1: RACK + 135, y1: GY - 14, x2: RACK + 135, y2: GY - 200 }, ST), rack);
    el('rect', Object.assign({ x: RACK + 71, y: GY - 258, width: 128, height: 58, rx: 12, fill: '#fff' }, ST), rack);
    L.text(rack, RACK + 135, GY - 229, '따릉이', 32);

    // ---- station ----
    const SX = 1050;
    const st = g(gStation);
    el('rect', Object.assign({ x: SX, y: GY - 6, width: 650, height: 6, fill: C.G2 }, ST), st);
    [[SX + 20], [SX + 630]].forEach((a) => el('line', Object.assign({ x1: a[0], y1: GY - 6, x2: a[0], y2: GY - 250 }, ST), st));
    el('rect', Object.assign({ x: SX - 10, y: GY - 270, width: 670, height: 24, rx: 8, fill: '#fff' }, ST), st);
    el('rect', Object.assign({ x: SX + 90, y: GY - 350, width: 190, height: 64, rx: 14, fill: '#fff' }, ST), st);
    L.text(st, SX + 185, GY - 318, '지하철', 34);
    el('line', Object.assign({ x1: SX + 185, y1: GY - 286, x2: SX + 185, y2: GY - 270 }, ST), st);

    // ---- bike ----
    const bike = g(gBike);
    const BS = 1.12, WR = 46;
    const rearW = g(bike), frontW = g(bike), frameG = g(bike), crank = g(bike);
    function wheel(parent, cx) {
      const w = g(parent);
      el('circle', Object.assign({ cx: 0, cy: 0, r: WR, fill: '#fff' }, { stroke: C.INK, 'stroke-width': 5 }), w);
      el('circle', { cx: 0, cy: 0, r: WR - 9, fill: 'none', stroke: C.G2, 'stroke-width': 2.5 }, w);
      const sp = g(w);
      for (let i = 0; i < 6; i++) el('line', { x1: 0, y1: 0, x2: 0, y2: -(WR - 9), stroke: C.G1, 'stroke-width': 3, 'stroke-linecap': 'round', transform: `rotate(${i * 60})` }, sp);
      el('circle', { cx: 0, cy: 0, r: 6, fill: C.INK }, w);
      return { w, sp };
    }
    const WRr = wheel(rearW, -72), WFr = wheel(frontW, 72);
    // frame (ink strokes)
    const fr = (d) => el('path', { d, fill: 'none', stroke: C.INK, 'stroke-width': 5.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, frameG);
    fr('M-72 -46 L-10 -40 L-30 -106');      // chainstay + seat tube
    fr('M-72 -46 L-30 -106');                // seat stay
    fr('M-30 -98 L48 -104 L-10 -40');        // top + down tube
    fr('M48 -104 L72 -46');                  // fork
    fr('M48 -104 L42 -132 M30 -134 L60 -138'); // stem + bar
    el('rect', { x: -52, y: -116, width: 34, height: 10, rx: 5, fill: C.INK }, frameG);
    // basket
    el('path', Object.assign({ d: 'M54 -150 h52 v34 h-52 z', fill: C.G2 }, { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' }), frameG);
    el('path', { d: 'M71 -150v34M88 -150v34', stroke: C.INK, 'stroke-width': 2.5 }, frameG);
    const cr = g(crank);
    const crankLine = el('line', { stroke: C.INK, 'stroke-width': 5, 'stroke-linecap': 'round' }, cr);
    const ped1 = el('rect', { width: 20, height: 7, rx: 3, fill: C.INK }, cr), ped2 = el('rect', { width: 20, height: 7, rx: 3, fill: C.INK }, cr);
    el('circle', { cx: -10, cy: -40, r: 7, fill: '#fff', stroke: C.INK, 'stroke-width': 4 }, cr);
    // rider legs
    const legs = el('g', { fill: 'none', stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g(gBike));
    const legA = el('path', null, legs), legB = el('path', null, legs);
    const M = L.Mascot(gBike);
    gBike.insertBefore(legs.parentNode, M.g); // legs drawn before mascot? (ensure under body)
    const M3 = L.Mascot(gM);   // walking mascot
    const M2 = L.Mascot(gM2);  // inside the train
    // clip for inside train
    const defs = el('defs', null, svg);
    const clip = el('clipPath', { id: CID }, defs); const clipR = el('rect', {}, clip);
    gM2.setAttribute('clip-path', 'url(#' + CID + ')');

    // ---- train ----
    const train = g(gTrain);
    const TWd = 520, TH = 150;
    // back layer of car (body + interior opening) goes in gTrainBack so mascot2 sits between
    const trainBody = g(gTrainBack);
    el('rect', Object.assign({ x: -TWd / 2, y: -TH, width: TWd, height: TH, rx: 22, fill: '#fff' }, ST), trainBody);
    el('rect', { x: -TWd / 2 + 4, y: -34, width: TWd - 8, height: 12, fill: C.G2 }, trainBody);
    const DOOR = { cx: -TWd / 2 + 120, w: 84, top: -128, bot: -12 };
    el('rect', Object.assign({ x: DOOR.cx - DOOR.w / 2, y: DOOR.top, width: DOOR.w, height: DOOR.bot - DOOR.top, rx: 8, fill: C.SOFT }, ST), trainBody);
    // windows
    [-130, -20, 90, 190].forEach((x) => { if (Math.abs(x - DOOR.cx) > 70) el('rect', Object.assign({ x: x - 28, y: -118, width: 56, height: 46, rx: 8, fill: C.SOFT }, ST), trainBody);});
    // second door
    const D2 = { cx: TWd / 2 - 100 };
    el('rect', Object.assign({ x: D2.cx - 42, y: DOOR.top, width: 84, height: DOOR.bot - DOOR.top, rx: 8, fill: C.SOFT }, ST), trainBody);
    // door panels (front layer)
    const panels = [];
    [DOOR.cx, D2.cx].forEach((cx) => {
      const pL = el('rect', Object.assign({ x: cx - 42, y: DOOR.top, width: 42, height: DOOR.bot - DOOR.top, rx: 4, fill: '#fff' }, ST), train);
      const pR = el('rect', Object.assign({ x: cx, y: DOOR.top, width: 42, height: DOOR.bot - DOOR.top, rx: 4, fill: '#fff' }, ST), train);
      panels.push([pL, pR, cx]);
    });
    // wheels + head lamp
    [-190, -140, 140, 190].forEach((x) => el('circle', Object.assign({ cx: x, cy: -6, r: 11, fill: C.G2 }, ST), train));
    // train front face text-free; add blue line stripe along window sill
    el('rect', { x: -TWd / 2 + 4, y: -64, width: TWd - 8, height: 6, fill: C.BLUE }, train);
    // keep train body in back layer but sync transform
    const trainAll = [train, trainBody];

    // ---- clock (screen space overlay) ----
    const clock = g(UI);
    tf(clock, 'translate(110 92)');
    el('circle', Object.assign({ cx: 0, cy: 0, r: 58, fill: '#fff' }, ST), clock);
    for (let i = 0; i < 12; i++) el('line', { x1: 0, y1: -49, x2: 0, y2: i % 3 === 0 ? -39 : -44, stroke: C.INK, 'stroke-width': i % 3 === 0 ? 4 : 2.5, 'stroke-linecap': 'round', transform: `rotate(${i * 30})` }, clock);
    const hH = el('line', { x1: 0, y1: 0, x2: 0, y2: -28, stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round' }, clock);
    const hM = el('line', { x1: 0, y1: 0, x2: 0, y2: -42, stroke: C.BLUE, 'stroke-width': 5, 'stroke-linecap': 'round' }, clock);
    el('circle', { cx: 0, cy: 0, r: 5, fill: C.INK }, clock);
    const alarm = g(clock);
    for (let i = 0; i < 4; i++) el('line', { x1: 0, y1: -66, x2: 0, y2: -84, stroke: C.BLUE, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${-45 + i * 30 + (i > 1 ? 0 : 0)})` }, alarm);
    const pill = g(UI);
    const pillBg = el('rect', Object.assign({ x: -92, y: -24, width: 184, height: 48, rx: 24, fill: '#fff' }, ST), pill);
    const pillTx = L.text(pill, 0, 1, '막차 23:51', 30, { fill: C.INK });

    // ---- tracks ----
    const BIKE0 = -140, BIKEEND = 700;
    const tracks = {
      bx: [[0, BIKE0], [0.0, BIKE0], [2.35, 575, 'outSine'], [2.9, 620, 'outQuad']],
      cam: [[0, BIKE0 - 260], [2.35, 315, 'outSine'], [2.9, 360, 'outQuad'], [3.0, 360], [4.5, 800, 'inOutSine']],
      // mascot hop off at 2.4-2.9 (world x 660 -> 770)
      mjx: [[0, 0], [2.35, 0], [2.9, 283, 'inOutSine']],
      mjy: [[0, 0], [2.35, 0], [2.55, -100, 'outQuad'], [2.9, 0, 'inQuad'], [4.95, 0], [5.1, -34, 'outQuad'], [5.3, 0, 'inQuad']],
      msq: [[0, 0], [2.2, 0], [2.35, 0.16, 'outQuad'], [2.45, -0.1, 'outQuad'], [2.9, -0.04, 'linear'], [3.0, 0.2, 'outQuad'], [3.3, 0, 'outBack']],
      onbike: [[0, 1], [2.34, 1], [2.35, 0]],
      wx: [[0, 0], [2.9, 0], [3.0, 0], [3.1, 0], [4.55, 190, 'inOutSine']],   // walked distance after landing
      walkamp: [[0, 0], [3.2, 0], [3.4, 1, 'outQuad'], [4.3, 1], [4.6, 0, 'outQuad']],
      // train
      tx: [[0, 2380], [3.6, 2380], [4.95, 1390, 'outCubic'], [5.25, 1380, 'inOutSine']],
      dopen: [[0, 0], [5.25, 0], [5.7, 1, 'inOutCubic']],
      // board
      bwalk: [[0, 0], [5.55, 0], [6.5, 1, 'inOutSine']],
      cm: [[0, 47.0], [0.4, 47.0], [4.9, 51.0, 'linear']],
      shake: [[0, 0], [4.9, 0], [4.95, 1], [5.9, 1]],
      look: [[0, 0], [4.4, 0], [4.7, 1, 'inOutQuad'], [5.8, 1]],
      pill: [[0, 0], [0.15, 0], [0.55, 1, 'outBack']],
      rock: [[0, 0], [2.3, 0], [2.4, 1, 'outQuad'], [3.0, 0, 'inOutQuad']],
    };

    function draw(S, t) {
      const cam = S.cam;
      tf(W, `translate(${-cam} 0)`);
      tf(gFar, `translate(${cam * 0.45} 0)`);
      // ---- bike ----
      const bx = S.bx;
      const rollAng = (bx / WR) * 57.3;
      tf(gBike, `translate(${bx} ${GY}) scale(${BS}) `);
      // (bike group holds mascot too, so mascot + legs use bike-local coords)
      WRr.sp.setAttribute('transform', `rotate(${rollAng})`);
      WFr.sp.setAttribute('transform', `rotate(${rollAng})`);
      tf(rearW, `translate(-72 -46)`); tf(frontW, `translate(72 -46)`);
      const crankAng = rollAng * 0.9 * Math.PI / 180 * 1; // radians
      const R = 17, CX = -10, CY = -40;
      const p1 = [CX + Math.cos(crankAng) * R, CY + Math.sin(crankAng) * R], p2 = [CX - Math.cos(crankAng) * R, CY - Math.sin(crankAng) * R];
      crankLine.setAttribute('x1', p1[0]); crankLine.setAttribute('y1', p1[1]); crankLine.setAttribute('x2', p2[0]); crankLine.setAttribute('y2', p2[1]);
      ped1.setAttribute('x', p1[0] - 10); ped1.setAttribute('y', p1[1] - 3); ped2.setAttribute('x', p2[0] - 10); ped2.setAttribute('y', p2[1] - 3);
      // rider (on bike) --- mascot local to bike
      const kk = 0.92;
      const mOn = S.onbike > 0.5;
      const sy = -112 + 20 * kk - 4;    // anchor y so body sits on seat
      const bounce = Math.sin(rollAng * 0.12) * 0.8;
      const rock = 0;
      const ax = -30 - 4, ay = sy + bounce;
      const hip = (side) => [ax + ((side ? 122 : 78) - 100) * kk, ay - 24 * kk];
      function ik(h, f, l1, l2) { // 2-bone, knee forward(+x)
        const dx = f[0] - h[0], dy = f[1] - h[1]; let d = Math.hypot(dx, dy); const dd = Math.min(d, l1 + l2 - 0.5);
        const a = Math.atan2(dy, dx), c = Math.acos(L.clamp((l1 * l1 + dd * dd - l2 * l2) / (2 * l1 * dd), -1, 1));
        const ka = a - c; return [h[0] + Math.cos(ka) * l1, h[1] + Math.sin(ka) * l1];
      }
      [[legA, 0, p1], [legB, 1, p2]].forEach(([lp, side, p]) => {
        const h = hip(side), f = [p[0] + 3, p[1]];
        const k = ik(h, f, 40, 44);
        lp.setAttribute('d', `M${h[0]} ${h[1]}L${k[0]} ${k[1]}L${f[0]} ${f[1]}`);
      });
      legs.setAttribute('opacity', mOn ? 1 : 0);
      // arms to handlebar
      const hb = [45, -136];
      const shoulder = (side) => [ax + ((side ? 158 : 42) - 100) * kk, ay - (206 - 140) * kk];
      function armTo(side) { const sp = shoulder(side), dx = hb[0] - sp[0], dy = hb[1] - sp[1]; const len = Math.hypot(dx, dy) / kk; const a = Math.atan2((side ? 1 : -1) * dx, dy) * 180 / Math.PI; return { a, len: Math.min(len, 80) }; }
      const aL = armTo(0), aR = armTo(1);
      const bl = (() => { for (const b of [0.9, 3.4, 6.1]) if (t >= b && t < b + 0.16) return t - b; return -1; })();
      M.g.setAttribute('opacity', mOn ? 1 : 0);
      M.set({ x: ax, y: ay, k: kk, sx: 1, sy: 1, leg: 0, look: 1, blinkT: bl, armL: aL.a, armR: aR.a, reach: Math.max(aL.len, aR.len), armFront: 0, rot: -3 + Math.sin(rollAng * 0.06) * 0.8 });
      // ---- walking mascot (world coords) ----
      const mxw = 537 + S.mjx + S.wx;
      const onGround = !mOn;
      M3.g.setAttribute('opacity', onGround && S.bwalk < 0.5 ? 1 : 0);
      const wk = (S.wx) / 66;
      const jumpArms = S.mjy < -2 ? 150 : 14;
      M3.set({ x: mxw, y: GY + S.mjy, k: 1.0, sx: 1 + S.msq, sy: 1 - S.msq, walk: wk, amp: S.walkamp, look: S.look * 0 + 0.0 + S.look * 1, blinkT: bl, armL: jumpArms, armR: jumpArms, rot: S.rock * -2, flip: 1, happy: 0 });
      // ---- train ----
      const tx = S.tx;
            const doorPx = 40 * S.dopen;
      panels.forEach(([pL, pR, cx]) => { pL.setAttribute('transform', `translate(${-doorPx} 0)`); pR.setAttribute('transform', `translate(${doorPx} 0)`);  });
      // glide lean + vibration while moving
      const moving = tx > 1386 && tx < 2370;
      const vib = moving ? Math.sin(t * 60) * 0.8 : 0;
      trainAll.forEach((n) => tf(n, `translate(${tx} ${GY - 6 + vib}) scale(${SC})`));
      // mascot inside train (boarding): world x of door
      const doorX = tx + DOOR.cx * SC;
      const startX = 1010;                                   // boarding walk start (world)
      const bxw = L.lerp(startX, doorX, L.eio(S.bwalk));
      const inside = S.bwalk > 0.82;
      M2.g.setAttribute('opacity', inside ? 1 : 0);
      clipR.setAttribute('x', doorX - DOOR.w * SC / 2 + 4); clipR.setAttribute('y', GY - 6 + DOOR.top * SC + 4); clipR.setAttribute('width', DOOR.w * SC - 8); clipR.setAttribute('height', (DOOR.bot - DOOR.top) * SC);
      M2.set({ x: doorX, y: GY - 12, k: 0.62, sx: 1, sy: 1, look: 0, happy: 1, smile: 1, armL: 130, armR: 130, blinkT: -1 });
      // when boarding, the ground mascot walks toward door
      if (S.bwalk > 0.001) {
        M3.g.setAttribute('opacity', S.bwalk < 0.82 ? 1 : 0);
        const w2 = (bxw - 1010) / 66;
        M3.set({ x: bxw, y: GY - 12 * P(S.bwalk, 0.2, 0.82) - Math.max(0, Math.sin(P(S.bwalk, 0.62, 0.82) * Math.PI)) * 22, k: 1.0 - 0.38 * P(S.bwalk, 0.0, 0.82), sx: 1, sy: 1, walk: w2, amp: S.bwalk < 0.6 ? 1 : 0, look: 1, blinkT: -1, armL: 14, armR: 14 });
      }
      // ---- clock ----
      const f = S.cm - Math.floor(S.cm);
      const sn = L.obk(Math.min(1, f * 5));
      const mq = Math.floor(S.cm + 1e-6) + (S.cm >= 51 ? 0 : sn);
      hM.setAttribute('transform', `rotate(${mq * 6})`);
      hH.setAttribute('transform', `rotate(${(23 % 12) * 30 + mq * 0.5})`);
      const sh = S.shake ? Math.sin(t * 50) * 3 * (t < 5.9 ? 1 : 0) : 0;
      tf(clock, `translate(${110 + sh * 0.0} 92) rotate(${sh})`);
      alarm.setAttribute('opacity', S.shake && t < 5.9 ? (Math.floor(t * 10) % 2) : 0);
      const arrived = S.cm >= 50.99;
      pillBg.setAttribute('fill', arrived ? C.BLUE : '#fff'); pillTx.setAttribute('fill', arrived ? '#fff' : C.INK);
      tf(pill, `translate(110 170) scale(${Math.max(0.001, S.pill)})`);
    }
    return { tracks, draw };
  });
})();
