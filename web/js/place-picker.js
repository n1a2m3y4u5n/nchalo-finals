// 장소 고르기 (Figma 확인 21 · 출발지 고르기 A안, 페이지 301:3): 출발지·집 고르기가 같이 쓴다.
// 검색 칸 아래 한 목록에서 바로 고르고, 고른 뒤에는 지도 위에서 한 번 확인한다(A3 313:160, PC 314:159).
// 결과는 "이름이 맞는 곳"(맞는 글자는 파랗게 굵게)과 "주소에 ○○가 들어간 곳" 두 묶음이고, 맨 아래에 "지도에서 직접 고르기".
// 전국 검색(/api/geo/search)과 먼저 보여 주는 동네·역 줄은 그대로다. 이 파일은 화면과 고르는 흐름만 맡는다.
import { geoSearcher, dedupe, FAIL_MSG } from './geo-search.js';
import { stageMap } from './stage.js';

const MQ_PC = '(min-width: 1024px)';
const SEOUL = [37.5665, 126.978];
const ICO = (n, w = 20, h = w) => `<img src="assets/icons/pp-${n}.svg" alt="" width="${w}" height="${h}">`;
const norm = (s) => String(s || '').replace(/\s+/g, '').toLowerCase();

/** 입력과 겹치는 글자를 <mark>로 감싼다(Apple Maps). 겹치는 곳이 없으면 그대로. */
function hl(text, q, esc) {
  const t = String(text || '');
  for (const k of [q, q.replace(/역$/, '')]) {
    const key = k.trim();
    if (!key) continue;
    const i = t.toLowerCase().indexOf(key.toLowerCase());
    if (i >= 0) return `${esc(t.slice(0, i))}<mark class="pp-hl">${esc(t.slice(i, i + key.length))}</mark>${esc(t.slice(i + key.length))}`;
  }
  return esc(t);
}

/** 카카오 주소("부산 부산진구 중앙대로 지하 730")에서 시·구만. */
const regionOf = (addr) => String(addr || '').split(/\s+/).slice(0, 2).join(' ');
/** 주소에서 검색어가 들어간 토막과 그 앞 토막("순천시 서면"). 없으면 시·구. */
function addrPart(addr, q) {
  const tk = String(addr || '').split(/\s+/).filter(Boolean);
  const key = q.trim().toLowerCase();
  const i = key ? tk.findIndex((x) => x.toLowerCase().includes(key)) : -1;
  if (i < 0) return regionOf(addr);
  return tk.slice(Math.max(0, i - 1), i + 1).join(' ');
}

/** 화면 틀: 검색 칸 · 빠른 목록 · 결과. col 안에 머리말 아래로 넣는다. */
export function pickerHTML({ tt, esc, placeholder, quickTop, quickTitle, quick }) {
  const rowHTML = (r, i) => `<li><button type="button" class="pp-row${r.accent ? ' is-accent' : ''}" data-q="${i}"><span class="pp-ico">${ICO(r.icon, 20)}</span><span class="pp-t">${esc(r.title)}</span>${r.sub ? `<span class="pp-s">${esc(r.sub)}</span>` : ''}${ICO('chev', 18)}</button></li>`;
  const top = quickTop.map((r, i) => rowHTML(r, i)).join('');
  const pop = quick.map((r, i) => `<li><button type="button" class="pp-row" data-p="${i}"><span class="pp-ico">${ICO('pin', 20)}</span><span class="pp-t">${esc(r.title)}</span><span class="pp-s">${esc(r.sub)}</span></button></li>`).join('');
  return `<div class="onb-search pp-search"><label class="onb-search-in"><img src="assets/icons/onb-search.svg" alt="" width="22" height="22"><input type="search" data-pp="q" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" aria-controls="pp-results" autocomplete="off" enterkeyhint="search"><button type="button" class="pp-clear" data-pp="clear" hidden aria-label="${esc(tt('지우기', 'Clear'))}">${ICO('xc', 22)}</button></label></div>
    <div class="pp-quick" data-pp="quick">
      <ul class="pp-list">${top}</ul>
      <p class="onb-msg" data-pp="msg" role="status"></p>
      ${quick.length ? `<h2 class="pp-sec">${esc(quickTitle)}</h2><ul class="pp-list">${pop}</ul>` : ''}
    </div>
    <div class="pp-results" id="pp-results" data-pp="results" hidden>
      <ul class="pp-list" data-pp="g1"></ul>
      <h2 class="pp-sec pp-sec-sub" data-pp="h2" hidden></h2>
      <ul class="pp-list" data-pp="g2"></ul>
      <p class="onb-empty" data-pp="empty" role="status"></p>
    </div>`;
}

