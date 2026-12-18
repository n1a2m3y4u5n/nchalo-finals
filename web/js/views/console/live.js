// 실시간 현황. /api/places, /api/realtime/{code}, /api/external/weather|subway|crowd, /api/trash-hotspots
// KPI row (busy places, temperature, last train, litter hotspots) → one primary card (places list + the selected
// place's detail) → folds for weather, trains, tourism crowd forecast and the litter map.
import { esc, num, pct, isNum, hm, md, L, src, srcs, viaChip, table, twin, skel, skelKpis, emptyHTML, errorHTML, loader, congPill, levelName, LEVEL_TIER, makeMap, fitTo, kpi, kpis, viewHead, fold, folds } from './shared.js';
import { rgba } from '../../charts.js';
import { AREA_DEFAULTS, settle, getPlaces, getRealtime, getWeather, getSubway, getCrowd, getTrash } from './data.js';

const SKY = { 1: ['맑음', 'Clear'], 3: ['구름 많음', 'Cloudy'], 4: ['흐림', 'Overcast'] };
const PTY = { 0: ['', ''], 1: ['비', 'Rain'], 2: ['비/눈', 'Rain/snow'], 3: ['눈', 'Snow'], 4: ['소나기', 'Shower'], 5: ['빗방울', 'Drizzle'], 6: ['빗방울·눈날림', 'Drizzle/flurries'], 7: ['눈날림', 'Flurries'] };
const FLAGS = [['rain', '비', 'rain'], ['snow', '눈', 'snow'], ['cold', '영하', 'below zero'], ['severe_cold', '한파', 'cold wave'], ['wind', '강풍', 'strong wind']];
const STATION_EN = { 종합운동장: 'Sports Complex', 월드컵경기장: 'World Cup Stadium', 여의나루: 'Yeouinaru' };

