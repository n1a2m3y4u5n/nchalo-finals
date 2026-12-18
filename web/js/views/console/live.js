// 실시간 현황 (확인 29 · B안). /api/places?scale=area_night, /api/realtime/{code}, /api/external/weather|subway, /api/trash-hotspots
// 왼쪽: 거점 10곳을 같은 잣대(예상 인원)로 세운 가로 막대. 거점을 누르면 오른쪽에 그 거점의 시간대별 예상 인원,
// 야간 쓰레기 위험 지점, 막차, 날씨. 키가 없는 값은 추정해서 채우지 않고 없다고 적는다.
import { esc, num, isNum, hm, L, skel, emptyHTML, errorHTML, viewHead, levelName } from './shared.js';
import { AREA_DEFAULTS, settle, getPlaces, getRealtime, getWeather, getSubway, getTrash } from './data.js';
import { hbarsHTML, niceAxis, hourBarsHTML } from './cx-charts.js';

const FLAGS = [['rain', '비'], ['snow', '눈'], ['cold', '영하'], ['severe_cold', '한파'], ['wind', '강풍']];
const trashWhere = (why) => {
  const s = String((why || [])[0] || '');
  const m = /\((\S+역(?:\s?\d+번)?)/.exec(s);
  return m ? `${m[1]} 근처` : (s.replace(/\s*\(.*$/, '') || '위치 근사');
};

export async function mount(el, ctx) {
  const def = AREA_DEFAULTS[ctx.area] || AREA_DEFAULTS.jamsil;
  let alive = true;
  let seq = 0;
  el.innerHTML = `
    ${viewHead('실시간 현황', '')}
    <div class="c29-live">
      <div class="c29-live-l"><div data-role="list">${skel(320)}</div><p class="c29-note" data-role="foot"></p></div>
      <aside class="c29-live-r" aria-label="거점 상세" aria-live="polite" data-role="detail">${skel(260)}</aside>
    </div>`;
  const $ = (s) => el.querySelector(s);
  const setAnswer = (t) => { const a = $('[data-role="answer"]'); if (a) { a.className = 'c29-sub'; a.textContent = t; } };

  const R = await settle({ pl: getPlaces(ctx.area, 'area_night'), w: getWeather(ctx.area), s: getSubway(def.station), t: getTrash(ctx.area) });
  if (!el.isConnected) return () => {};
  Object.values(R).forEach((env) => ctx.note(env));

  const ppl = (p) => (isNum(p.congestion.people_est) ? p.congestion.people_est : -1);
  const places = (Array.isArray(R.pl.data) ? R.pl.data : []).filter((p) => p.congestion).sort((a, b) => ppl(b) - ppl(a) || (b.congestion.index || 0) - (a.congestion.index || 0));
  const w = R.w.data;
  const wOk = w && !w.fallback && (w.hours || []).length;
  const tt = (R.s.data && R.s.data.timetable) || {};
  const trash = (Array.isArray(R.t.data) ? R.t.data : []).filter((t) => isNum(t.risk)).sort((a, b) => b.risk - a.risk);

  if (!places.length) {
    $('[data-role="list"]').innerHTML = R.pl.error ? errorHTML(R.pl.error, { retry: false }) : emptyHTML('이 지역 거점이 없어요.');
    $('[data-role="detail"]').innerHTML = '';
    setAnswer('거점 혼잡을 불러오지 못했어요.');
    return () => { alive = false; };
  }
  setAnswer(`거점 ${num(places.length)}곳을 같은 잣대(예상 인원)로 세웠어요. 오른쪽 글자는 장소마다 평소 최고와 견준 붐빔 단계예요.`);

  const axis = niceAxis(Math.max(...places.map(ppl), 1));
  let selected = places[0].code;
  const at = places.map((p) => p.congestion.t || p.congestion.time).find(Boolean);
  const anyForecast = places.some((p) => p.congestion.simulated);
  const pos = '<span class="c29-pos-r">오른쪽</span><span class="c29-pos-b">아래</span>';
  $('[data-role="foot"]').innerHTML = `${anyForecast ? `목록과 ${pos} 상세는 예측 모델 값(평일 시간대 프로필)` : '목록은 실측 값'}${at ? ` · ${esc(hm(at))} 기준` : ''} · 실시간 인구가 있으면 상세 머리 아래에 따로 적어요.`;

  function drawList() {
    $('[data-role="list"]').innerHTML = hbarsHTML(places.map((p) => ({ id: p.code, label: p.name, value: Math.max(0, ppl(p)), text: isNum(p.congestion.people_est) ? `${num(p.congestion.people_est)}명` : '—', note: levelName(p.congestion.level || ''), on: p.code === selected })),
      { max: axis.max, ticks: axis.ticks, label: '거점별 예상 인원', selectable: true });
  }
  drawList();
  $('[data-role="list"]').addEventListener('click', (e) => {
    const b = e.target.closest('[data-pick]');
    if (!b) return;
    selected = b.dataset.pick;
    drawList();
    drawDetail();
    const nb = $(`[data-pick="${CSS.escape(selected)}"]`);
    if (nb) nb.focus({ preventScroll: true });
  });

  // 오른쪽 열 중 거점과 상관없는 부분(쓰레기, 막차, 날씨)은 한 번만 만든다
  const flags = wOk ? FLAGS.filter(([k]) => (w.flags || {})[k]).map(([, ko]) => ko) : [];
  const side = `
    <div class="c29-blk"><h4>야간 쓰레기 위험 지점</h4>${trash.length
      ? `<ul class="c29-kv">${trash.slice(0, 4).map((t) => `<li><span>${esc(trashWhere(t.why))}</span><span>위험 지수 ${esc(num(t.risk, 2))}</span></li>`).join('')}</ul><p class="c29-note">휴지통 거리·주점 밀도·야간 유동인구로 계산한 상대값이에요.</p>`
      : `<p class="c29-p">표시할 지점이 없어요.</p>`}</div>
    <div class="c29-blk"><h4>${esc(def.station)}역 막차</h4>${tt.last_train
      ? `<p class="c29-p"><b class="num">${esc(tt.last_train)}</b> (평일)${tt.last_train_weekend ? ` · 주말 ${esc(tt.last_train_weekend)}` : ''}${(tt.lines || []).length ? ` · ${esc(tt.lines.join('·'))}호선` : ''}</p>` : `<p class="c29-p">막차 시각을 불러오지 못했어요.</p>`}</div>
    <div class="c29-blk"><h4>날씨</h4>${wOk
      ? `<p class="c29-p">${w.now && isNum(w.now.tmp) ? `<b class="num">${esc(num(w.now.tmp, 1))}℃</b> · 체감 ${esc(num(w.now.feels, 1))}℃` : ''}${flags.length ? ` · ${esc(flags.join('·'))} 예보` : ' · 특이 기상 없음'}</p>`
      : `<p class="c29-p">기상청 예보 키가 없어 받지 않았어요. 추정해서 채우지 않아요.</p>`}</div>`;

  async function drawDetail() {
    const my = ++seq;
    const p = places.find((x) => x.code === selected);
    const box = $('[data-role="detail"]');
    const lvl = levelName(p.congestion.level || '');
    box.innerHTML = `<h3>${esc(p.name)}</h3>
      <p class="c29-nowline" data-role="nowline">지금 <b>${esc(lvl)}</b>${isNum(p.congestion.people_est) ? ` · 약 <b class="num">${esc(num(p.congestion.people_est))}명</b>` : ''}</p>
      <div class="c29-blk" data-role="fc"><h4>시간대별 예상 인원</h4>${skel(110)}</div>
      ${side}`;
    // 머리 숫자·막대는 거점 목록과 같은 예측 모델 값(source=model), 실시간 인구는 따로 한 줄로만 보여 준다
    let model = null;
    let live = null;
    [model, live] = await Promise.all([getRealtime(selected, 'area_night', 'model').catch(() => null), getRealtime(selected, 'area_night').catch(() => null)]);
    if (my !== seq || !alive || !el.isConnected) return;
    if (live) ctx.note(live);
    const mid = (lo, hi) => (isNum(lo) && isNum(hi) ? (lo + hi) / 2 : null);
    const fcBox = box.querySelector('[data-role="fc"]');
    if (!fcBox) return;
    const ld = (live && live.data) || {};
    const pop = ld.population || {};
    const liveNow = ld.simulated === false ? (mid(pop.min, pop.max) ?? (isNum(pop.estimate) ? pop.estimate : null)) : null; // 실시간 인구는 구간이라 가운데값
    if (liveNow !== null) {
      const at = (ld.congestion && (ld.congestion.time || ld.congestion.t)) || '';
      box.querySelector('[data-role="nowline"]').insertAdjacentHTML('afterend',
        `<p class="c29-livepop">서울시 실시간 인구 약 <b class="num">${esc(num(Math.round(liveNow / 100) * 100))}명</b> · ${esc(p.category ? `${p.category} 전체` : '구역 전체')} 기준${at ? ` · ${esc(hm(at))}` : ''}</p>`);
    }
    const md = (model && model.data) || {};
    const now = p.congestion.people_est;
    const fc = (Array.isArray(md.forecast) ? md.forecast : []).map((f) => ({ time: f.time, v: isNum(f.people_est) ? f.people_est : mid(f.people_min, f.people_max) })).filter((f) => isNum(f.v)).slice(0, 6);
    if (!fc.length || !isNum(now)) { fcBox.innerHTML = '<h4>시간대별 예상 인원</h4><p class="c29-p">시간대별 예측을 불러오지 못했어요.</p>'; return; }
    const rows = [{ label: '지금', value: now, on: true }, ...fc.map((f) => ({ label: `${Number(hm(f.time).slice(0, 2))}시`, value: f.v }))];
    fcBox.innerHTML = `<h4>시간대별 예상 인원</h4><p class="c29-blue">지금 ${esc(num(now))}명</p>${hourBarsHTML(rows, { label: `${p.name} 시간대별 예상 인원` })}`;
  }
  drawDetail();
  return () => { alive = false; };
}
