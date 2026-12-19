/* waves: stadium gate, three groups (1조/2조/3조) leave at staggered times; 말랑이 is the crossing guard. 6.8s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 6.8;
  const GROUND = 512;
  L.register('waves', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' };
    const g = (p) => el('g', null, p || svg);
    const gBack = g(), gSign = g(), gPpl = g(), gM = g();

    // ground + crosswalk
    el('rect', { x: -60, y: 520, width: 1020, height: 90, fill: C.SOFT }, gBack);
    el('line', Object.assign({ x1: -60, y1: 520, x2: 960, y2: 520 }, ST), gBack);
    for (let i = 0; i < 6; i++) el('rect', { x: 420 + i * 34, y: 536, width: 22, height: 50, rx: 3, fill: '#fff', stroke: C.G2, 'stroke-width': 2.5 }, gBack);

    // stadium gate (left)
    const gate = g(gBack);
    el('rect', Object.assign({ x: 0, y: 110, width: 380, height: 410, rx: 8, fill: '#fff' }, ST), gate);
    el('rect', Object.assign({ x: 0, y: 110, width: 380, height: 46, fill: C.SOFT }, ST), gate);
    for (let i = 0; i < 8; i++) el('line', { x1: 24 + i * 47, y1: 116, x2: 24 + i * 47, y2: 150, stroke: C.G2, 'stroke-width': 3 }, gate);
    el('path', Object.assign({ d: 'M30 520V310a150 150 0 0 1 300 0V520z', fill: C.G2 }, ST), gate);
    el('path', Object.assign({ d: 'M30 520V310a150 150 0 0 1 300 0', fill: 'none' }, ST), gate);
    el('rect', Object.assign({ x: 125, y: 172, width: 110, height: 50, rx: 10, fill: '#fff' }, ST), gate);
    L.text(gate, 180, 198, '출구', 34);
    // floodlights
    [[40, 0], [340, 0]].forEach((a) => { el('line', Object.assign({ x1: a[0], y1: 110, x2: a[0], y2: 62 }, ST), gate); el('rect', Object.assign({ x: a[0] - 22, y: 36, width: 44, height: 28, rx: 6, fill: '#fff' }, ST), gate); });

    // alley (right)
    el('rect', Object.assign({ x: 610, y: 290, width: 90, height: 230, rx: 6, fill: '#fff' }, ST), gBack);
    el('rect', Object.assign({ x: 770, y: 230, width: 150, height: 290, rx: 6, fill: '#fff' }, ST), gBack);
    el('rect', Object.assign({ x: 700, y: 310, width: 70, height: 210, fill: C.G2 }, ST), gBack);
    el('rect', Object.assign({ x: 624, y: 326, width: 62, height: 50, rx: 6, fill: C.SOFT }, ST), gBack);
    el('rect', Object.assign({ x: 786, y: 272, width: 70, height: 56, rx: 6, fill: C.SOFT }, ST), gBack);

    // zone signs
    const signs = [];
    const gx = [310, 190, 70]; // group centers
    ['1조', '2조', '3조'].forEach((lbl, i) => {
      const s = g(gSign);
      el('line', { x1: 0, y1: 0, x2: 0, y2: 200, stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round' }, s);
      const grey = el('rect', Object.assign({ x: -40, y: -50, width: 80, height: 48, rx: 10, fill: C.G2 }, ST), s);
      const blue = el('rect', Object.assign({ x: -40, y: -50, width: 80, height: 48, rx: 10, fill: C.BLUE }, ST), s);
      const tx = L.text(s, 0, -26, lbl, 32, { fill: '#fff', w: 800 });
      signs.push({ s, grey, blue, tx, x: gx[i], y: GROUND - 200 - 4 });
    });

    // people: 3 groups x 3
    const plan = [ // [group, offset x from center, row y offset, peel?]
      [0, -30, 0, 0], [0, 0, -12, 0], [0, 30, 0, 1],
      [1, -30, 0, 0], [1, 0, -12, 1], [1, 30, 0, 0],
      [2, -30, 0, 0], [2, 0, -12, 0], [2, 30, 0, 1],
    ];
    const people = plan.map((q, i) => {
      const p = L.Person(gPpl, { fill: ['#fff', C.SOFT, C.G2][(i + (i > 5 ? 1 : 0)) % 3], bag: i % 4 === 2 ? 1 : 0 });
      return { p, g: q[0], x0: gx[q[0]] + q[1], y0: GROUND + q[2], peel: q[3], i };
    });
    // z-order: back row first
    people.filter((q) => q.y0 < GROUND).forEach((q) => gPpl.insertBefore(q.p.g, gPpl.firstChild));

    const M = L.Mascot(gM);
    // flag held in right hand
    const flag = el('g', null, M.front);
    el('line', { x1: 0, y1: 0, x2: 56, y2: 0, stroke: C.INK, 'stroke-width': 5, 'stroke-linecap': 'round' }, flag);
    el('path', Object.assign({ d: 'M34 0 L34 -26 L66 -26 L66 0 Z', fill: C.BLUE, stroke: C.INK, 'stroke-width': 4 }, {}), flag);

    // start times per group
    const T0 = [1.25, 2.45, 3.65], V = 295, RUN = 3.0;
    const tracks = {};
    people.forEach((q) => {
      const ts = T0[q.g] + (2 - (q.i % 3)) * 0.14;
      tracks['p' + q.i] = [[0, 0], [ts, 0], [ts + 0.3, 44, 'inQuad'], [ts + 0.3 + RUN, 44 + V * RUN, 'linear']];
    });
    // mascot
    tracks.mx = [[0, 1000], [0.85, 560, 'outQuad'], [0.85, 560]];
    tracks.sq = [[0, 0], [0.8, 0], [0.9, 0.2, 'outQuad'], [1.05, -0.05, 'outQuad'], [1.25, 0, 'outQuad'], [6.0, 0], [6.2, 0.2, 'outQuad'], [6.35, -0.1, 'outQuad'], [6.7, 0, 'outBack']];
    tracks.jy = [[0, 0], [6.2, 0], [6.4, -44, 'outQuad'], [6.65, 0, 'inQuad']];
    tracks.amp = [[0, 1], [0.7, 1], [0.9, 0, 'outQuad']];
    // arm poses: stop (both up) vs wave (right arm)
    tracks.stop = [[0, 0], [0.95, 0], [1.1, 1, 'outBack'], [1.35, 1], [1.45, 0, 'inOutQuad'], [2.25, 0], [2.4, 1, 'outBack'], [2.55, 1], [2.65, 0, 'inOutQuad'], [3.45, 0], [3.6, 1, 'outBack'], [3.75, 1], [3.85, 0, 'inOutQuad']];
    tracks.wv = [[0, 0], [1.4, 0], [1.6, 1, 'outQuad'], [2.2, 1], [2.35, 0], [2.6, 0], [2.8, 1, 'outQuad'], [3.4, 1], [3.55, 0], [3.8, 0], [4.0, 1, 'outQuad'], [4.6, 1], [4.8, 0, 'inOutQuad']];
    tracks.look = [[0, 0], [1.0, -1, 'inOutQuad'], [1.45, -1], [2.2, 1, 'inOutQuad'], [2.35, -1, 'inOutQuad'], [3.4, 1, 'inOutQuad'], [3.55, -1, 'inOutQuad'], [4.6, 1, 'inOutQuad'], [5.6, 0, 'inOutQuad']];
    tracks.happy = [[0, 0], [6.15, 0], [6.16, 1]];
    // sign state: ring pop at departure, then grey
    [0, 1, 2].forEach((i) => {
      tracks['sg' + i] = [[0, 0], [T0[i] - 0.1, 0], [T0[i] + 0.4, 1, 'outQuad']];
      tracks['sp' + i] = [[0, 0], [T0[i] - 0.45, 0], [T0[i] - 0.25, 1, 'outBack'], [T0[i] + 0.15, 0, 'inOutQuad']];
    });

    function draw(S, t) {
      people.forEach((q) => {
        const d = S['p' + q.i];
        const x = q.x0 + d;
        let y = q.y0, k = 1.38 - (q.y0 < GROUND ? 0.06 : 0), op = 1;
        if (q.peel) {
          const pp = L.eio(P(x, 560, 690));
          y = q.y0 - 40 * pp; k -= 0.38 * pp; op = 1 - P(x, 690, 730);
        } else op = 1 - P(x, 820, 880);
        const moving = d > 0.5 && op > 0;
        const wait = Math.sin(t * 2.4 + q.i * 1.3) * 1.4;
        // walk cadence tied to distance
        q.p.set({ x, y, k, flip: 1, walk: d / 62, amp: moving ? 1 : 0, bob: moving ? 0 : wait, op });
      });
      signs.forEach((sg, i) => {
        const gv = S['sg' + i], pop = S['sp' + i];
        sg.blue.setAttribute('opacity', 1 - gv); sg.grey.setAttribute('opacity', 1);
        sg.tx.setAttribute('fill', gv > 0.5 ? '#8B95A1' : '#fff');
        tf(sg.s, `translate(${sg.x} ${sg.y}) rotate(${Math.sin(t * 20) * 4 * pop}) scale(${1 + 0.0 * pop})`);
      });
      // mascot
      const blink = (() => { for (const b of [0.6, 3.1, 5.2]) if (t >= b && t < b + 0.16) return t - b; return -1; })();
      const mx = S.mx, walk = (1000 - mx) / 70;
      const wave = Math.sin(t * 13) * 28 * S.wv;
      // arms: stop = both up; wave = right arm sweeping forward
      const aR = 18 + S.stop * 148 + S.wv * (100 + wave) * (1 - S.stop) + (S.happy > 0.5 ? 120 + Math.sin(t * 16) * 10 : 0);
      const aL = 14 + S.stop * 120 + (S.happy > 0.5 ? 120 : 0);
      const info = M.set({
        x: mx, y: 580 + S.jy, k: 1.28, sx: 1 + S.sq, sy: 1 - S.sq, rot: S.stop * 0 + (S.look * 2.5), walk, amp: S.amp, look: S.look,
        blinkT: blink, happy: S.happy, smile: S.happy ? 1 : 0, armL: aL, armR: Math.min(aR, 178), armFront: 1,
      });
      // flag at right hand
      const e = info.armR, ang = -90 + Math.sin(t * 13) * 18 * S.wv + (aR > 150 ? 0 : 0);
      flag.setAttribute('transform', `translate(${e[0]} ${e[1]}) rotate(${ang})`);
      flag.setAttribute('opacity', S.happy > 0.5 ? 1 : 1);
    }
    return { tracks, draw };
  });
})();