export async function mount(el, ctx) {
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  const stName = L(`${def.station}역`, `${STATION_EN[def.station] || def.station} station`);
  let map = null;
  let selected = null;

  el.innerHTML = `
    ${viewHead(L('실시간 현황', 'Live status'))}
    <div data-role="kpis">${skelKpis(4)}</div>
    <section class="cx-card" aria-labelledby="lv-pl-h">
      <div class="cx-card-head"><div><h3 id="lv-pl-h">${esc(L('거점 혼잡', 'Crowding by place'))}</h3>
        <p class="cx-take">${esc(L('예상 인원이 많은 순이에요. 거점을 고르면 시간대별 예측이 나와요.', 'Sorted by estimated people. Pick a place to see its hourly forecast.'))}</p></div><span data-role="pl-src"></span></div>
      <div class="cx-split list-first">
        <ul class="cx-rank" data-role="places" aria-label="${esc(L('거점 목록', 'Places'))}">${skel(300)}</ul>
        <div aria-live="polite">
          <h4 class="cx-name" data-role="rt-h">${esc(L('거점 상세', 'Place detail'))}</h4>
          <div style="margin-top:4px" data-role="rt-src"></div>
          <div style="margin-top:12px" data-role="rt">${skel(260)}</div>
        </div>
      </div>
    </section>
    <div data-role="folds">${folds([
      fold({ title: L('날씨 (기상청 단기예보)', 'Weather (KMA short-range forecast)'), subRole: 'w-sub', body: '<div data-role="w-src"></div><div data-role="w"></div>' }),
      fold({ title: L(`${stName} 열차`, `Trains at ${stName}`), subRole: 's-sub', body: '<div data-role="s-src"></div><div data-role="s"></div>' }),
      fold({ title: L('관광지 집중률 예측 (한국관광공사)', 'Tourist-spot crowd forecast (KTO)'), subRole: 'c-sub', body: '<div data-role="c-src"></div><div data-role="c"></div>' }),
      fold({ title: L('야간 쓰레기 위험 지점', 'Night litter hotspots'), subRole: 't-sub', role: 'trash', body: `
        <div data-role="t-src"></div>
        <p class="cx-note">${esc(L('원 크기·진하기 = 위험 지수(0~1, 상대값). 야간 유동인구, 음식·주점 밀도, 가까운 휴지통 거리로 계산한 휴리스틱이에요.', 'Circle size and shade = risk index (0–1, relative): a heuristic from night footfall, food and bar density and distance to the nearest bin.'))}</p>
        <div class="cx-split"><div class="cx-map short" data-role="t-map"></div><div data-role="t-list"></div></div>` }),
    ])}</div>`;
  const $ = (s) => el.querySelector(s);
  const setSub = (role, html) => { const n = $(`[data-role="${role}"]`); if (n) n.innerHTML = html; };

  // ------------------------------------------------------------ places + realtime
  const rtLoad = loader($('[data-role="rt"]'), { h: 260 });
  function rtHTML(r, env) {
    const c = r.congestion || {};
    const pop = r.population || {};
    const fc = Array.isArray(r.forecast) ? r.forecast.slice(0, 12) : [];
    const live = r.simulated === false;
    const asked = places.find((p) => p.code === selected);
    const swapped = asked && r.code && r.code !== asked.code; // a saved file for another place stood in
    $('[data-role="rt-h"]').textContent = asked ? L(asked.name, asked.name_en || asked.name) : (L(r.name, r.name_en || r.name) || r.code || L('거점 상세', 'Place detail'));
    $('[data-role="rt-src"]').innerHTML = srcs(live ? src('real', ['OA-21285'], r.attribution || '') : src('model', ['congestion-profile-v1'], r.fallback_reason || L('실시간 키 없음: 혼잡 예측값', 'No live key: forecast values')), viaChip(env));
    const range = isNum(pop.min) && isNum(pop.max) ? `${num(pop.min)}~${num(pop.max)}${L('명', '')}` : isNum(pop.estimate) ? L(`약 ${num(pop.estimate)}명`, `about ${num(pop.estimate)}`) : '—';
    const mx = Math.max(1, ...fc.map((f) => f.people_max ?? f.people_est ?? 0));
    const t = r.transit && r.transit.subway;
    const w = r.weather;
    return `
      <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px">
        <span class="cx-big">${esc(range)}</span>${congPill(c.level)}
        ${c.time ? `<span class="small muted">${esc(hm(c.time))} ${esc(L('기준', ''))}</span>` : ''}
      </div>
      ${c.message ? `<p style="margin-top:8px;color:var(--cx-sub)">${esc(c.message)}</p>` : ''}
      ${fc.length ? `<p class="small muted" style="margin:16px 0 6px">${esc(L(`앞으로 ${fc.length}시간 예측 인원 (막대 높이 = 인원, 아래 = 혼잡 단계)`, `Forecast people, next ${fc.length} hours (bar height = people, below = level)`))}</p>
        <div class="cx-fc" style="--n:${fc.length}" role="list" aria-label="${esc(L('시간대별 혼잡 예측', 'Hourly crowding forecast'))}">${fc.map((f) => {
          const v = f.people_max ?? f.people_est;
          const lv = f.level || '';
          const tip = `${hm(f.time)} ${levelName(lv)}\n${isNum(f.people_min) ? `${num(f.people_min)}~${num(f.people_max)}${L('명', '')}` : isNum(v) ? L(`약 ${num(v)}명`, `about ${num(v)}`) : ''}`;
          return `<div role="listitem" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip.replace('\n', ', '))}"><span class="b lv-${LEVEL_TIER[lv] || 2}" style="height:${Math.max(4, ((v || 0) / mx) * 64).toFixed(0)}px"></span><span>${esc(hm(f.time).slice(0, 2))}</span><span aria-hidden="true">${esc(L(lv.replace('약간 ', '').slice(0, 2), (levelName(lv) || '').slice(0, 4)))}</span></div>`;
        }).join('')}</div>` : ''}
      <dl class="cx-dl" style="margin-top:16px">
        ${isNum(pop.resident_rate) ? `<dt>${esc(L('상주 / 비상주', 'Resident / visitor'))}</dt><dd class="num">${num(pop.resident_rate, 1)}% / ${num(pop.non_resident_rate, 1)}%</dd>` : ''}
        ${t && t['30min'] ? `<dt>${esc(L('지하철 30분 승하차', 'Subway, last 30 min'))}</dt><dd class="num">${esc(L('승차', 'On'))} ${num(t['30min'].board && t['30min'].board.min)}~${num(t['30min'].board && t['30min'].board.max)} · ${esc(L('하차', 'off'))} ${num(t['30min'].alight && t['30min'].alight.min)}~${num(t['30min'].alight && t['30min'].alight.max)} (${num(t.stations)}${esc(L('개 역', ' stations'))})</dd>` : ''}
        ${r.road ? `<dt>${esc(L('도로', 'Roads'))}</dt><dd>${esc(r.road.level || '')}${isNum(r.road.speed_kmh) ? ` · ${num(r.road.speed_kmh)}km/h` : ''}</dd>` : ''}
        ${w && isNum(w.temp_c) ? `<dt>${esc(L('날씨', 'Weather'))}</dt><dd>${num(w.temp_c, 1)}℃${w.precip_message ? ` · ${esc(w.precip_message)}` : ''}${w.air && w.air.level ? ` · ${esc(L('대기', 'air'))} ${esc(w.air.level)}` : ''}</dd>` : ''}
        ${Array.isArray(r.events) && r.events.length ? `<dt>${esc(L('예정 행사', 'Upcoming events'))}</dt><dd>${r.events.slice(0, 3).map((e) => `${esc(e.name)}`).join('<br>')}</dd>` : ''}
      </dl>
      ${!live ? `<p class="cx-note" style="margin-top:12px">${esc(r.fallback_reason || L('실시간 키가 없어 혼잡 예측 모델 값을 보여 줘요.', 'No live key, so these are forecast-model values.'))}</p>` : ''}
      ${r.note ? `<p class="cx-note">${esc(r.note)}</p>` : ''}
      ${swapped ? `<p class="cx-note">${esc(L(`이 거점의 저장된 실시간 값이 없어 ${r.name || r.code} 값을 대신 보여 줘요.`, `No saved live values for this place, so ${r.name_en || r.name || r.code} stands in.`))}</p>` : ''}`;
  }
  function pick(code) {
    selected = code;
    el.querySelectorAll('[data-place]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.place === code)));
    rtLoad.run(() => getRealtime(code, 'area_night'), (env) => { ctx.note(env); return rtHTML(env.data || {}, env); });
  }

  const R = await settle({ pl: getPlaces(ctx.area, 'area_night'), w: getWeather(ctx.area), s: getSubway(def.station), c: getCrowd(ctx.area), t: getTrash(ctx.area) });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note(env));

  // 지수는 '같은 지역 그날 밤 최대 예상 인원' 대비 비율(scale=area_night, #550)이라 예상 인원 순서와 같다. 동률은 지수 순(#538)
  const ppl = (p) => (isNum(p.congestion.people_est) ? p.congestion.people_est : -1);
  const places = (Array.isArray(R.pl.data) ? R.pl.data : []).filter((p) => p.congestion).sort((a, b) => ppl(b) - ppl(a) || (b.congestion.index || 0) - (a.congestion.index || 0));
  const busy = places.filter((p) => ['붐빔', '약간 붐빔'].includes(p.congestion.level));
  const anyLive = places.some((p) => p.congestion.simulated === false);
  const plEv = (anyLive ? src('real', ['OA-21285']) : '') + src('model', ['congestion-profile-v1'], L('키가 없을 때 쓰는 혼잡 예측', 'Crowding forecast used without a live key')) + viaChip(R.pl);
  $('[data-role="pl-src"]').innerHTML = srcs(plEv);
  if (!places.length) {
    $('[data-role="places"]').innerHTML = R.pl.error ? `<li>${errorHTML(R.pl.error, { retry: false })}</li>` : `<li>${emptyHTML(L('이 지역 거점이 없어요.', 'No places in this area.'))}</li>`;
    $('[data-role="rt"]').innerHTML = '';
    $('[data-role="answer"]').textContent = L('거점 혼잡을 불러오지 못했어요.', 'Could not load crowding.');
  } else {
    $('[data-role="places"]').innerHTML = places.map((p) => `<li><button type="button" data-place="${esc(p.code)}" aria-pressed="false">
      <span class="nm">${esc(L(p.name, p.name_en || p.name))} <small>${esc(p.category && !String(p.name).endsWith(p.category) ? p.category : '')}</small></span><span>${congPill(p.congestion.level)}</span>
      <span class="ln num">${isNum(p.congestion.people_est) ? L(`약 ${num(p.congestion.people_est)}명`, `about ${num(p.congestion.people_est)}`) : ''}${isNum(p.congestion.index) ? ` · ${L('지수', 'index')} ${num(p.congestion.index * 100)}` : ''}${p.congestion.simulated ? ` · ${L('예측', 'forecast')}` : ''}</span>
</button></li>`).join('');
    $('[data-role="places"]').addEventListener('click', (e) => { const b = e.target.closest('[data-place]'); if (b) pick(b.dataset.place); });
    $('[data-role="answer"]').innerHTML = L(
      `${esc(ctx.areaName)} 거점 ${num(places.length)}곳 중 <strong>${num(busy.length)}곳</strong>이 붐비거나 약간 붐벼요${busy[0] ? `(사람이 가장 많은 곳: ${esc(busy[0].name)})` : ''}. 붐빔 단계는 오늘 밤 이 지역에서 가장 붐비는 거점·시각의 예상 인원과 견준 값이에요.${places.some((p) => p.congestion.simulated) ? ' 실시간 키가 없는 거점은 혼잡 예측 모델 값이에요.' : ''}`,
      `<strong>${num(busy.length)} of ${num(places.length)}</strong> places in ${esc(ctx.areaName)} are busy or crowded${busy[0] ? ` (most people: ${esc(busy[0].name_en || busy[0].name)})` : ''}. Levels compare each place with the busiest place and hour in this area tonight.${places.some((p) => p.congestion.simulated) ? ' Places without a live key show forecast-model values.' : ''}`);
    pick(places[0].code);
  }

  // ------------------------------------------------------------ weather
  const w = R.w.data;
  const wOk = w && !w.fallback && (w.hours || []).length;
  const wEv = (w && !w.fallback ? src('real', ['공공데이터포털 15084084']) : src('missing', ['DATA_GO_KR_KEY'], L('키 없음: 추정하지 않아요', 'No key: not estimated'))) + viaChip(R.w);
  const flags = wOk ? FLAGS.filter(([k]) => (w.flags || {})[k]).map(([, ko, en]) => L(ko, en)) : [];
  $('[data-role="w-src"]').innerHTML = srcs(wEv);
  (function weather() {
    const box = $('[data-role="w"]');
    if (!w) { box.innerHTML = R.w.error ? errorHTML(R.w.error, { retry: false }) : emptyHTML(L('날씨 자료가 없어요.', 'No weather data.')); setSub('w-sub', esc(L('자료 없음', 'No data'))); return; }
    if (!wOk) { box.innerHTML = `<p class="cx-note">${esc(w.fallback_message || '')} ${esc(w.note || L('예보를 받지 못했어요.', 'No forecast received.'))}</p>`; setSub('w-sub', esc(L('키가 없어 예보를 받지 않았어요', 'No key, so no forecast'))); return; }
    setSub('w-sub', esc(`${w.now ? `${num(w.now.tmp, 1)}℃ · ` : ''}${flags.length ? L(`${flags.join('·')} 예보`, `${flags.join(', ')} expected`) : L('특이 기상 없음', 'Nothing unusual')}${w.indoor_recommended ? L(' · 실내 위주 패키지 권장', ' · indoor packages suggested') : ''}`));
    box.innerHTML = `
      ${w.now ? `<p><span class="cx-big">${num(w.now.tmp, 1)}℃</span> <span class="muted">${esc(L('체감', 'feels'))} ${num(w.now.feels, 1)}℃ · ${esc(hm(w.now.t))} ${esc(L('관측', 'observed'))}</span></p>` : ''}
      ${table([{ key: 't', label: L('시각', 'Time'), fmt: (v) => esc(hm(v)) }, { key: 'tmp', label: L('기온', 'Temp'), num: true, fmt: (v) => `${num(v)}℃` }, { key: 'pop', label: L('강수확률', 'Rain chance'), num: true, fmt: (v) => `${num(v)}%` },
        { key: 'pty', label: L('강수', 'Precip.'), fmt: (v, r) => esc((PTY[v] && PTY[v][0] ? L(...PTY[v]) : SKY[r.sky] ? L(...SKY[r.sky]) : '—')) }, { key: 'wsd', label: L('바람', 'Wind'), num: true, fmt: (v) => `${num(v, 1)}m/s` }], w.hours, { label: L('시간별 예보', 'Hourly forecast') })}
      ${(w.reasons || []).length ? `<p class="cx-note">${esc(w.reasons.join(' · '))}</p>` : ''}`;
  }());

  // ------------------------------------------------------------ subway
  const s = R.s.data;
  const tt = (s && s.timetable) || {};
  const trains = s && Array.isArray(s.trains) ? s.trains : [];
  $('[data-role="s-src"]').innerHTML = srcs(s && !s.fallback ? src('real', ['서울 지하철 실시간 도착정보']) : src('real', ['transit.json'], L('시간표 기반 막차 시각', 'Last trains from the timetable')), viaChip(R.s));
  (function subway() {
    const box = $('[data-role="s"]');
    if (!s) { box.innerHTML = R.s.error ? errorHTML(R.s.error, { retry: false }) : emptyHTML(L('열차 정보가 없어요.', 'No train data.')); setSub('s-sub', esc(L('자료 없음', 'No data'))); return; }
    setSub('s-sub', esc(`${tt.last_train ? L(`막차 ${tt.last_train} (평일)`, `Last train ${tt.last_train} (weekdays)`) : ''}${trains.length ? L(` · 실시간 도착 ${trains.length}건`, ` · ${trains.length} live arrivals`) : L(' · 실시간 도착정보 없음', ' · no live arrivals')}`));
    box.innerHTML = `
      ${trains.length ? `<ul class="cx-list-plain">${trains.slice(0, 5).map((t) => `<li><b>${esc(t.line || '')}</b> ${esc(t.destination || '')}${esc(L('행', ''))} <span class="muted">· ${esc(t.message || '')}${isNum(t.seconds) ? ` (${num(Math.round(t.seconds / 60))}${esc(L('분', ' min'))})` : ''}${t.is_last_train ? ` · ${esc(L('막차', 'last train'))}` : ''}</span></li>`).join('')}</ul>`
        : `<p class="cx-note">${esc(s.note || L('실시간 도착정보가 없어요.', 'No live arrivals.'))}</p>`}
      ${tt.last_train || (tt.last_trains || []).length ? `<dl class="cx-dl" style="margin-top:12px"><dt>${esc(L('막차 (평일)', 'Last train (weekdays)'))}</dt><dd class="num">${esc(tt.last_train || '—')}${tt.last_train_weekend ? ` · ${esc(L('주말', 'weekends'))} ${esc(tt.last_train_weekend)}` : ''}</dd>
        ${(tt.last_trains || []).length ? `<dt>${esc(L('방향별', 'By direction'))}</dt><dd>${tt.last_trains.map((x) => `${esc(x.to)} ${esc(x.time)}`).join(', ')}</dd>` : ''}</dl>` : ''}`;
  }());

  // ------------------------------------------------------------ tourism crowd
  const c = R.c.data;
  const spots = c && Array.isArray(c.spots) ? c.spots : [];
  $('[data-role="c-src"]').innerHTML = srcs(c && !c.fallback ? src('model', ['한국관광공사 집중률 예측'], c.unit || '') : src('missing', ['DATA_GO_KR_KEY']), viaChip(R.c));
  (function crowd() {
    const box = $('[data-role="c"]');
    if (!c) { box.innerHTML = R.c.error ? errorHTML(R.c.error, { retry: false }) : emptyHTML(L('집중률 자료가 없어요.', 'No crowd forecast.')); setSub('c-sub', esc(L('자료 없음', 'No data'))); return; }
    if (c.fallback || !spots.length) { box.innerHTML = `<p class="cx-note">${esc(c.fallback_message || '')} ${esc(c.note || L('관광지 집중률을 받지 못했어요.', 'No tourist-spot forecast received.'))}</p>`; setSub('c-sub', esc(L('키가 없어 받지 않았어요', 'No key, not fetched'))); return; }
    const top = [...spots].sort((a, b) => ((b.peak && b.peak.rate) || 0) - ((a.peak && a.peak.rate) || 0))[0];
    setSub('c-sub', esc(L(`${spots.length}곳 · 최고 ${top.name} ${num(top.peak && top.peak.rate)}%`, `${spots.length} spots · peak ${top.name} ${num(top.peak && top.peak.rate)}%`)));
    box.innerHTML = `<ul class="cx-rank">${spots.slice(0, 5).map((x) => `<li><div class="row"><span class="nm">${esc(x.name)}</span><span class="v">${num(x.peak && x.peak.rate)}%</span>
      <span class="ln">${esc(L('최고', 'Peak'))} ${esc(md(`${x.peak && x.peak.date}T12:00:00+09:00`))}</span><span class="share" aria-hidden="true"><span style="width:${Math.min(100, (x.peak && x.peak.rate) || 0)}%"></span></span></div></li>`).join('')}</ul>
      ${twin(L('날짜별 표', 'By date'), table([{ key: 'name', label: L('관광지', 'Spot') }, ...((spots[0].days || []).map((d, i) => ({ key: `d${i}`, label: d.date.slice(5), num: true, fmt: (v) => num(v) })))],
        spots.map((x) => ({ name: x.name, ...Object.fromEntries((x.days || []).map((d, i) => [`d${i}`, d.rate])) }))))}`;
  }());

  // ------------------------------------------------------------ trash
  const trash = (Array.isArray(R.t.data) ? R.t.data : []).filter((t) => isNum(t.lat) && isNum(t.risk)).sort((a, b) => b.risk - a.risk);
  const hot = trash.filter((t) => t.risk >= 0.4).length;
  $('[data-role="t-src"]').innerHTML = srcs(src('model', ['trash-hotspot-v1'], L('휴리스틱', 'Heuristic')), src('real', ['OA-15572', L('가로휴지통 위치', 'Street-bin locations')]), viaChip(R.t));
  setSub('t-sub', esc(trash.length ? L(`위험도 0.4 이상 ${num(hot)}곳 · ${num(trash.length)}곳 중`, `${num(hot)} with risk ≥ 0.4 · of ${num(trash.length)}`) : L('자료 없음', 'No data')));
  $('[data-role="t-list"]').innerHTML = trash.length
    ? table([{ key: 'i', label: '#', num: true }, { key: 'why', label: L('이유', 'Why'), fmt: (v) => esc((v || [])[0] || '—') }, { key: 'bin_m', label: L('휴지통', 'Bin'), num: true, fmt: (v) => (isNum(v) ? `${num(v)}m` : '—') }, { key: 'risk', label: L('위험', 'Risk'), num: true, fmt: (v) => num(v, 2) }],
      trash.slice(0, 8).map((t, i) => ({ ...t, i: i + 1 })), { label: L('쓰레기 위험 상위 8곳 표', 'Top 8 litter hotspots') })
    : (R.t.error ? errorHTML(R.t.error, { retry: false }) : emptyHTML(L('위험 지점이 없어요.', 'No hotspots.')));
  // The map lives in a fold: draw it the first time the fold opens, when it has a size.
  const trashFold = el.querySelector('[data-fold="trash"]');
  const drawTrashMap = () => {
    if (map || !trash.length) return;
    makeMap($('[data-role="t-map"]'), { center: [37.511, 127.098], zoom: 13, label: L(`${ctx.areaName} 야간 쓰레기 위험 지도`, `${ctx.areaName} night litter map`) }).then((m) => {
      if (!m || !el.isConnected) { if (m) m.remove(); return; }
      map = m;
      const Lf = window.L;
      const acc = getComputedStyle(el).getPropertyValue('--cx-c1').trim();
      const max = Math.max(...trash.map((t) => t.risk));
      const g = Lf.featureGroup().addTo(map);
      trash.forEach((t, i) => {
        const r = t.risk / (max || 1);
        Lf.circleMarker([t.lat, t.lng], { radius: 3 + r * 9, color: acc, weight: i < 8 ? 2 : 1, opacity: 0.9, fillColor: rgba(acc, 0.12 + r * 0.5), fillOpacity: 1 })
          .bindTooltip(`${i < 8 ? `#${i + 1} ` : ''}${L('위험', 'risk')} ${num(t.risk, 2)} · ${esc((t.why || [])[0] || '')}`).addTo(g);
      });
      fitTo(map, g.getBounds());
    });
  };
  if (!trash.length) $('[data-role="t-map"]').innerHTML = `<div class="fallback">${esc(L('표시할 지점이 없어요.', 'Nothing to show.'))}</div>`;
  else if (trashFold) {
    if (trashFold.open) drawTrashMap();
    trashFold.addEventListener('toggle', () => { if (trashFold.open) drawTrashMap(); });
  }

  // ------------------------------------------------------------ KPI row
  const wNow = wOk && w.now && isNum(w.now.tmp) ? w.now : null;
  $('[data-role="kpis"]').innerHTML = kpis([
    places.length ? kpi({
      label: L('붐비는 거점', 'Busy places'), value: num(busy.length), unit: L(`곳 / ${places.length}`, ` / ${places.length}`), key: busy.length > 0,
      base: busy[0] ? L(`가장 붐비는 곳: ${esc(busy[0].name)}`, `Busiest: ${esc(busy[0].name_en || busy[0].name)}`) : L('붐비거나 약간 붐빔 기준', 'Busy or crowded'), ev: plEv,
    }) : kpi({ label: L('붐비는 거점', 'Busy places'), value: '—', base: L('불러오지 못했어요', 'Not loaded'), ev: viaChip(R.pl) }),
    kpi({
      label: L('지금 기온', 'Temperature now'), value: wNow ? num(wNow.tmp, 1) : '—', unit: wNow ? '℃' : '',
      base: wNow ? esc(`${L('체감', 'Feels')} ${num(wNow.feels, 1)}℃${flags.length ? ` · ${L(`${flags.join('·')} 예보`, `${flags.join(', ')} expected`)}` : ''}`) : esc(L('예보 키가 없어 추정하지 않아요', 'No forecast key, so not estimated')), ev: wEv,
    }),
    kpi({
      label: L(`막차 · ${stName}`, `Last train · ${stName}`), value: esc(tt.last_train || '—'),
      base: esc(`${tt.last_train_weekend ? L(`주말 ${tt.last_train_weekend}`, `Weekends ${tt.last_train_weekend}`) : ''}${(tt.lines || []).length ? ` · ${(tt.lines || []).map((l) => L(`${l}호선`, `Line ${l}`)).join('·')}` : ''}`),
      ev: (s && !s.fallback ? src('real', ['서울 지하철 실시간 도착정보']) : src('real', ['transit.json'], L('시간표 기반', 'From the timetable'))) + viaChip(R.s),
    }),
    kpi({
      label: L('야간 쓰레기 위험 지점', 'Night litter hotspots'), value: trash.length ? num(hot) : '—', unit: trash.length ? L('곳', '') : '',
      base: trash.length ? L(`위험도 0.4 이상 · ${num(trash.length)}곳 중`, `Risk ≥ 0.4 · of ${num(trash.length)}`) : '', ev: src('model', ['trash-hotspot-v1'], L('휴리스틱 지수(0~1, 상대값)', 'Heuristic index (0–1, relative)')) + viaChip(R.t),
    }),
  ]);

  return () => { if (map) { map.remove(); map = null; } };
}
