// ④ 러닝·플로깅: course map (/api/run-course), safety figures, drop-point shops, bag photo verify
// (/api/plogging/verify-ai when the server has it, else /api/plogging/verify), and a way into the package.
import { t, tt, getLang } from '../i18n.js';
import { api, MOCK, hasEndpoint } from '../api.js';
import { getState, setState } from '../state.js';
import { esc, won, wonHTML, pct, num, nowKstIso, mins } from '../format.js';
import { tag, errorBlock, skeleton, emptyBlock, ICON, openSheet, closeSheet } from '../ui.js';
import { wave } from '../wave.js';
import { createMap, amenityIcon, stopIcon, fit, spreadOffsets } from '../map.js';

const STARTS = [
  { id: 'jamsil', ko: '잠실역 보관함', en: 'Jamsil Stn. lockers', lat: 37.5133, lng: 127.1001 },
  { id: 'lake', ko: '석촌호수 서호', en: 'Seokchon Lake W', lat: 37.5098, lng: 127.0985 },
  { id: 'saenae', ko: '잠실새내역', en: 'Jamsil Saenae Stn.', lat: 37.5116, lng: 127.0863 },
  { id: 'olympic', ko: '올림픽공원', en: 'Olympic Park', lat: 37.5206, lng: 127.1214 },
];
const DISTANCES = [3, 5, 7];

const list = (v) => (Array.isArray(v) ? v : []);
const count = (v) => (Array.isArray(v) ? v.length : (typeof v === 'number' ? v : null));

