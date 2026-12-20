/* taste: 말랑이 hops onto 3 taste tags; the thinking cloud re-orders 3 bars ("model learns"). 5.8s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 5.8;
  L.register('taste', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' };
    const g = (p) => el('g', null, p || svg);
    const gCloud = g(), gDots = g(), gTags = g(), gM = g();
    const TOP = 466;

    // ---- tags ----
    const defs = [['조용한', 147, 150], ['대화하기 좋은', 380, 262], ['가볍게 한두 잔', 683, 292]];
    const tags = defs.map(([label, cx, w]) => {
      const t = g(gTags);
      el('rect', Object.assign({ x: -w / 2, y: 0, width: w, height: 62, rx: 31, fill: '#fff' }, ST), t);
      const on = el('rect', Object.assign({ x: -w / 2, y: 0, width: w, height: 62, rx: 31, fill: C.BLUE }, ST), t);
      const tx = L.text(t, 0, 33, label, 31, { fill: C.INK });
      const txOn = L.text(t, 0, 33, label, 31, { fill: '#fff' });
      return { t, on, tx, txOn, cx, w };
    });

    const slot = [96, 142, 188];
    // ---- thinking cloud with 3 bars ----
    const cloud = g(gCloud);
    const cc = [[290, 150, 52], [350, 108, 56], [430, 96, 58], [510, 104, 56], [580, 132, 52], [590, 180, 44], [520, 204, 44], [440, 208, 40], [360, 204, 44], [296, 188, 40]];
    cc.forEach((c) => el('circle', Object.assign({ cx: c[0], cy: c[1], r: c[2], fill: '#fff' }, ST), cloud));
    el('rect', Object.assign({ x: 300, y: 112, width: 280, height: 94, fill: '#fff' }, { stroke: 'none' }), cloud);
    cc.forEach((c) => el('circle', { cx: c[0], cy: c[1], r: c[2] - 1.75, fill: '#fff' }, cloud));
    el('rect', { x: 296, y: 100, width: 290, height: 104, fill: '#fff' }, cloud);
    const bars = [];
    ['A', 'B', 'C'].forEach((k, i) => {
      const b = g(cloud);
      el('circle', Object.assign({ cx: 342, cy: 0, r: 13, fill: '#fff' }, ST), b);
      const grey = el('rect', { x: 366, y: -13, width: 200, height: 26, rx: 13, fill: C.G2 }, b);
      const blue = el('rect', { x: 366, y: -13, width: 200, height: 26, rx: 13, fill: C.BLUE }, b);
      bars.push({ b, grey, blue });
    });
    const dots = [el('circle', Object.assign({ r: 10, fill: '#fff' }, ST), gDots), el('circle', Object.assign({ r: 6, fill: '#fff' }, ST), gDots)];
    const ding = g(gCloud);
    for (let i = 0; i < 5; i++) el('line', { x1: 0, y1: -118, x2: 0, y2: -142, stroke: C.BLUE, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${-60 + i * 30})` }, ding);

    const M = L.Mascot(gM);

    // ---- timeline ----
    const hopT = [[0.15, 0.95, -90, 147], [1.65, 2.4, 147, 380], [3.1, 3.9, 380, 683]];
    const tracks = {};
    // mascot x / y as hops: x eased, y arc (up outQuad, down inQuad)
    tracks.mx = [[0, -90], [0.15, -90, 'linear'], [0.95, 147, 'outSine'], [1.65, 147], [2.4, 380, 'inOutSine'], [3.1, 380], [3.9, 683, 'inOutSine']];
    tracks.jy = [[0, 0], [0.15, 0], [0.5, -110, 'outQuad'], [0.95, 0, 'inQuad'], [1.65, 0], [1.98, -80, 'outQuad'], [2.4, 0, 'inQuad'], [3.1, 0], [3.5, -85, 'outQuad'], [3.9, 0, 'inQuad']];
    tracks.sq = [[0, 0], [0.0, 0], [0.95, 0, 'linear'], [1.03, 0.22, 'outQuad'], [1.35, 0, 'outBack'], [1.45, 0, 'linear'], [1.65, 0.2, 'inOutQuad'], [1.76, -0.12, 'outQuad'], [2.4, -0.06, 'linear'], [2.47, 0.22, 'outQuad'], [2.85, 0, 'outBack'],
      [2.9, 0], [3.1, 0.2, 'inOutQuad'], [3.22, -0.12, 'outQuad'], [3.9, -0.06, 'linear'], [3.97, 0.24, 'outQuad'], [4.4, 0, 'outBack']];
    tracks.happy = [[0, 0], [4.4, 0], [4.41, 1]];
    tracks.cheer = [[0, 0], [4.3, 0], [4.55, 1, 'outBack'], [5.8, 1]];
    // tag press + on
    tags.forEach((tg, i) => {
      const land = [0.95, 2.4, 3.9][i];
      tracks['ty' + i] = [[0, 0], [land, 0], [land + 0.07, 9, 'outQuad'], [land + 0.5, 0, 'outBack']];
      tracks['on' + i] = [[0, 0], [land + 0.02, 0], [land + 0.1, 1, 'linear']];
      tracks['tp' + i] = [[0, 0], [0.05 + i * 0.1, 0], [0.4 + i * 0.1, 1, 'outBack']];
    });
    // cloud pulse + bars
    tracks.cl = [[0, 0], [0.3, 0], [0.7, 1, 'outBack'], [5.8, 1]];
    tracks.pulse = [[0, 0], [1.0, 0], [1.1, 1, 'outQuad'], [1.5, 0, 'outQuad'], [2.45, 0], [2.55, 1, 'outQuad'], [2.95, 0, 'outQuad'], [3.95, 0], [4.05, 1, 'outQuad'], [4.45, 0, 'outQuad']];
    // slots y: 90 / 135 / 180 ; lengths 0..1
    // A,B,C ranks over time: initial A,B,C ; tap1 A,C,B ; tap2 C,A,B ; tap3 C,B,A? final C (blue) top
    tracks.yA = [[0, slot[0]], [2.5, slot[0]], [3.05, slot[1], 'inOutCubic'], [4.05, slot[1]], [4.6, slot[2], 'inOutCubic']];
    tracks.yB = [[0, slot[1]], [1.1, slot[1]], [1.65, slot[2], 'inOutCubic'], [4.05, slot[2]], [4.6, slot[1], 'inOutCubic']];
    tracks.yC = [[0, slot[2]], [1.1, slot[2]], [1.65, slot[1], 'inOutCubic'], [2.5, slot[1]], [3.05, slot[0], 'inOutCubic']];
    tracks.lA = [[0, 0.0], [0.3, 0.0], [0.8, 0.86, 'outQuad'], [1.1, 0.86], [1.65, 0.8, 'inOutQuad'], [3.05, 0.68, 'inOutQuad'], [4.05, 0.66, 'linear'], [4.6, 0.4, 'inOutQuad']];
    tracks.lB = [[0, 0.0], [0.4, 0.0], [0.9, 0.58, 'outQuad'], [1.1, 0.58], [1.65, 0.5, 'inOutQuad'], [3.05, 0.4, 'inOutQuad'], [4.05, 0.4, 'linear'], [4.6, 0.56, 'inOutQuad']];
    tracks.lC = [[0, 0.0], [0.5, 0.0], [1.0, 0.34, 'outQuad'], [1.1, 0.34], [1.65, 0.62, 'inOutQuad'], [2.5, 0.62, 'linear'], [3.05, 0.9, 'inOutQuad'], [4.05, 0.92, 'linear'], [4.6, 1.0, 'inOutQuad']];
    tracks.bA = [[0, 1], [1.5, 1], [1.8, 0, 'inOutQuad']];
    tracks.bB = [[0, 0], [5.9, 0]];
    tracks.bC = [[0, 0], [2.7, 0], [3.0, 1, 'inOutQuad']];
    tracks.ding = [[0, 0], [4.7, 0], [4.8, 0.3, 'linear'], [5.3, 1, 'outQuad']];

    function draw(S, t) {
      // tags
      tags.forEach((tg, i) => {
        const pop = Math.max(0.001, S['tp' + i]);
        tf(tg.t, `translate(${tg.cx} ${TOP + S['ty' + i]}) translate(0 31) scale(${pop},${pop}) translate(0 -31) translate(0 0)`);
        tf(tg.t, `translate(${tg.cx} ${TOP + S['ty' + i]}) translate(0 31) scale(${pop * (1 + 0.04 * Math.max(0, 1 - Math.abs(S['ty' + i] - 4) / 6) * S['on' + i] * 0)},${pop * (1 - S['ty' + i] * 0.006)}) translate(0 -31)`);
        const o = S['on' + i];
        tg.on.setAttribute('opacity', o); tg.txOn.setAttribute('opacity', o); tg.tx.setAttribute('opacity', 1 - o);
      });
      // cloud
      const cp = Math.max(0.001, S.cl);
      tf(gCloud, `translate(440 150) scale(${cp * (1 + 0.03 * S.pulse)},${cp * (1 - 0.025 * S.pulse)}) translate(-440 -150)`);
      [['A', 0], ['B', 1], ['C', 2]].forEach(([k, i]) => {
        const b = bars[i], y = S['y' + k], l = S['l' + k];
        b.b.setAttribute('transform', `translate(0 ${y})`);
        const w = Math.max(0.01, l * 200);
        b.grey.setAttribute('width', w); b.blue.setAttribute('width', w);
        // leading bar (highest y slot) is blue
        const lead = L.clamp((slot[1] - y) / (slot[1] - slot[0]), 0, 1);
        b.blue.setAttribute('opacity', lead); b.grey.setAttribute('opacity', 1);
      });
      const di = S.ding;
      ding.setAttribute('opacity', di > 0 && di < 1 ? 1 - di * 0.2 : 0);
      tf(ding, `translate(440 150) scale(${0.9 + di * 0.25}) translate(0 12)`);
      ding.setAttribute('opacity', di > 0 ? Math.max(0, 1 - Math.max(0, di - 0.6) / 0.4) : 0);
      // mascot
      const bl = (() => { for (const b of [0.9, 2.2, 3.7, 5.2]) if (t >= b && t < b + 0.16) return t - b; return -1; })();
      const flying = Math.abs(S.jy) > 1;
      const feetY = TOP + (S.jy === 0 ? 0 : 0) + S.jy + (S.mx > 100 ? 0 : 0);
      // find platform press under mascot
      const onTag = (() => { for (let i = 0; i < 3; i++) if (Math.abs(S.mx - tags[i].cx) < 4) return S['ty' + i]; return 0; })();
      const cheer = S.cheer, ar = 20 + (flying ? 85 : 0) + cheer * (120 + Math.sin(t * 14) * 12);
      M.set({
        x: S.mx, y: feetY + onTag, k: 1.05, sx: 1 + S.sq, sy: 1 - S.sq - (flying ? -0.08 : 0), rot: 0, flip: 1, amp: 0, look: -0.3, blinkT: bl,
        happy: S.happy, smile: S.happy, armL: ar, armR: ar, armFront: 0,
      });
      // thought dots trail from cloud to head
      const hx = S.mx, hy = feetY + onTag - 150;
      dots[0].setAttribute('cx', L.lerp(300, hx, 0.62)); dots[0].setAttribute('cy', L.lerp(238, hy, 0.62));
      dots[1].setAttribute('cx', L.lerp(300, hx, 0.88)); dots[1].setAttribute('cy', L.lerp(238, hy, 0.88));
      gDots.setAttribute('opacity', S.cl > 0.5 ? 1 : 0);
    }
    return { tracks, draw };
  });
})();
