// 전국 장소·주소 검색(#375): 서버 GET /api/geo/search(카카오 로컬) 결과를 목록 줄로 바꾼다.
// 입력할 때마다 250ms 기다렸다 부르고, 늦게 온 옛 응답은 버린다. 실패·목 모드는 빈 목록(지어내지 않는다).
import { api, MOCK } from './api.js';

const DELAY_MS = 250;

/** 검색기 하나. search(q, onRows): onRows(rows, { failed })는 이 검색어가 아직 최신일 때만 불린다. cancel()로 멈춘다.
 *  failed: 전국 검색을 하지 못함(연결 실패·서버에 검색 키 없음). 빈 결과(정말 없음)와 다르게 안내한다(사용성 시험 N06). */
export function geoSearcher(delay = DELAY_MS) {
  let timer = null;
  let seq = 0;
  const cache = new Map();
  return {
    search(q, onRows) {
      clearTimeout(timer);
      const s = String(q || '').trim().slice(0, 40);
      const my = ++seq;
      if (!s || MOCK) { onRows([]); return; }
      if (cache.has(s)) { onRows(cache.get(s)); return; }
      timer = setTimeout(async () => {
        let rows = [];
        let failed = false;
        try {
          const d = await api.get(`/api/geo/search?q=${encodeURIComponent(s)}`);
          rows = d && Array.isArray(d.items) ? d.items.filter((x) => x && typeof x.lat === 'number' && typeof x.lng === 'number') : [];
          failed = !!(d && d.unavailable);
        } catch (_) { rows = []; failed = true; }
        if (!failed) cache.set(s, rows);   // 실패는 기억하지 않는다: 다시 치면 다시 찾는다
        if (my === seq) onRows(rows, { failed });
      }, delay);
    },
    cancel() { clearTimeout(timer); seq++; },
  };
}

/** 전국 검색을 하지 못했을 때 안내(입력은 그대로 둔다). */
export const FAIL_MSG = (tt) => tt('지금은 전국 장소 검색이 잠시 안 돼요. 역·동네 이름으로 찾거나 지도에서 직접 골라 주세요.', 'Nationwide search is unavailable right now. Try a station or area name, or pick on the map.');

/** 이미 보여 준 줄(역·동네)과 겹치는 장소를 뺀다: 같은 이름이거나 150m 안. */
export function dedupe(rows, shown) {
  const near = (a, b) => Math.abs(a.lat - b.lat) < 0.0014 && Math.abs(a.lng - b.lng) < 0.0017;
  return rows.filter((r) => !shown.some((s) => s && (s.name === r.name || (typeof s.lat === 'number' && near(s, r)))));
}

/**
 * 검색 입력 + 결과 목록을 잇는다(집 고르기·출발지 고르기 공용). 화면 틀(input·결과 상자·빠른 목록)은 부르는 쪽이 그린다.
 * local(s): 먼저 보여 줄 줄(동네·역) [{key, title, sub, place:{lat,lng,name}}]. 그 뒤 전국 검색 결과를 같은 모양으로 붙인다.
 * onPick(row): 줄을 눌렀을 때. 반환 { dispose() }.
 */
export function wirePlaceSearch({ input, results, quick, local, onPick, pin, isGone = () => false, tt, esc }) {
  const geo = geoSearcher();
  const ul = results.querySelector('ul');
  const empty = results.querySelector('[data-role="res-empty"]');
  let rows = [];
  let seq = 0;
  const draw = (all, waiting, failed = false) => {
    rows = all.slice(0, 10);
    ul.innerHTML = rows.map((r, i) => `<li><button type="button" class="onb-hood onb-res" data-res="${i}">${pin}<span class="onb-res-t"><b>${esc(r.title)}</b>${r.sub ? `<span>${esc(r.sub)}</span>` : ''}</span></button></li>`).join('');
    empty.textContent = rows.length ? tt(`${rows.length}곳을 찾았어요`, `${rows.length} found`)
      : waiting ? tt('전국에서 찾고 있어요', 'Searching nationwide') : failed ? FAIL_MSG(tt) : tt('찾는 곳이 없어요. 역, 동, 장소 이름이나 주소로 찾아보세요.', 'Nothing found. Try a station, area, place or address.');
    empty.classList.toggle('sr-only', rows.length > 0);
  };
  const onInput = async () => {
    const s = input.value.trim();
    const my = ++seq;
    if (!s) { geo.cancel(); results.hidden = true; if (quick) quick.hidden = false; input.parentElement.classList.remove('is-on'); return; }
    input.parentElement.classList.add('is-on');
    const near = await local(s.replace(/역$/, ''));
    if (my !== seq || isGone()) return;
    if (quick) quick.hidden = true;
    results.hidden = false;
    draw(near, true);
    geo.search(s, (found, { failed } = {}) => {
      if (my !== seq || isGone()) return;
      const more = dedupe(found, near.map((r) => r.place)).map((x) => ({ key: `g:${x.lat},${x.lng}`, title: x.name, sub: x.addr && x.addr !== x.name ? x.addr : '', place: { lat: x.lat, lng: x.lng, name: x.name } }));
      draw([...near, ...more], false, failed);
    });
  };
  const onClick = (e) => {
    const b = e.target.closest('[data-res]');
    const r = b && rows[Number(b.dataset.res)];
    if (r) onPick(r);
  };
  input.addEventListener('input', onInput);
  results.addEventListener('click', onClick);
  return { dispose() { geo.cancel(); input.removeEventListener('input', onInput); results.removeEventListener('click', onClick); } };
}