/** 지도 쪽: PC는 오른쪽 면, 휴대폰은 고른 뒤 화면 전체를 덮는다. */
export function sideHTML({ tt, esc, n, total }) {
  return `<aside class="pp-side" data-pp="side" aria-label="${esc(tt('지도', 'Map'))}">
    <div class="pp-map" data-pp="map"></div>
    <div class="pp-centerpin" data-pp="cpin" hidden>${ICO('dot', 22)}</div>
    <div class="pp-mhead">
      <button type="button" class="onb-back" data-pp="mback" aria-label="${esc(tt('뒤로', 'Back'))}"><img src="assets/icons/onb-back.svg" alt="" width="24" height="24"></button>
      <span class="pp-mcount num" aria-label="${esc(tt(`${total}단계 중 ${n}단계`, `Step ${n} of ${total}`))}"><b>${n}</b> / ${total}</span>
    </div>
    <section class="pp-sheet" data-pp="sheet" aria-labelledby="pp-st" hidden>
      <h2 class="pp-st" id="pp-st" data-pp="st" tabindex="-1"></h2>
      <p class="pp-srow">${ICO('pin', 20)}<span data-pp="addr"></span></p>
      <p class="pp-srow" data-pp="lines-row" hidden>${ICO('train', 20)}<span data-pp="lines"></span></p>
      <button type="button" class="onb-btn1 pp-go" data-pp="go"></button>
      <button type="button" class="pp-again" data-pp="again">${esc(tt('다시 찾기', 'Search again'))}</button>
    </section>
  </aside>`;
}

/**
 * 화면을 잇는다. root = .onb-page-pick.
 * opts: tt, esc, local(s) → 먼저 보여 줄 줄, quickTop[{run}], quick[{place, home?}], copy{title(name), cta}, onConfirm(row), isGone().
 * row = {title, sub, addr, lines, place:{lat,lng,name}, home?}. 반환 { dispose() }.
 */