export async function render(root) {
  const en = getLang() === 'en';
  const opts = { start: 'jamsil', distance: 5, plogging: true };
  let course = null;
  let layer = null;
  let photo = null;
  let photoUrl = null;
  let seq = 0;

  root.innerHTML = `
    <header class="page-head"><div><h1>${esc(t('run.title'))}</h1><p class="sub">${esc(t('run.sub'))}</p></div></header>
    <div class="run-grid">
      <section class="card run-course" aria-labelledby="course-h">
        <h2 id="course-h" class="sr-only">${esc(t('run.course'))}</h2>
        <div class="run-ctl" role="group" aria-label="${esc(tt('코스 조건', 'Course options'))}">
          <div class="seg" role="radiogroup" aria-label="${esc(t('run.distance'))}">
            ${DISTANCES.map((d) => `<label><input type="radio" name="dist" value="${d}" ${d === opts.distance ? 'checked' : ''}><span class="num">${d}km</span></label>`).join('')}
          </div>
          <div class="run-ctl-row">
            <div class="field">
              <label for="run-start" class="sr-only">${esc(t('run.start'))}</label>
              <select id="run-start" class="input">${STARTS.map((s) => `<option value="${s.id}">${esc(en ? `From ${s.en}` : `${s.ko} 출발`)}</option>`).join('')}</select>
            </div>
            <label class="switch"><input type="checkbox" id="run-plog" checked><span class="sw" aria-hidden="true"></span><span>${esc(tt('플로깅', 'Plog'))}</span></label>
          </div>
        </div>
        <div class="map" data-role="map" aria-describedby="run-map-alt"></div>
        <p class="sr-only" id="run-map-alt">${esc(tt('코스 위 반납 가게는 봉투 반납 가게 목록에 같은 번호로 있어요. 지도는 방향키로 움직이고 +, - 키로 확대해요.', 'Drop shops on the course are listed under Bag drop shops with the same numbers. Use arrow keys to pan and + / - to zoom.'))}</p>
        <div class="map-foot"><ul class="legend">
          <li class="m-run"><span class="sw-line"></span>${esc(tt('코스', 'Course'))}</li>
          <li><span class="sw-dot" aria-hidden="true"></span>${esc(t('run.drop'))}</li>
          <li><span class="amen-sw" aria-hidden="true">${esc(tt('쓰', 'B'))}</span>${esc(t('run.bins'))}</li>
          <li><span class="amen-sw" aria-hidden="true">WC</span>${esc(t('run.toilets'))}</li>
          <li><span class="amen-sw" aria-hidden="true">${esc(tt('물', 'W'))}</span>${esc(t('run.water'))}</li>
        </ul><span data-role="course-meta"></span></div>
        <div data-role="kpis" class="kpi-wrap">${skeleton('fig')}</div>
      </section>
      <div class="run-side">
        <section class="card" aria-labelledby="drop-h">
          <div class="card-head"><h2 id="drop-h">${esc(t('run.drop'))}</h2></div>
          <ol class="drop-list" data-role="drops">${skeleton('list', 3)}</ol>
          <p class="note">${esc(tt('봉투는 가게 앞 밀폐 수거함에 넣고 사진을 올려요. 그 가게에서 바로 쓰는 할인이 나와요.', 'Drop the bag in the sealed bin outside the shop and upload a photo; the discount works right there.'))}</p>
        </section>
        <div class="card folds-card">
          <button type="button" class="row" data-role="verify-open" aria-haspopup="dialog"><span class="row-ico">${ICON.photo}</span><span class="row-text"><span class="row-title">${esc(t('run.verify'))}</span><span class="row-sub">${esc(tt('반납 전에 봉투 사진을 올려요', 'Upload a bag photo before you drop it'))}</span></span>${ICON.chevR}</button>
          <details class="fold"><summary><span class="row-ico">${ICON.shield}</span><span class="row-text"><span class="row-title">${esc(t('run.notes'))}</span><span class="row-sub">${esc(tt('안전과 코스 메모', 'Safety and course notes'))}</span></span>${ICON.chevD}</summary>
            <div class="fold-body" data-role="notes">${skeleton('list', 3)}</div></details>
        </div>
        <section class="card run-cta" aria-labelledby="cta-h">
          <h2 id="cta-h">${esc(tt('달리고 나서 골목 식사까지', 'Run, then dinner in an alley'))}</h2>
          <p>${esc(tt('물품보관함, 반납 보상, 골목 식사, 동승 귀가를 한 번에 계산해요.', 'Lockers, the bag reward, an alley meal and a shared ride home, priced together.'))}</p>
          <button type="button" class="btn btn-primary btn-cta btn-block" data-role="plan">${esc(tt('러닝 패키지 만들기', 'Build running packages'))}</button>
          <div data-role="plan-err"></div>
        </section>
      </div>
    </div>`;

  const $ = (s) => root.querySelector(s);
  const map = createMap($('[data-role="map"]'), { center: [37.5085, 127.1025], zoom: 15, label: t('run.course') });

  let aiVerify = false;
  hasEndpoint('/api/plogging/verify-ai').then((ai) => { aiVerify = !!ai; });

  function drawKpis(c) {
    const items = [
      [t('run.distance'), `${num(c.distance_km, 1)}<span class="u">km</span>`, c.minutes ? tt(`약 ${Math.round(c.minutes)}분`, `about ${Math.round(c.minutes)} min`) : ''],
      [t('run.safety'), `${num(c.safety_score)}<span class="u">/100</span>`, tt('가로등·안심귀갓길 기준', 'lights & safe routes')],
      [t('run.lit'), pct(c.lit_ratio), c.safe_route_ratio != null ? tt(`안심귀갓길 ${pct(c.safe_route_ratio)}`, `safe route ${pct(c.safe_route_ratio)}`) : ''],
      [t('run.bins'), `${num(count(c.bins_near))}<span class="u">${en ? '' : '곳'}</span>`, `${t('run.toilets')} ${num(count(c.toilets))} · ${t('run.water')} ${num(count(c.water))}`],
    ];
    $('[data-role="kpis"]').innerHTML = `<dl class="kpis">${items.map(([l, v, s]) => `<div><dt>${esc(l)}</dt><dd class="num">${v}</dd>${s ? `<dd class="kpi-sub">${esc(s)}</dd>` : ''}</div>`).join('')}</dl>`;
  }

  function drawMap(c) {
    if (!map) return;
    const L = window.L;
    if (layer) layer.remove();
    layer = L.featureGroup().addTo(map);
    const line = list(c.line);
    if (line.length > 1) {
      L.polyline(line, { className: 'leg-halo', weight: 9, opacity: 1, interactive: false }).addTo(layer);
      L.polyline(line, { className: 'leg leg-run', weight: 5 }).addTo(layer);
      L.marker(line[0], { icon: stopIcon('S', 'anchor'), title: tt('출발', 'Start'), alt: tt('출발', 'Start'), interactive: false, keyboard: false }).addTo(layer);
    }
    // only amenities within ~200 m of the course, so the line stays readable
    const near = (pt) => line.some(([la, ln]) => Math.abs(la - pt.lat) < 0.0018 && Math.abs(ln - pt.lng) < 0.0023);
    list(c.bins_near).forEach((p) => L.marker([p.lat, p.lng], { icon: amenityIcon(tt('쓰', 'B'), 'bin'), interactive: false, keyboard: false }).addTo(layer));
    list(c.toilets).filter(near).slice(0, 4).forEach((p) => L.marker([p.lat, p.lng], { icon: amenityIcon('WC'), interactive: false, keyboard: false }).addTo(layer));
    list(c.water).filter(near).slice(0, 4).forEach((p) => L.marker([p.lat, p.lng], { icon: amenityIcon(tt('물', 'W'), 'water'), interactive: false, keyboard: false }).addTo(layer));
    const startPt = line.length ? [{ lat: line[0][0], lng: line[0][1] }] : [];
    const offs = spreadOffsets(startPt.concat(list(c.drop_points))).slice(startPt.length);
    list(c.drop_points).forEach((d, i) => {
      L.marker([d.lat, d.lng], { icon: stopIcon(i + 1, 'alley', offs[i]), title: d.name, alt: d.name })
        .bindPopup(`<h4>${esc(d.name)}</h4><p>${esc(t('run.reward'))} <b>${esc(won(d.reward_won))}</b></p>`).addTo(layer);
    });
    const routeBounds = line.length > 1 ? L.latLngBounds(line) : layer.getBounds();
    fit(map, routeBounds);
  }

  function drawSide(c) {
    const drops = list(c.drop_points);
    const dl = $('[data-role="drops"]');
    if (!drops.length) emptyBlock(dl, tt('이 코스에는 반납 가게가 없어요. 거리나 출발점을 바꿔 보세요.', 'No drop shops on this course. Try another distance or start.'));
    else {
      dl.innerHTML = drops.map((d, i) => `<li><span class="pin" aria-hidden="true">${i + 1}</span>
        <span class="dl-main"><span class="dl-name">${esc(d.name)}</span><span class="dl-sub">${esc([d.alley_name ? tt(`${d.alley_name} 골목`, `${d.alley_name} alley`) : null, d.walk_min != null ? tt(`코스에서 걸어서 ${Math.round(d.walk_min)}분`, `${Math.round(d.walk_min)} min walk from course`) : null].filter(Boolean).join(' · '))}</span></span>
        <span class="reward num">${wonHTML(d.reward_won)}</span></li>`).join('');
    }
    const notes = list(c.notes);
    $('[data-role="notes"]').innerHTML = notes.length
      ? `<ul class="explain">${notes.map((n) => `<li><span>${esc(n)}</span></li>`).join('')}</ul>`
      : `<p class="caption">${esc(tt('코스 메모가 없어요.', 'No notes for this course.'))}</p>`;
    $('[data-role="course-meta"]').innerHTML = `${c.approximate ? tag('approx') : ''}${MOCK && opts.distance !== 5 ? `<span class="caption">${esc(t('run.mockOneCourse'))}</span>` : ''}`;
  }

  async function make() {
    const my = ++seq;
    const s = STARTS.find((x) => x.id === opts.start) || STARTS[0];
    $('[data-role="kpis"]').innerHTML = skeleton('fig');
    try {
      const c = await api.post('/api/run-course', { area: 'jamsil', start: { lat: s.lat, lng: s.lng }, distance_km: opts.distance, plogging: opts.plogging });
      if (my !== seq) return;
      course = c;
      drawKpis(course);
      drawMap(course);
      drawSide(course);
    } catch (err) {
      if (my !== seq) return;
      errorBlock($('[data-role="kpis"]'), err, make);
      $('[data-role="drops"]').innerHTML = '';
    }
  }

  root.querySelectorAll('input[name="dist"]').forEach((r) => r.addEventListener('change', () => { opts.distance = Number(r.value); make(); }));
  $('#run-start').addEventListener('change', (e) => { opts.start = e.target.value; make(); });
  $('#run-plog').addEventListener('change', (e) => { opts.plogging = e.target.checked; make(); });

  // running packages
  $('[data-role="plan"]').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.classList.add('is-busy');
    const s = STARTS.find((x) => x.id === opts.start) || STARTS[0];
    const st = getState();
    const req = {
      area: 'jamsil', mode: 'running', event_id: null, start: `${new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date())}T20:30:00+09:00`,
      duration_min: 180, party_size: (st.form && st.form.party_size) || 2, budget_per_person: (st.form && st.form.budget_per_person) || 40000,
      prefs: [`${opts.distance}km`, ...(opts.plogging ? ['플로깅'] : [])], home: (st.request && st.request.home) || { lat: 37.56, lng: 126.825 },
      gender: st.gender || null, lang: getLang(), start_point: { lat: s.lat, lng: s.lng },
    };
    try {
      const res = await wave(() => api.post('/api/plan', req), 'plan');
      setState({ request: res.request || req, packages: res.packages || [], text: tt(`${s.ko} ${opts.distance}km 플로깅 러닝`, `${s.en} ${opts.distance} km plogging run`) });
      location.hash = '#/packages';
    } catch (err) {
      errorBlock($('[data-role="plan-err"]'), err, () => btn.click());
    } finally {
      btn.disabled = false;
      btn.classList.remove('is-busy');
    }
  });

  // photo verify: its own sheet (the screen keeps one primary action)
  function openVerify() {
    const drops = list(course && course.drop_points);
    const dlg = openSheet({
      title: t('run.verify'),
      sub: t('run.verifySub'),
      body: `<form class="upload" data-role="upload" novalidate>
          <label class="drop-zone" data-role="zone">
            ${ICON.photo}
            <span>${esc(t('run.pick'))}</span>
            <input type="file" accept="image/jpeg,image/png,image/webp" capture="environment" data-role="file">
          </label>
          <div class="preview" data-role="preview" hidden><img alt="" data-role="img"><p class="caption" data-role="fname"></p></div>
          <div class="field-grid two">
            <div class="field"><label for="drop-sel">${esc(t('run.dropAt'))}</label><select id="drop-sel" class="input">${drops.map((d, i) => `<option value="${i}">${i + 1}. ${esc(d.name)}</option>`).join('') || '<option value="">—</option>'}</select></div>
            <div class="field"><label for="bag">${esc(t('run.bag'))}</label><input id="bag" class="input" value="QR-JS-20261213-0042" autocomplete="off" spellcheck="false"></div>
          </div>
          <button type="submit" class="btn btn-primary btn-cta btn-block" data-role="send">${esc(t('run.send'))}</button>
          <div data-role="vresult" aria-live="polite"></div>
          <p class="caption">${esc(tt('1회용 QR 봉투, 하루 1회 보상, 코스 경로·시간이 맞아야 인정돼요. ', 'One-time QR bags, one reward a day, and the route and time must match the course. '))}${esc(aiVerify ? tt('AI 사진 판별과 규칙 검증을 함께 써요. ', 'An AI photo check runs with the rules. ') : tt('규칙으로 판별해요. ', 'Checked by rules. '))}${esc(tt('인증 기록을 손목닥터9988 포인트와 잇는 것을 제안해요(화면 목업).', 'We propose linking verified runs to Sonmok Doctor 9988 points (mock-up).'))}</p>
        </form>`,
      onClose: () => { if (photoUrl) { URL.revokeObjectURL(photoUrl); photoUrl = null; } photo = null; },
    });
    const $$ = (sel) => dlg.querySelector(sel);
    const fileIn = $$('[data-role="file"]');
    fileIn.addEventListener('change', () => {
      photo = fileIn.files && fileIn.files[0] ? fileIn.files[0] : null;
      const pv = $$('[data-role="preview"]');
      if (photoUrl) { URL.revokeObjectURL(photoUrl); photoUrl = null; }
      if (!photo) { pv.hidden = true; return; }
      photoUrl = URL.createObjectURL(photo);
      const img = $$('[data-role="img"]');
      img.src = photoUrl;
      img.alt = tt('고른 봉투 사진', 'Selected bag photo');
      $$('[data-role="fname"]').textContent = `${photo.name} · ${num(Math.round(photo.size / 1024))}KB`;
      pv.hidden = false;
    });
    $$('[data-role="upload"]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const out = $$('[data-role="vresult"]');
      if (!photo) { out.innerHTML = `<div class="state-error" role="alert">${ICON.alert}<div class="msg"><p>${esc(t('run.needPhoto'))}</p></div></div>`; fileIn.focus(); return; }
      const d = drops[Number($$('#drop-sel').value)] || drops[0] || {};
      const meta = {
        lat: d.lat ?? null, lng: d.lng ?? null, ts: nowKstIso(),
        bag_qr: $$('#bag').value.trim(),
        course_id: (course && (course.course_id || course.id)) || `jamsil-${opts.start}-${opts.distance}k`,
      };
      const fd = new FormData();
      fd.append('photo', photo, photo.name || 'bag.jpg');
      fd.append('meta', JSON.stringify(meta));
      const send = $$('[data-role="send"]');
      send.disabled = true;
      send.classList.add('is-busy');
      out.innerHTML = `<div class="verify-result">${skeleton('list', 2)}</div>`;
      try {
        const useAi = await hasEndpoint('/api/plogging/verify-ai', false);
        const r = await wave(() => api.upload(useAi ? '/api/plogging/verify-ai' : '/api/plogging/verify', fd), 'photo');
        const fill = typeof r.fill_ratio === 'number' ? Math.max(0, Math.min(1, r.fill_ratio)) : null;
        const aiNote = useAi ? (r.fallback ? tt('AI 키가 없어 규칙 판별만 했어요.', 'No AI key: rule check only.') : tt('AI 사진 판별과 규칙 검증을 모두 통과해야 인정돼요.', 'Both the AI photo check and the rules must pass.')) : '';
        out.innerHTML = `<div class="verify-result ${r.accepted ? 'ok' : 'hold'}">
          <p class="vr-head"><span class="pill ${r.accepted ? 'pill-good' : 'pill-warn'}">${r.accepted ? ICON.check : ICON.alert}${esc(r.accepted ? t('run.accepted') : t('run.rejected'))}</span>
            ${r.accepted && r.reward_won ? `<b class="vr-reward num">${wonHTML(r.reward_won)}</b><span class="caption">${esc(tt(`${d.name || '반납 가게'}에서 바로 할인`, `off at ${d.name || 'the shop'}`))}</span>` : ''}</p>
          ${fill !== null ? `<div class="meter-block"><p class="caption">${esc(t('run.fill'))} <b class="num">${esc(pct(fill))}</b></p><div class="meter" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(fill * 100)}" aria-label="${esc(t('run.fill'))}"><span style="width:${(fill * 100).toFixed(1)}%"></span></div></div>` : ''}
          ${list(r.reasons).length ? `<ul class="explain">${r.reasons.map((x) => `<li><span>${esc(x)}</span></li>`).join('')}</ul>` : ''}
          <p class="caption">${esc(tt('판별 모델', 'Model'))}: ${esc(r.model || '—')}${aiNote ? ` · ${esc(aiNote)}` : ''}${MOCK ? ` · ${esc(t('common.sampleData'))}` : ''}</p>
        </div>`;
      } catch (err) {
        errorBlock(out, err, () => $$('[data-role="upload"]').requestSubmit());
      } finally {
        send.disabled = false;
        send.classList.remove('is-busy');
      }
    });
  }
  $('[data-role="verify-open"]').addEventListener('click', openVerify);

  make();
  return () => { closeSheet(); if (map) map.remove(); if (photoUrl) URL.revokeObjectURL(photoUrl); };
}
