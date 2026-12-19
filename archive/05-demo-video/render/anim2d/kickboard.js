/* kickboard: 말랑이 kicks off, accelerates with speed lines and overtakes a walking pictogram. 3.8s, 900x600 */
(function () {
  const L = Anim2D.lib, C = L.C, el = L.el, tf = L.tf, P = L.P;
  const DUR = 3.8, GY = 566;
  L.register('kickboard', 900, 600, DUR, function (svg, S) {
    const ST = { stroke: C.INK, 'stroke-width': 3.5, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' };
    const g = (p) => el('g', null, p || svg);
    const gBack = g(), gStreak = g(), gWalker = g(), gM = g(), gFx = g();
    el('rect', { x: -200, y: 528, width: 1300, height: 90, fill: C.SOFT }, gBack);
    el('line', Object.assign({ x1: -200, y1: 528, x2: 1100, y2: 528 }, ST), gBack);
    for (let i = 0; i < 9; i++) el('line', { x1: -120 + i * 140, y1: 596, x2: -70 + i * 140, y2: 596, stroke: C.G2, 'stroke-width': 4, 'stroke-linecap': 'round' }, gBack);
    // streaks (screen-space wind lines)
    const SY = [150, 205, 262, 320, 372, 430, 480];
    const streaks = SY.map((y, i) => ({ y, l: el('line', { y1: y, y2: y, stroke: C.G1, 'stroke-width': 4, 'stroke-linecap': 'round' }, gStreak), x0: (i * 331) % 1000, len: 70 + (i * 41) % 70 }));
    const walker = L.Person(gWalker, { fill: C.SOFT, bag: 1 });

    // kickboard + mascot
    const kb = g(gM);
    const wheelB = el('circle', Object.assign({ r: 14, fill: '#fff' }, ST), kb), wheelF = el('circle', Object.assign({ r: 14, fill: '#fff' }, ST), kb);
    const deck = el('rect', Object.assign({ x: -78, y: -34, width: 156, height: 12, rx: 6, fill: C.BLUE }, ST), kb);
    const stem = el('path', Object.assign({ d: 'M62 -30L74 -128M60 -128H92', fill: 'none' }, { stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round' }), kb);
    const legs = el('g', { fill: 'none', stroke: C.INK, 'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, gM);
    const legF = el('path', null, legs), legR = el('path', null, legs);
    const M = L.Mascot(gM);
    gM.insertBefore(legs, M.g);
    const trail = [0, 1, 2, 3].map(() => el('line', Object.assign({ stroke: C.INK }, { 'stroke-width': 3.5, 'stroke-linecap': 'round' }), gFx));
    const dust = [0, 1, 2].map(() => el('circle', { fill: 'none', stroke: C.G1, 'stroke-width': 3 }, gFx));

    const KS = [0.5, 0.98, 1.4], KD = 0.4;
    const tracks = {
      mx: [[0, 140], [0.4, 140], [3.3, 1080, 'inQuad']],
      sx: [[0, 0], [0.4, 0], [3.8, 2600, 'inQuad']],
      lean: [[0, 0], [0.4, 0], [0.5, -4, 'outQuad'], [1.9, 7, 'inOutQuad'], [3.3, 11, 'inQuad']],
      wx: [[0, 380], [3.8, 540, 'linear']],
      ww: [[0, 0], [2.05, 0], [2.25, 1, 'outQuad'], [2.7, -0.4, 'inOutQuad'], [3.1, 0, 'outQuad']],
      squat: [[0, 0], [0.3, 0], [0.45, 0.14, 'outQuad'], [0.6, 0, 'outBack']],
      arms: [[0, 28], [0.4, 28], [1.9, 40, 'inOutQuad']],
    };
    function draw(S, t) {
      const mx = S.mx, k = 1.12;
      const v = 1;
      // streaks
      const sp = Math.min(1, S.sx / 1500);
      streaks.forEach((s, i) => {
        const x = ((s.x0 - S.sx * (0.5 + (i % 3) * 0.25)) % 1100 + 1100) % 1100 - 100;
        const len = s.len * (0.3 + sp * 2.2);
        s.l.setAttribute('x1', x); s.l.setAttribute('x2', x + len); s.l.setAttribute('opacity', Math.min(1, sp * 4));
      });
      // walker
      const wsx = S.wx, wwalk = (wsx - 380) / 55;
      walker.set({ x: wsx, y: 532, k: 1.6, flip: 1, walk: wwalk, amp: 1, rot: S.ww * -7 });
      // kickboard
      const bounce = mx > 100 ? Math.sin(t * 40) * 0.7 * Math.min(1, sp * 3) : 0;
      const gy = GY + bounce;
      const wr = S.sx / 14 * 57.3 * 0.1;
      tf(kb, `translate(${mx} ${gy}) rotate(${S.lean * 0.35}) scale(1.12)`);
      wheelB.setAttribute('cx', -56); wheelB.setAttribute('cy', -14); wheelF.setAttribute('cx', 56); wheelF.setAttribute('cy', -14);
      // mascot anchored at feet on deck
      const deckY = gy - 34 * 1.12;
      const cx = mx - 6;
      const arms = S.arms;
      const bl = (() => { for (const b of [1.0, 2.7]) if (t >= b && t < b + 0.16) return t - b; return -1; })();
      // legs: front foot on deck, rear foot kicks
      const hipF = [cx + 22 * k, deckY - 24 * k - S.squat * 12], hipR = [cx - 22 * k, deckY - 24 * k - S.squat * 12];
      const footF = [cx + 26 * k, deckY], footRdeck = [cx - 30 * k, deckY];
      let ph = -1; for (const ks of KS) if (t >= ks && t < ks + KD) ph = (t - ks) / KD;
      let footR = footRdeck, kickDust = -1;
      if (ph >= 0) {
        if (ph < 0.55) { const u = L.eio(ph / 0.55); footR = [cx - 30 * k - 54 * u, L.lerp(deckY, gy + 0, Math.min(1, u * 1.4))]; }
        else { const u = L.eio((ph - 0.55) / 0.45); const gx = cx - 30 * k - 54; footR = [L.lerp(gx, cx - 30 * k, u), L.lerp(gy, deckY, u) - Math.sin(u * Math.PI) * 26]; }
      }
      const kneeF = [(hipF[0] + footF[0]) / 2 + 8, (hipF[1] + footF[1]) / 2 - 2];
      const kneeR = [(hipR[0] + footR[0]) / 2 - 4 - (footR[0] < footRdeck[0] ? 8 : 0), (hipR[1] + footR[1]) / 2];
      legF.setAttribute('d', `M${hipF[0]} ${hipF[1]}L${footF[0]} ${footF[1]}l9 0`);
      legR.setAttribute('d', `M${hipR[0]} ${hipR[1]}L${footR[0]} ${footR[1]}l9 0`);
      // arms to handlebar (stem top at world)
      const hb = [mx + 74 * 1.12 * Math.cos(S.lean * 0.35 * Math.PI / 180) - 0, gy - 128 * 1.12];
      const shR = [cx + 58 * k, deckY - 66 * k - S.squat * 12];
      const dx = hb[0] - shR[0], dy = hb[1] - shR[1], len = Math.hypot(dx, dy) / k;
      const aR = Math.atan2(dx, dy) * 180 / Math.PI;
      M.set({ x: cx, y: deckY + 0 + 0 * S.squat + (S.squat * 12), k, sx: 1 + S.squat * 0.4, sy: 1 - S.squat * 0.6, rot: S.lean, leg: 0, look: 1, blinkT: bl, armL: 20, armR: aR, reach: Math.min(len, 95), armFront: 1 });
      trail.forEach((l, i) => { const o = Math.min(1, sp * 5), y = gy - 40 - i * 34, x2 = mx - 90 - (i % 2) * 20, len = 20 + sp * 150 * (1 - i * 0.12); l.setAttribute('x1', x2 - len); l.setAttribute('x2', x2); l.setAttribute('y1', y); l.setAttribute('y2', y); l.setAttribute('opacity', o); });
      // dust puffs at ground kicks
      dust.forEach((d, i) => {
        const u = (t - KS[i] - KD * 0.5) / 0.45;
        const on = u >= 0 && u < 1;
        d.setAttribute('opacity', on ? 1 - u : 0);
        d.setAttribute('cx', mx - 100 - 30 * u); d.setAttribute('cy', gy - 8 - 10 * u); d.setAttribute('r', 8 + 22 * u);
      });
    }
    return { tracks, draw };
  });
})();