export function wirePicker(root, { tt, esc, local, quickTop, quick, copy, onConfirm, isGone = () => false, back }) {
  const $ = (k) => root.querySelector(`[data-pp="${k}"]`);
  const q = $('q'); const quickEl = $('quick'); const resEl = $('results'); const g1 = $('g1'); const g2 = $('g2'); const h2 = $('h2'); const empty = $('empty');
  const side = $('side'); const sheet = $('sheet'); const mapEl = $('map'); const cpin = $('cpin');
  const geo = geoSearcher();
  const pc = () => matchMedia(MQ_PC).matches;
  let map = null; let layer = null;
  let seq = 0; let query = '';
  let rows1 = []; let rows2 = [];
  let sel = null; let free = false; let lastView = null;

  // ------------------------------------------------------------ 지도
  function ensureMap() {
    if (map || !mapEl) return map;
    map = stageMap(mapEl, { center: lastView || SEOUL, zoom: lastView ? 16 : 12 });
    if (map && window.L) {
      layer = window.L.layerGroup().addTo(map);
      map.on('moveend', () => { if (free) { const c = map.getCenter(); sel = { ...sel, place: { lat: c.lat, lng: c.lng, name: sel.place.name } }; } });
    }
    return map;
  }
  function pinHTML(r, on, i) {
    const name = esc(r.title);
    if (on) return `<span class="pp-pin"><span class="pp-bubble">${name}</span><i></i><img src="assets/icons/pp-dot.svg" alt="" width="22" height="22"></span>`;
    return `<span class="pp-num"><b>${i + 1}</b></span>`;
  }
  function drawMarkers() {
    if (!map || !layer) return;
    layer.clearLayers();
    if (free) return;
    const L = window.L;
    const add = (r, on, i) => L.marker([r.place.lat, r.place.lng], { icon: L.divIcon({ className: 'pp-mk', html: pinHTML(r, on, i), iconSize: [0, 0], iconAnchor: [0, 0] }), interactive: !on && pc(), keyboard: false, zIndexOffset: on ? 1000 : 0 }).addTo(layer);
    if (pc()) {
      rows1.slice(0, 9).forEach((r, i) => { if (r !== sel) { const m = add(r, false, i); m.on('click', () => select(r)); } });
    }
    if (sel) add(sel, true, 0);
  }
  function focusMap() {
    if (!ensureMap()) return;
    map.invalidateSize();
    if (free) { const p = sel.place; map.setView([p.lat, p.lng], map.getZoom() < 15 ? 16 : map.getZoom(), { animate: false }); return; }
    const pts = [];
    if (sel) pts.push([sel.place.lat, sel.place.lng]);
    if (pc() && rows1.length > 1) rows1.slice(0, 9).forEach((r) => pts.push([r.place.lat, r.place.lng]));
    const sheetH = pc() ? 0 : Math.round((sheet.offsetHeight || 280) / 2);
    if (pts.length > 1 && window.L) {
      const b = window.L.latLngBounds(pts);
      // 흩어진 전국 결과는 모두 담으려 하지 않는다. 고른 곳 둘레만 보여 준다.
      const near = pts.filter((p) => b.isValid() && Math.abs(p[0] - pts[0][0]) < 0.02 && Math.abs(p[1] - pts[0][1]) < 0.025);
      if (near.length > 1) { map.fitBounds(window.L.latLngBounds(near), { maxZoom: 16, padding: [70, 70], animate: false }); return; }
    }
    if (pts[0]) { map.setView(pts[0], 16, { animate: false }); if (sheetH) map.panBy([0, sheetH], { animate: false }); }
  }

  // ------------------------------------------------------------ 고르기 · 확인
  function fillSheet() {
    const name = sel.place.name || sel.title;
    $('st').textContent = copy.title(name);
    $('addr').textContent = sel.addr || sel.sub || (free ? tt('지도를 움직여 핀을 맞춰 주세요', 'Move the map to place the pin') : '');
    const lr = $('lines-row');
    lr.hidden = !sel.lines;
    if (sel.lines) $('lines').textContent = sel.lines;
    $('go').textContent = copy.cta;
    sheet.hidden = false;
  }
  function select(r, { auto = false } = {}) {
    sel = r; free = !!r.free;
    lastView = [r.place.lat, r.place.lng];
    fillSheet();
    cpin.hidden = !free;
    root.classList.toggle('is-free', free);
    root.classList.add('has-sel');
    if (!auto || pc()) {
      if (!pc()) root.classList.add('is-confirm');
      ensureMap();
      requestAnimationFrame(() => { if (isGone()) return; focusMap(); drawMarkers(); });
    }
    markRows();
    if (!auto && !pc()) $('st').focus({ preventScroll: true });
  }
  function unselect() {
    root.classList.remove('is-confirm');
    if (!pc()) { sel = null; free = false; root.classList.remove('has-sel'); sheet.hidden = true; }
    q.focus({ preventScroll: true });
    markRows();
  }
  const markRows = () => root.querySelectorAll('[data-g]').forEach((b) => b.toggleAttribute('data-on', !!sel && !free && b.dataset.grp === '1' && rows1[Number(b.dataset.g)] === sel));
  function pickFree() {
    const p = lastView || (rows1[0] && [rows1[0].place.lat, rows1[0].place.lng]) || (rows2[0] && [rows2[0].place.lat, rows2[0].place.lng]) || SEOUL;
    select({ title: tt('지도에서 고른 곳', 'Picked on the map'), sub: '', addr: '', free: true, place: { lat: p[0], lng: p[1], name: tt('지도에서 고른 곳', 'Picked on the map') } });
  }

  // ------------------------------------------------------------ 결과
  function rowHTML(r, i, grp, s) {
    const sub = grp === 1 ? esc(r.sub) : (r.subRaw ? hl(r.subRaw, s, esc) : esc(r.sub));
    const lead = grp === 1 ? `<span class="pp-ico">${ICO('pin', 20)}</span><span class="pp-no num">${i + 1}</span>` : `<span class="pp-ico pp-ico-a">${ICO('pin', 20)}</span>`;
    return `<li><button type="button" class="pp-row${grp === 2 ? ' pp-row-a' : ''}" data-g="${i}" data-grp="${grp}">${lead}<span class="pp-t">${hl(r.title, s, esc)}</span>${sub ? `<span class="pp-s">${sub}</span>` : ''}</button></li>`;
  }
  function draw(waiting, failed = false) {
    const s = query;
    g1.innerHTML = rows1.map((r, i) => rowHTML(r, i, 1, s)).join('');
    g1.hidden = !rows1.length;
    g2.innerHTML = rows2.map((r, i) => rowHTML(r, i, 2, s)).join('') + `<li><button type="button" class="pp-row pp-free" data-free><span class="pp-ico pp-ico-m">${ICO('map', 20)}</span><span class="pp-t">${esc(tt('지도에서 직접 고르기', 'Pick on the map'))}</span>${ICO('chev', 18)}</button></li>`;
    h2.hidden = !rows2.length;
    h2.textContent = tt(`주소에 "${s}"이 들어간 곳`, `Address contains "${s}"`);
    const n = rows1.length + rows2.length;
    empty.textContent = n ? tt(`${n}곳을 찾았어요`, `${n} found`) : waiting ? tt('전국에서 찾고 있어요', 'Searching nationwide') : failed ? FAIL_MSG(tt) : tt('찾는 곳이 없어요. 역, 동네, 장소 이름이나 주소로 찾아보세요.', 'Nothing found. Try a station, area, place or address.');
    empty.classList.toggle('sr-only', n > 0);
    markRows();
    if (pc() && !waiting && rows1.length && (!sel || free || !rows1.includes(sel))) select(rows1[0], { auto: true });
    else if (pc() && map) { drawMarkers(); }
  }
  async function onInput() {
    const s = q.value.trim();
    const my = ++seq;
    q.parentElement.classList.toggle('is-on', !!s);
    $('clear').hidden = !s;
    if (!s) {
      geo.cancel(); query = ''; resEl.hidden = true; quickEl.hidden = false;
      rows1 = []; rows2 = [];
      if (pc() && sel && !free) { sel = null; sheet.hidden = true; root.classList.remove('has-sel'); if (layer) layer.clearLayers(); }
      return;
    }
    query = s;
    const near = await local(s.replace(/역$/, ''));
    if (my !== seq || isGone()) return;
    quickEl.hidden = true; resEl.hidden = false;
    rows1 = near; rows2 = [];
    draw(true);
    geo.search(s, (found, { failed } = {}) => {
      if (my !== seq || isGone()) return;
      const more = dedupe(found, near.map((r) => r.place));
      const key = norm(s);
      rows1 = [...near];
      rows2 = [];
      for (const x of more) {
        const place = { lat: x.lat, lng: x.lng, name: x.name };
        const addr = x.addr && x.addr !== x.name ? x.addr : '';
        if (norm(x.name).includes(key) || norm(x.name).includes(key.replace(/역$/, ''))) rows1.push({ title: x.name, sub: regionOf(addr), addr, place });
        else rows2.push({ title: x.name, sub: addrPart(addr, s), subRaw: addrPart(addr, s), addr, place });
      }
      rows1 = rows1.slice(0, 9); rows2 = rows2.slice(0, 8);
      draw(false, failed);
    });
  }

  // ------------------------------------------------------------ 이벤트
  q.addEventListener('input', onInput);
  q.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); const r = rows1[0] || rows2[0]; if (r) select(r); } });
  $('clear').addEventListener('click', () => { q.value = ''; onInput(); q.focus(); });
  root.addEventListener('click', (e) => {
    const g = e.target.closest('[data-g]');
    if (g) { const r = (g.dataset.grp === '2' ? rows2 : rows1)[Number(g.dataset.g)]; if (r) select(r); return; }
    if (e.target.closest('[data-free]')) { pickFree(); return; }
    const t = e.target.closest('[data-q]');
    if (t) { const r = quickTop[Number(t.dataset.q)]; if (r) r.run(); return; }
    const p = e.target.closest('[data-p]');
    if (p) { const r = quick[Number(p.dataset.p)]; if (r) select(r); }
  });
  $('go').addEventListener('click', () => { if (sel) onConfirm(sel); });
  $('again').addEventListener('click', unselect);
  $('mback').addEventListener('click', unselect);
  const onMq = () => { if (!pc()) { root.classList.toggle('is-confirm', !!sel); } else { root.classList.remove('is-confirm'); } if (map) { map.invalidateSize(); drawMarkers(); } };
  const mql = matchMedia(MQ_PC);
  mql.addEventListener('change', onMq);
  if (pc()) requestAnimationFrame(() => { if (!isGone()) ensureMap(); });
  return {
    msg: (t) => { $('msg').textContent = t; },
    dispose() { geo.cancel(); mql.removeEventListener('change', onMq); if (map) { map.remove(); map = null; } },
  };
}
