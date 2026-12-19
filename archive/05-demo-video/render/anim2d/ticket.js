/* ticket: printer prints a blue N차로 ticket (QR) -> 말랑이 catches it, holds it up -> shop stamp checks it in. 5.6s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 5.6;
  const TW = 210, TH = 280;
  function Ticket(parent) {
    const g = el('g', null, parent);
    // body with notches at the perforation (y=52)
    const y0 = -TH / 2, y1 = TH / 2, x0 = -TW / 2, x1 = TW / 2, ny = 52, r = 14;
    el('path', {
      d: `M${x0 + 14} ${y0}H${x1 - 14}A14 14 0 0 1 ${x1} ${y0 + 14}V${ny - r}A${r} ${r} 0 0 0 ${x1} ${ny + r}V${y1 - 14}A14 14 0 0 1 ${x1 - 14} ${y1}H${x0 + 14}A14 14 0 0 1 ${x0} ${y1 - 14}V${ny + r}A${r} ${r} 0 0 0 ${x0} ${ny - r}V${y0 + 14}A14 14 0 0 1 ${x0 + 14} ${y0}Z`,
      fill: C.BLUE, stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round',
    }, g);
    L.text(g, 0, y0 + 36, 'N차로', 36, { fill: '#fff', w: 800 });
    // QR
    el('rect', { x: -58, y: y0 + 66, width: 116, height: 116, rx: 8, fill: '#fff' }, g);
    const n = 9, cs = 11, ox = -n * cs / 2, oy = y0 + 66 + (116 - n * cs) / 2;
    const fin = (cx, cy) => { el('rect', { x: ox + cx * cs, y: oy + cy * cs, width: 3 * cs, height: 3 * cs, fill: C.INK }, g); el('rect', { x: ox + cx * cs + cs * 0.7, y: oy + cy * cs + cs * 0.7, width: cs * 1.6, height: cs * 1.6, fill: '#fff' }, g); el('rect', { x: ox + cx * cs + cs, y: oy + cy * cs + cs, width: cs, height: cs, fill: C.INK }, g); };
    fin(0, 0); fin(6, 0); fin(0, 6);
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      if ((i < 4 && j < 4) || (i > 4 && j < 4) || (i < 4 && j > 4)) continue;
      if (((i * 7 + j * 13 + i * j) % 5) < 2) el('rect', { x: ox + i * cs, y: oy + j * cs, width: cs, height: cs, fill: C.INK }, g);
    }
    el('line', { x1: x0 + 18, y1: ny, x2: x1 - 18, y2: ny, stroke: '#fff', 'stroke-width': 3, 'stroke-dasharray': '6 7' }, g);
    L.text(g, 0, ny + 40, '2차·3차·귀가', 28, { fill: '#fff', w: 700, ls: '-0.03em' });
    const mark = el('g', null, g);
    el('rect', { x: -78, y: -20, width: 156, height: 54, rx: 12, fill: C.BLUE, stroke: '#fff', 'stroke-width': 4 }, mark);
    L.text(mark, 0, 8, '체크인', 34, { fill: '#fff', w: 800 });
    tf(mark, 'translate(0 -6) rotate(-7)');
    return { g, mark };
  }

  L.register('ticket', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' };
    const g = (p) => el('g', null, p || svg);
    const SLOT = 128, GROUND = 578, CID = L.uid();
    // clip: ticket visible only below the printer slot until it is free
    const defs = el('defs', null, svg);
    const cp = el('clipPath', { id: CID }, defs);
    const cr = el('rect', { x: 0, y: SLOT, width: 900, height: 600 }, cp);
    const gBack = g(), gShop = g(), gPrinter = g(), gTicketClip = g(), gM = g(), gTicket = g(), gStamp = g(), gFx = g();
    gTicketClip.setAttribute('clip-path', 'url(#' + CID + ')');

    // ground
    el('rect', { x: -60, y: 580, width: 1020, height: 60, fill: C.SOFT }, gBack);
    el('line', Object.assign({ x1: -60, y1: 580, x2: 960, y2: 580 }, ST), gBack);

    // printer
    const pr = g(gPrinter);
    el('rect', Object.assign({ x: 120, y: 18, width: 300, height: 120, rx: 18, fill: '#fff' }, ST), pr);
    el('rect', Object.assign({ x: 140, y: 34, width: 130, height: 46, rx: 10, fill: C.SOFT }, ST), pr);
    L.text(pr, 205, 58, '발권', 32);
    const led = el('circle', Object.assign({ cx: 316, cy: 56, r: 11, fill: C.BLUE }, ST), pr);
    el('circle', Object.assign({ cx: 354, cy: 56, r: 11, fill: C.G2 }, ST), pr);
    el('rect', Object.assign({ x: 148, y: 114, width: 244, height: 22, rx: 11, fill: C.INK }, { stroke: 'none' }), pr);
    // paper feed light line over slot is the front rim
    // ticket (printed)
    const T = Ticket(gTicketClip);
    // free-moving ticket (after cut) lives in gTicket
    const T2 = Ticket(gTicket);

    // shop badge + stamp
    const badge = g(gShop);
    el('rect', Object.assign({ x: -86, y: -60, width: 172, height: 120, rx: 18, fill: '#fff' }, ST), badge);
    for (let i = 0; i < 4; i++) el('path', { d: `M${-66 + i * 33} -36h33v18a16.5 16.5 0 0 1 -33 0z`, fill: i % 2 ? '#fff' : C.G2, stroke: C.INK, 'stroke-width': 3 }, badge);
    el('rect', Object.assign({ x: -56, y: 2, width: 112, height: 44, rx: 4, fill: '#fff' }, { stroke: C.INK, 'stroke-width': 3 }), badge);
    el('rect', Object.assign({ x: -14, y: 8, width: 28, height: 38, rx: 3, fill: C.G2 }, { stroke: C.INK, 'stroke-width': 3 }), badge);
    const stamp = g(gStamp);
    const rod = el('rect', Object.assign({ x: -5, y: 0, width: 10, height: 40, rx: 4, fill: '#fff' }, { stroke: C.INK, 'stroke-width': 3.5 }), stamp);
    const baseG = g(stamp);
    el('rect', Object.assign({ x: -44, y: -2, width: 88, height: 18, rx: 6, fill: '#fff' }, ST), baseG);
    el('rect', Object.assign({ x: -34, y: 16, width: 68, height: 8, rx: 3, fill: C.INK }, { stroke: 'none' }), baseG);
    el('circle', Object.assign({ cx: 0, cy: -14, r: 12, fill: '#fff' }, ST), baseG);

    const M = L.Mascot(gM);
    // impact rings
    const ring = g(gFx);
    for (let i = 0; i < 6; i++) el('line', { x1: 0, y1: -58, x2: 0, y2: -80, stroke: C.BLUE, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${i * 60 + 30})` }, ring);

    const tracks = {
      mx: [[0, 1010], [1.7, 270, 'outCubic'], [2.65, 270], [3.45, 560, 'inOutSine']],
      amp: [[0, 1], [1.55, 1], [1.8, 0, 'outQuad'], [2.65, 0], [2.7, 1], [3.35, 1], [3.55, 0, 'outQuad']],
      sq: [[0, 0], [1.75, 0], [1.9, 0.14, 'outQuad'], [2.1, -0.08, 'outQuad'], [2.28, 0, 'inOutQuad'], [2.36, 0], [2.46, 0.22, 'outQuad'], [2.75, 0, 'outBack'],
        [3.6, 0], [3.7, 0.12, 'outQuad'], [3.95, 0, 'outBack'], [4.25, 0], [4.4, 0.18, 'outQuad'], [4.55, -0.1, 'outQuad'], [4.95, 0, 'outBack']],
      jy: [[0, 0], [4.4, 0], [4.7, -34, 'outQuad'], [4.95, 0, 'inQuad']],
      angL: [[0, 14], [1.55, 14], [1.8, 152, 'outBack'], [2.7, 152], [3.0, 170, 'outQuad']],
      reach: [[0, 36], [1.55, 36], [1.8, 70, 'outBack'], [2.7, 70], [3.0, 92, 'outQuad']],
      front: [[0, 0], [1.7, 0], [1.71, 1]],
      happy: [[0, 0], [4.35, 0], [4.36, 1]],
      // printing
      pt: [[0, 0], [0.6, 0], [2.0, TH, 'linear']],
      shake: [[0, 0], [0.55, 0], [0.6, 1], [2.0, 1], [2.05, 0]],
      free: [[0, 0], [2.08, 0], [2.09, 1]],      // ticket becomes a free object at cut
      fall: [[0, 0], [2.08, 0], [2.38, 26, 'inQuad']],
      rot: [[0, 0], [2.08, 0], [2.3, 5, 'outQuad'], [2.45, 0, 'outBack']],
      att: [[0, 0], [2.38, 0], [2.39, 1]],
      ts: [[0, 1], [2.38, 1], [2.8, 0.62, 'outBack']],
      tup: [[0, 0], [2.6, 0], [3.0, 1, 'outBack']],
      pc: [[0, 0], [2.4, 0], [2.7, 1]],
      // shop
      bp: [[0, 0], [2.9, 0], [3.3, 1, 'outBack']],
      st: [[0, 0], [3.6, 0], [3.8, -18, 'outQuad'], [4.05, 118, 'inCubic'], [4.15, 118], [4.5, 0, 'inOutCubic']], // extra rod length
      stscale: [[0, 1], [3.6, 1], [3.9, 1.2, 'inOutQuad'], [4.05, 0.95, 'inQuad'], [4.15, 1], [4.5, 1]],
      mk: [[0, 0], [4.06, 0], [4.07, 0.01], [4.3, 1, 'outBack']],
      fx: [[0, 0], [4.05, 0], [4.12, 0.2], [4.6, 1, 'outQuad']],
      led: [[0, 0], [5.6, 0]],
    };

    function draw(S, t) {
      const printing = t > 0.58 && t < 2.05;
      const sh = printing ? Math.sin(t * 150) * 1.6 : 0;
      tf(pr, `translate(${sh * 0.5} ${Math.abs(sh) * 0.5})`);
      led.setAttribute('fill', (printing && Math.floor(t * 8) % 2 === 0) ? C.G2 : C.BLUE);
      // printed length quantised (thermal feed steps)
      const pt = S.free > 0.5 ? TH : Math.min(TH, Math.round(S.pt / 14) * 14);
      const cyPrint = SLOT - TH / 2 + pt;
      const catchY = cyPrint + S.fall;
      // before free: clipped ticket in clip group; after: free ticket group
      T.g.setAttribute('opacity', S.free > 0.5 ? 0 : (pt > 0 ? 1 : 0));
      tf(T.g, `translate(270 ${cyPrint})`);
      cr.setAttribute('y', SLOT);
      T.mark.setAttribute('opacity', 0);
      // free ticket
      const mx = S.mx;
      const jy = S.jy;
      const hold = S.att;
      // while held, ticket rides above mascot head
      const holdY = GROUND - 145 - 28 - TH * 0.62 / 2 + jy;   // center when raised
      const lowY = catchY;
      const up = S.tup;
      let tx = hold > 0.5 ? mx : 270;
      let ty = hold > 0.5 ? L.lerp(lowY, holdY, up) : catchY;
      // dip while mascot squashes at catch
      if (hold > 0.5) ty += S.sq * 40 * (1 - up);
      const sc = S.ts;
      T2.g.setAttribute('opacity', S.free > 0.5 ? 1 : 0);
      tf(T2.g, `translate(${tx} ${ty}) rotate(${S.rot * (1 - hold)}) scale(${sc})`);
      T2.mark.setAttribute('opacity', Math.min(1, S.mk * 3));
      const ms = 1 + (1 - Math.min(1, S.mk)) * 0.0;
      tf(T2.mark, `translate(0 -6) rotate(-7) scale(${S.mk < 1 ? 0.6 + 0.4 * S.mk + Math.max(0, S.mk - 0.8) * 0.0 : 1})`);
      // mascot
      const bl = (() => { for (const b of [1.0, 3.2, 5.0]) if (t >= b && t < b + 0.16) return t - b; return -1; })();
      const walk = (1010 - mx) / 70 + 0;
      M.set({
        x: mx, y: GROUND + jy + 0, k: 1.1, sx: 1 + S.sq, sy: 1 - S.sq, flip: 1, walk, amp: S.amp, look: mx > 280 && t < 1.7 ? -1 : 0, blinkT: bl,
        happy: S.happy, smile: S.happy, armL: S.angL, armR: S.angL, reach: S.reach, armFront: S.front, rot: 0,
      });
      // shop badge (above held ticket) + stamp piston
      const bx = 560, by = 90;
      const bp = Math.max(0.001, S.bp);
      tf(badge, `translate(${bx} ${by}) scale(${bp})`);
      gStamp.setAttribute('opacity', S.bp > 0.4 ? 1 : 0);
      const rl = 28 + S.st; // rod length from badge bottom
      const sy = by + 60;
      rod.setAttribute('height', Math.max(2, rl)); rod.setAttribute('y', 0);
      tf(stamp, `translate(${bx} ${sy})`);
      tf(baseG, `translate(0 ${rl - 2}) scale(${S.stscale})`);
      // impact burst
      const fxv = S.fx;
      ring.setAttribute('opacity', fxv > 0 && fxv < 1 ? 1 - fxv : 0);
      tf(ring, `translate(${tx} ${ty}) scale(${0.6 + fxv * 1.1})`);
    }
    return { tracks, draw };
  });
})();
