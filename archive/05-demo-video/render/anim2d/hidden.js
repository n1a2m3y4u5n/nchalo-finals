/* hidden: 핫플 queues -> 말랑이 walks past -> quiet alley -> cozy shop lights up blue -> sits -> "-20%" flips on sign. 6.4s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 6.4;
  L.register('hidden', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' };
    const g = (p) => el('g', null, p || svg);
    const W = g(); const gBack = g(W), gQ = g(W), gShop = g(W), gM = g(W), gFront = g(W);
    tf(gShop, 'translate(90 0)');

    // ground
    el('rect', { x: -140, y: 520, width: 1200, height: 90, fill: C.SOFT }, gBack);
    el('line', Object.assign({ x1: -140, y1: 520, x2: 1060, y2: 520 }, ST), gBack);
    for (let i = 0; i < 11; i++) el('line', { x1: -130 + i * 120, y1: 596, x2: -70 + i * 120, y2: 596, stroke: C.G2, 'stroke-width': 4, 'stroke-linecap': 'round' }, gBack);

    // hot shops
    function hot(x, label, wait) {
      const s = g(gBack);
      el('rect', Object.assign({ x, y: 190, width: 215, height: 330, rx: 6, fill: '#fff' }, ST), s);
      el('rect', Object.assign({ x: x + 14, y: 200, width: 187, height: 52, rx: 8, fill: C.SOFT }, ST), s);
      L.text(s, x + 107, 227, label, 32, { fill: C.INK });
      // awning (grey stripes)
      for (let i = 0; i < 5; i++) el('path', { d: `M${x + 10 + i * 39} 270h39v26a19.5 19.5 0 0 1 -39 0z`, fill: i % 2 ? '#fff' : C.G2, stroke: C.INK, 'stroke-width': 3 }, s);
      // window + door
      el('rect', Object.assign({ x: x + 128, y: 330, width: 72, height: 100, rx: 6, fill: C.SOFT }, ST), s);
      el('rect', Object.assign({ x: x + 22, y: 350, width: 66, height: 170, rx: 6, fill: C.G2 }, ST), s);
      el('circle', { cx: x + 76, cy: 440, r: 4, fill: C.INK }, s);
      // wait chip
      const chip = g(s); if (!wait) chip.setAttribute('display','none');
      el('rect', Object.assign({ x: x + 8, y: 118, width: 199, height: 52, rx: 26, fill: '#fff' }, ST), chip);
      L.text(chip, x + 107, 144, wait, 30, { fill: C.INK });
      return s;
    }
    hot(10, '핫플', ''); hot(285, '핫플', '');

    // alley wall + lamp
    el('rect', Object.assign({ x: 500, y: 190, width: 190, height: 330, fill: C.SOFT }, ST), gBack);
    el('path', { d: 'M520 520V300', stroke: C.G1, 'stroke-width': 3 }, gBack);
    el('rect', Object.assign({ x: 524, y: 266, width: 22, height: 34, rx: 5, fill: '#fff' }, ST), gBack);

    // queue people
    const people = [];
    const spec = [];
    [[160, 0], [228, 1], [296, 2]].forEach((a) => spec.push({ x: a[0], i: a[1], q: 'A' }));
    [[470, 0], [538, 1]].forEach((a) => spec.push({ x: a[0], i: a[1] + 5, q: 'B' }));
    spec.forEach((s, i) => {
      const p = L.Person(gQ, { fill: ['#fff', C.SOFT, C.G2][i % 3], bag: i % 3 === 1 ? 1 : 0 });
      people.push(Object.assign({ p, y: 512 }, s));
    });
    [[194, 'A'], [262, 'A'], [504, 'B'], [572, 'B']].forEach((a, i) => {
      const p = L.Person(gQ, { fill: [C.SOFT, '#fff'][i % 2] });
      people.push({ p, x: a[0], y: 496, q: a[1], i: 9 + i, back: 1 });
    });
    people.filter((q) => q.back).forEach((q) => gQ.insertBefore(q.p.g, gQ.firstChild));

    // cozy shop
    const shop = g(gShop);
    el('rect', Object.assign({ x: 600, y: 340, width: 262, height: 180, rx: 6, fill: '#fff' }, ST), shop);
    el('path', { d: 'M594 340h274l-20 -44h-234z', fill: C.SOFT, stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round' }, shop);
    // window (lights up)
    const winG = g(shop);
    el('rect', Object.assign({ x: 618, y: 368, width: 100, height: 96, rx: 6, fill: '#fff' }, ST), winG);
    const lit = el('rect', { x: 620, y: 370, width: 96, height: 92, rx: 4, fill: C.BLUE }, winG);
    const inner = g(winG);
    el('circle', { cx: 650, cy: 396, r: 8, fill: '#fff' }, inner);
    el('path', { d: 'M636 456v-24h30v24', stroke: '#fff', 'stroke-width': 4, fill: 'none', 'stroke-linejoin': 'round' }, inner);
    el('rect', { x: 680, y: 428, width: 26, height: 28, rx: 4, fill: '#fff' }, inner);
    el('rect', Object.assign({ x: 618, y: 368, width: 100, height: 96, rx: 6, fill: 'none' }, ST), winG);
    el('line', { x1: 668, y1: 368, x2: 668, y2: 464, stroke: C.INK, 'stroke-width': 3 }, winG);
    // rays
    const rays = g(shop);
    for (let i = 0; i < 7; i++) {
      const a = (-110 + i * 36) * Math.PI / 180, cx = 668, cy = 416;
      el('line', { x1: cx + Math.cos(a) * 82, y1: cy + Math.sin(a) * 78, x2: cx + Math.cos(a) * 102, y2: cy + Math.sin(a) * 98, stroke: C.BLUE, 'stroke-width': 4, 'stroke-linecap': 'round' }, rays);
    }
    // door
    el('rect', Object.assign({ x: 772, y: 392, width: 64, height: 128, rx: 6, fill: C.G2 }, ST), shop);
    el('circle', { cx: 822, cy: 462, r: 4, fill: C.INK }, shop);
    // sign plate (flips): front "숨은 핫플", back "-20%"
    const sign = g(shop);
    const sA = g(sign), sB = g(sign);
    el('rect', Object.assign({ x: -80, y: -26, width: 160, height: 52, rx: 10, fill: '#fff' }, ST), sA);
    L.text(sA, 0, 0, '숨은 핫플', 30, { fill: C.INK });
    el('rect', Object.assign({ x: -80, y: -26, width: 160, height: 52, rx: 10, fill: C.BLUE }, ST), sB);
    L.text(sB, 0, 1, '−20%', 38, { fill: '#fff', w: 800 });
    // bench
    const bench = g(gShop);
    el('rect', Object.assign({ x: 745, y: 498, width: 112, height: 14, rx: 5, fill: '#fff' }, ST), bench);
    el('line', { x1: 759, y1: 512, x2: 759, y2: 524, stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round' }, bench);
    el('line', { x1: 843, y1: 512, x2: 843, y2: 524, stroke: C.INK, 'stroke-width': 4, 'stroke-linecap': 'round' }, bench);

    // mascot
    const M = L.Mascot(gM);
    // sparkle ticks when seated
    const spark = g(gFront);
    for (let i = 0; i < 3; i++) el('line', { x1: 0, y1: -14, x2: 0, y2: -30, stroke: C.BLUE, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${(i - 1) * 40})` }, spark);

    const tracks = {
      mx: [[0, -140], [2.3, 560, 'outQuad'], [2.95, 560], [4.2, 872, 'inOutSine']],
      my: [[0, 582], [2.95, 582], [4.2, 514, 'inOutSine'], [4.35, 514]],
      mk: [[0, 1.25], [2.95, 1.25], [4.2, 1.08, 'inOutSine']],
      amp: [[0, 1], [2.0, 1], [2.45, 0, 'outQuad'], [3.0, 0], [3.1, 1], [4.0, 1], [4.25, 0, 'outQuad']],
      look: [[0, 0], [1.2, 0], [1.5, -1, 'inOutQuad'], [1.95, -1], [2.25, 0, 'inOutQuad'], [2.5, 1, 'outQuad'], [3.0, 1], [3.1, 0]],
      tilt: [[0, 0], [2.3, 0], [2.55, -5, 'outQuad'], [3.0, -5], [3.2, 0, 'inOutQuad']],
      // hop + sit
      jy: [[0, 0], [4.3, 0], [4.45, -50, 'outQuad'], [4.7, 0, 'inQuad'], [4.7, 0]],
      sq: [[0, 0], [4.15, 0], [4.3, 0.2, 'outQuad'], [4.45, -0.12, 'outQuad'], [4.7, -0.05, 'linear'], [4.78, 0.22, 'outQuad'], [5.1, 0, 'outBack']],
      sit: [[0, 0], [4.6, 0], [4.85, 1, 'outBack']],
      sy: [[0, 0], [4.6, 0], [4.9, 0]],
      happy: [[0, 0], [5.55, 0], [5.56, 1]],
      lit: [[0, 0], [3.4, 0], [3.7, 1, 'outBack']],
      ray: [[0, 0], [3.4, 0], [3.65, 1, 'outBack'], [4.5, 1], [4.9, 0.0, 'inQuad']],
      flip: [[0, 0], [5.0, 0], [5.28, 1, 'inQuad'], [5.58, 2, 'outBack']],
      cam: [[0, 0], [2.4, 0], [4.2, 118, 'inOutSine']],
      shuf: [[0, 0], [1.3, 0], [2.0, 1, 'inOutQuad']],
      nsp: [[0, 0], [5.6, 0], [5.7, 1, 'outBack'], [6.4, 1]],
    };

    function draw(S, t) {
      tf(W, 'translate(' + (-S.cam) + ' 0)');
      // queue
      people.forEach((q, i) => {
        const adv = S.shuf; // queue steps forward
        const head = q.i === 0 || q.i === 5;
        const dx = -68 * adv;
        const x = q.x + (q.i === 0 || q.i === 5 ? 0 : dx);
        const walkAmp = adv > 0 && adv < 1 && !head ? 1 : 0;
        const bob = Math.sin(t * 2.2 + i * 1.7) * 1.2;
        const op = head ? 1 - L.P(adv, 0.35, 0.9) : 1;
        q.p.set({ x: head ? x - 40 * adv : x, y: q.y, k: 1.45, flip: -1, walk: adv * 1.5 + i * 0.1, amp: walkAmp, bob, op });
      });
      // mascot
      const walkPhase = (S.mx + (582 - S.my) * 2.2) / 75;
      const bl = (() => { const bs = [1.0, 3.25, 5.9]; for (const b of bs) { if (t >= b && t < b + 0.16) return t - b; } return -1; })();
      const wave = S.happy > 0.5 ? Math.sin(t * 16) * 14 : 0;
      const armR = S.happy > 0.5 ? 140 + wave : 14;
      const sitOff = S.sit;
      M.set({
        x: S.mx, y: S.my + S.jy + 20 * 0, k: S.mk, sx: 1 + S.sq, sy: 1 - S.sq, rot: S.tilt + S.look * 2, flip: 1, walk: walkPhase, amp: S.amp, leg: 1,
        look: S.look, blinkT: bl, happy: S.happy, smile: S.happy ? 1 : 0, sit: sitOff, armL: S.sit > 0.5 ? 25 : 14, armR: armR,
      });
      // window light
      const lp = Math.max(0, S.lit);
      lit.setAttribute('opacity', Math.min(1, lp));
      inner.setAttribute('opacity', Math.min(1, lp));
      rays.setAttribute('opacity', Math.max(0, Math.min(1, S.ray)));
      tf(rays, `translate(668 416) scale(${0.85 + 0.2 * S.ray}) translate(-668 -416)`);
      // sign flip
      const f = S.flip; // 0..1 -> front scaleX 1..0 ; 1..2 -> back 0..1
      const sx = f < 1 ? 1 - f : f - 1;
      sA.setAttribute('opacity', f < 1 ? 1 : 0); sB.setAttribute('opacity', f < 1 ? 0 : 1);
      const pop = f >= 1 ? 1 + 0.0 * (f - 1) : 1;
      tf(sign, `translate(731 328) scale(${Math.max(0.02, sx)},${pop})`);
      // sparkle
      spark.setAttribute('opacity', S.nsp > 0.01 && t < 6.1 ? 1 : 0);
      const sk = Math.min(1, S.nsp) * (1 + 0.1 * Math.sin(t * 20));
      tf(spark, `translate(${S.mx - 70} ${S.my - 190}) scale(${sk * 0.9})`);
    }
    return { tracks, draw };
  });
})();
