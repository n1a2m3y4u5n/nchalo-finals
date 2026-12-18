// 경로선 위 진행 방향 화살표: 선 위에 흰 쉐브론을 일정 화면 간격(px)마다 올리고 선의 방향으로 돌린다.
// 확대·이동이 끝날 때마다 다시 계산하고, 화면에서 40px보다 짧은 조각은 건너뛴다. 점선은 쓰지 않는다.
const SVG = (deg) => `<svg viewBox="-8 -8 16 16" width="16" height="16" style="transform:rotate(${deg}deg)" aria-hidden="true"><path d="M-3 -3.6 L2 0 L-3 3.6" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

/**
 * 화살표 층을 만든다. lines() 는 [{ pts: [[lat,lng],...], gap?: px }] 를 돌려주고 gap 이 없으면 opt.gap(기본 110).
 * 돌려주는 것: update() 다시 그림, remove() 걷기. avoid() 는 피할 [lat,lng] 목록(핀)이다.
 */
export function routeArrows(map, lines, { gap = 110, avoid = () => [] } = {}) {
  const L = window.L;
  const layer = L.layerGroup().addTo(map);
  function update() {
    layer.clearLayers();
    if (!map || !map._loaded) return;
    const pins = avoid().map((a) => map.latLngToContainerPoint(a));
    lines().forEach(({ pts, gap: g }) => {
      if (!pts || pts.length < 2) return;
      const step = g || gap;
      const P = pts.map((p) => map.latLngToContainerPoint(p));
      const cum = [0];
      for (let i = 1; i < P.length; i += 1) cum.push(cum[i - 1] + Math.hypot(P[i].x - P[i - 1].x, P[i].y - P[i - 1].y));
      const total = cum[cum.length - 1];
      if (total < 40) return;
      const at = [];
      for (let s = Math.min(step / 2, total / 2); s < total - 14; s += step) at.push(s);
      let i = 1;
      at.forEach((s) => {
        while (i < P.length - 1 && cum[i] < s) i += 1;
        const seg = cum[i] - cum[i - 1] || 1;
        const k = (s - cum[i - 1]) / seg;
        const x = P[i - 1].x + (P[i].x - P[i - 1].x) * k;
        const y = P[i - 1].y + (P[i].y - P[i - 1].y) * k;
        if (pins.some((q) => Math.hypot(q.x - x, q.y - y) < 26)) return;
        const deg = (Math.atan2(P[i].y - P[i - 1].y, P[i].x - P[i - 1].x) * 180) / Math.PI;
        L.marker(map.containerPointToLatLng([x, y]), {
          interactive: false, keyboard: false, zIndexOffset: -500,
          icon: L.divIcon({ className: 'rarrow', iconSize: [16, 16], iconAnchor: [8, 8], html: SVG(Math.round(deg)) }),
        }).addTo(layer);
      });
    });
  }
  map.on('moveend zoomend', update);
  update();
  return { update, remove: () => { map.off('moveend zoomend', update); layer.remove(); } };
}
