// 내 예약 B안 "파란 탑승권, 상태가 색으로" (Figma 확인 18 · 278:898 출발 전 · 278:1006 끝난 뒤 · 279:2 PC).
// 출발 전: 파란 탑승권 위에 출발 시각·모이는 곳·한 줄 일정, 아래 흰 칸에 체크인 QR(누르지 않아도 보인다). 나머지는 접힌 칸.
// 끝난 뒤: 탑승권은 회색 한 줄로 접히고 후기는 한 곳씩. 값은 모두 예약 API에서 온다. 없는 칸은 그리지 않는다.
import { tt } from './i18n.js';
import { esc, hm, people, won, fixJosa } from './format.js';
import { ICON, openSheet } from './ui.js';
import { qrSvg } from './qr.js';
import { api } from './api.js';
import { stageMap, frame } from './stage.js';
import { lastTrainBlock, leftText, dayText } from './my-ticket.js';
import { ordinal, departOf } from './trip.js';

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());
const gateText = (g) => (/출구$/.test(g) ? g : tt(`${g} 출구`, `Exit ${g}`));
const exitOf = (d) => (d ? (d.exit && d.exit.name) || (d.gate ? gateText(d.gate) : '') : '');

const LOGO = '<svg class="pz-logo" viewBox="0 0 26 18" width="26" height="18" aria-hidden="true"><rect width="26" height="18" rx="5" fill="#fff"/><path d="M6 12.5C9.5 12.5 10.5 5.5 14 5.5C16.4 5.5 16.6 8.5 20 8.5" fill="none" stroke="#1f5bff" stroke-width="2.2" stroke-linecap="round"/></svg>';
const QR_ICON = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2.5v2.5H14zM18 18h2M18 14v2M14 19v1"/></svg>';
const UP = '<svg class="ico" viewBox="0 0 22 22" aria-hidden="true"><path d="M6.4 9.2v11h10.5a2 2 0 0 0 1.8-1.6L20 11.3a2 2 0 0 0-1.9-2.1h-5.3l.9-3.8a2.7 2.7 0 0 0-3.7-3.1z"/></svg>';
const DOWN = '<svg class="ico" viewBox="0 0 22 22" aria-hidden="true"><path d="M15.6 12.8v-11H5.1a2 2 0 0 0-1.8 1.6L2 10.7a2 2 0 0 0 1.9 2.1h5.3l-.9 3.8a2.7 2.7 0 0 0 3.7 3.1z"/></svg>';

/** 맨 위 문장: 출발까지 남은 시간. 출발 배정이 아직 없으면 그 사정을 한 문장으로. */
export function headText(iso) {
  const l = leftText(iso);
  if (!l) return '';
  return l === tt('지금 출발', 'Leave now') ? tt('지금 출발해요', 'Time to leave') : tt(`출발까지 ${l} 남았어요`, `Leaves in ${l}`);
}

/** 제목 아래 회색 한 줄: "12월 18일 금 · 2명". */
function subText(b) {
  const p = b.package;
  const first = (p.stops || [])[0];
  const day = departOf(b) || (first && okT(first.eta) ? first.eta : null);
  return [day ? dayText(day) : '', b.party_size ? people(b.party_size) : ''].filter(Boolean).join(' · ');
}

/** 탑승권 아래 회색 한 줄: 출발 배정 전에는 안내, 배정 뒤에는 출발까지 남은 시간. */
function noteText(b) {
  const d = b.departure;
  if (!d) return tt('출발 시각과 출구는 공연 끝나기 전에 알려 드려요', 'We will tell you the time and exit before the show ends');
  return headText(d.depart_at) || fixJosa(d.message || '');
}

/** 진행선 이름은 한 줄, 최대 6자(넘으면 …). 전체 이름은 아래 일정 목록에 있다. */
const clip = (n) => { const a = Array.from(String(n || '')); return a.length > 6 ? `${a.slice(0, 6).join('')}…` : a.join(''); };

/** 탑승권 한 줄 일정: 출발 · 가게마다 · 막차. 시각이 없는 칸은 뺀다. */
function colsOf(b, t0) {
  const cols = [];
  if (t0) cols.push({ t: hm(t0), n: tt('출발', 'Leave') });
  (b.package.stops || []).forEach((s) => { if (okT(s.eta)) cols.push({ t: hm(s.eta), n: s.name }); });
  const lt = lastTrainBlock(b);
  if (lt && lt.time) cols.push({ t: lt.time, n: tt('막차', 'Last train') });
  return cols;
}

/** 파란 탑승권 (278:905): 위 파란 칸 + 아래 흰 칸의 QR. 양쪽 홈은 화면 바탕색. */
function blueTicketHTML(b) {
  const d = b.departure;
  const p = b.package;
  const first = (p.stops || [])[0];
  const t0 = d && okT(d.depart_at) ? d.depart_at : null;
  const day = t0 || (first && okT(first.eta) ? first.eta : null);
  const ex = exitOf(d);
  const venue = p.origin && p.origin.name ? p.origin.name : '';
  const meet = ex ? tt(`${[venue, ex].filter(Boolean).join(' ')} 앞에서 모여요`, `Meet at ${[venue, ex].filter(Boolean).join(' ')}`) : '';
  const cols = colsOf(b, t0);
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  return `<article class="pz-tk" data-id="${esc(b.booking_id)}" aria-label="${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}">
    <div class="pz-up">
      <p class="pz-brand">${LOGO}<b>${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b><span class="pz-date">${esc([day ? dayText(day) : '', b.party_size ? people(b.party_size) : ''].filter(Boolean).join(' · '))}</span></p>
      ${t0 ? `<p class="pz-big num"><b>${esc(hm(t0))}</b><span>${esc(tt('출발', 'Leave'))}</span></p>` : ''}
      ${meet ? `<p class="pz-meet">${esc(meet)}</p>` : ''}
      ${cols.length > 1 ? `<ol class="pz-cols">${cols.map((c) => `<li><i aria-hidden="true"></i><b class="num">${esc(c.t)}</b><span title="${esc(c.n)}">${esc(clip(c.n))}</span></li>`).join('')}</ol>` : ''}
    </div>
    ${live && b.qr ? `<div class="pz-low"><div class="pz-qr" data-qr="${esc(b.qr.url)}"></div><p class="pz-code num">${esc(b.code)}</p><p class="pz-note">${esc(tt('가게에서 이 QR을 보여 주세요', 'Show this QR at the shop'))}</p></div>` : ''}
  </article>`;
}

const row = (cls, a, b2, c) => `<li class="${cls}"><b class="num">${esc(a)}</b><span>${esc(b2)}</span>${c ? `<em>${esc(c)}</em>` : ''}</li>`;

/** 오늘 일정 한 줄씩: 출발, 가게, 막차, 집 도착. */
function schedHTML(b) {
  const d = b.departure;
  const p = b.package;
  const lt = lastTrainBlock(b);
  const rows = [];
  if (d && okT(d.depart_at)) rows.push(row('', hm(d.depart_at), exitOf(d) ? tt(`${exitOf(d)} 앞에서 출발`, `Leave from ${exitOf(d)}`) : tt('출발', 'Leave')));
  (p.stops || []).forEach((s, i) => { if (okT(s.eta)) rows.push(row(`${(b.checkins || []).some((c) => c.stop_index === s.index) ? 'done' : ''}`, hm(s.eta), s.name, [ordinal(i), s.category].filter(Boolean).join(' · '))); });
  if (lt && lt.time) rows.push(row('', lt.time, lt.title, lt.margin || ''));
  const h = p.home;
  if (h && h.name && (h.arrive_iso || h.arrive)) rows.push(row('', okT(h.arrive_iso) ? hm(h.arrive_iso) : h.arrive, h.name === '집' ? tt('집 도착', 'Home') : tt(`${h.name} 집 도착`, `Home, ${h.name}`)));
  return rows.length ? `<ol class="pz-sched">${rows.join('')}</ol>` : '';
}

const line = (k, v) => `<p class="pz-kv"><span>${esc(k)}</span><b class="num">${esc(v)}</b></p>`;
/** 결제와 예약 번호. 서버가 준 값만. */
function payHTML(b) {
  const pr = b.price || {};
  return `<div class="pz-pay">${[
    pr.list_total != null ? line(tt('정가', 'List price'), won(pr.list_total)) : '',
    pr.saving ? line(tt('할인', 'Savings'), won(-pr.saving)) : '',
    pr.package_total != null ? line(tt('결제 금액', 'Paid'), won(pr.package_total)) : '',
    line(tt('예약 번호', 'Booking no.'), b.code),
  ].join('')}</div>`;
}

const fold = (label, value, inner, cls = '') => `<details class="pz-fold ${cls}"><summary><span class="pz-fl">${esc(label)}</span>${value ? `<span class="pz-fv num">${esc(value)}</span>` : ''}<span class="pz-chev">${ICON.chevR}</span></summary><div class="pz-fb">${inner}</div></details>`;
const cancelBtn = (b) => (b.status === 'confirmed' && !(b.checkins || []).length ? `<button type="button" class="btn-text pz-cancel" data-cancel="${esc(b.booking_id)}">${esc(tt('예약 취소', 'Cancel booking'))}</button>` : '');
const setHome = (b) => (!(b.package.home && b.package.home.name) && (b.status === 'confirmed' || b.status === 'in_progress')
  ? `<a class="pz-fold pz-link" data-sethome href="#/start"><span class="pz-fl">${esc(tt('집을 정하면 막차를 알려 드려요', 'Set your home to see the last train'))}</span><span class="pz-chev">${ICON.chevR}</span></a>` : '');

/** 출발 전(확정·진행 중) 화면. guide는 길 안내 입구 단추 HTML(#408). */
export function passHTML(b, { guide = '', warn = '' } = {}) {
  const pr = b.price || {};
  const total = pr.package_total != null ? won(pr.package_total) : '';
  const sched = schedHTML(b);
  const mobile = fold(sched ? tt('일정·결제', 'Schedule and payment') : tt('결제', 'Payment'), total, `${sched}${payHTML(b)}`, 'pz-m');
  const desk = fold(tt('결제와 예약 번호', 'Payment and booking no.'), total, payHTML(b));
  return `<div class="tk-wrap pz" data-id="${esc(b.booking_id)}">
    <div class="pz-l">
      <h1 class="pz-title">${esc(tt('오늘 밤 예약', 'Tonight'))}</h1>
      ${subText(b) ? `<p class="pz-sub">${esc(subText(b))}</p>` : ''}
      ${blueTicketHTML(b)}
      <p class="pz-note-l"${b.departure && headText(b.departure.depart_at) ? ` data-left="${esc(b.departure.depart_at)}" data-left-head="1"` : ''}>${esc(noteText(b))}</p>
      ${guide}
      ${warn}
    </div>
    <div class="pz-r">
      <div class="pz-map" data-pz-map aria-label="${esc(tt('오늘 동선 지도', 'Map of tonight'))}"></div>
      ${sched ? `<div class="pz-card pz-d">${sched}</div>` : ''}
      <div class="pz-card pz-d pz-folds">${desk}</div>
      <div class="pz-card pz-folds pz-mo">${mobile}${setHome(b)}</div>
      ${cancelBtn(b)}
    </div>
  </div>`;
}

const lastCheckin = (b) => [...(b.checkins || [])].sort((x, y) => String(y.at).localeCompare(String(x.at)))[0];

/** 끝난 뒤(278:1006): 사용한 탑승권 한 줄 + 후기 한 곳씩 + 접힌 칸. review는 reviewOneHTML 결과. */
export function doneHTML(b, { review = '' } = {}) {
  const pr = b.price || {};
  const lc = lastCheckin(b);
  const stop = lc && (b.package.stops || []).find((s) => s.index === lc.stop_index);
  const right = lc && okT(lc.at) ? [hm(lc.at), stop ? stop.name : ''].filter(Boolean).join(' ') : '';
  const seen = new Map((b.checkins || []).map((c) => [c.stop_index, c]));
  const visited = (b.package.stops || []).filter((s) => seen.has(s.index));
  const places = `<ol class="pz-sched">${visited.map((s) => row('done', okT(seen.get(s.index).at) ? hm(seen.get(s.index).at) : '', s.name, seen.get(s.index).discount_won ? tt(`${won(seen.get(s.index).discount_won)} 할인`, `${won(seen.get(s.index).discount_won)} off`) : '')).join('')}</ol>`;
  return `<div class="tk-wrap pz pz-done" data-id="${esc(b.booking_id)}">
    <h1 class="sr-only">${esc(tt('내 예약', 'My booking'))}</h1>
    <p class="pz-used">${LOGO.replace('class="pz-logo"', 'class="pz-logo grey"')}<span>${esc(tt('탑승권 사용 끝', 'Boarding pass used'))}</span>${right ? `<span class="pz-r1 num">${esc(right)}</span>` : ''}</p>
    <div data-role="review" class="pz-review">${review}</div>
    <div class="pz-card pz-folds">${fold(tt('결제와 할인', 'Payment and savings'), pr.package_total != null ? won(pr.package_total) : '', payHTML(b))}${visited.length ? fold(tt('다녀온 곳', 'Places you visited'), tt(`${visited.length}곳`, `${visited.length}`), places) : ''}</div>
  </div>`;
}

/** 체크인 QR을 크게 띄운다(이동 중 화면의 단추). */
export function openQrSheet(b) {
  if (!b.qr) return;
  const dlg = openSheet({ title: tt('체크인 QR', 'Check-in QR'), body: `<div class="pz-qr-big" data-qr="${esc(b.qr.url)}"></div><p class="pz-code num">${esc(b.code)}</p><p class="pz-note">${esc(tt('가게에서 이 QR을 보여 주세요. 스캔이 안 되면 예약 번호를 알려 주세요.', 'Show this QR at the shop. If it will not scan, read out the booking number.'))}</p>`, key: 'qr' });
  paintQr(dlg);
}

/** [data-qr] 칸마다 QR을 그린다. */
export function paintQr(root) {
  root.querySelectorAll('[data-qr]').forEach((el) => {
    qrSvg(el.dataset.qr, tt('체크인 QR', 'Check-in QR')).then((svg) => { if (el.isConnected) el.innerHTML = svg; })
      .catch(() => { el.innerHTML = `<p class="caption">${esc(tt('QR을 그리지 못했어요. 예약 번호로 체크인해 주세요.', 'Could not draw the QR. Use the booking number to check in.'))}</p>`; });
  });
}

/** PC 오른쪽 지도: 가게 핀과 가게 사이 걷는 길. 휴대폰 폭에서는 그리지 않는다. 정리 함수를 돌려준다. */
export function mountPassMap(root, b) {
  const el = root.querySelector('[data-pz-map]');
  if (!el || !window.matchMedia('(min-width: 1024px)').matches) return () => {};
  const stops = (b.package.stops || []).filter((s) => typeof s.lat === 'number' && typeof s.lng === 'number');
  const o = b.package.origin;
  const pts = [];
  if (o && typeof o.lat === 'number') pts.push([o.lat, o.lng]);
  stops.forEach((s) => pts.push([s.lat, s.lng]));
  if (pts.length < 2) { el.hidden = true; return () => {}; }
  const map = stageMap(el, { zoom: 15 });
  const L = window.L;
  if (!map) { el.hidden = true; return () => {}; }
  let alive = true;
  const pin = (ll, i) => L.marker(ll, { icon: L.divIcon({ className: 'wk-mk', html: `<span class="${i < 0 ? 'night' : 'blue'}">${i < 0 ? '' : i + 1}</span>`, iconSize: [32, 32], iconAnchor: [16, 16] }), interactive: false, keyboard: false }).addTo(map);
  if (o && typeof o.lat === 'number') pin([o.lat, o.lng], -1);
  stops.forEach((s, i) => pin([s.lat, s.lng], i));
  const fit = () => frame(map, pts, { top: 28, under: 28, side: 28, maxZoom: 16 });
  fit();
  const area = b.package.area || 'jamsil';
  const legs = [];
  if (o && typeof o.lat === 'number' && stops[0]) legs.push([{ lat: o.lat, lng: o.lng }, stops[0]]);
  stops.slice(0, -1).forEach((s, k) => legs.push([s, stops[k + 1]]));
  legs.forEach(([a, z]) => {
    api.route(area, a, z, 'walk').then((r) => {
      if (!alive || !r || !r.line) return;
      L.polyline(r.line, { className: 'rt-halo', weight: 10, interactive: false }).addTo(map);
      L.polyline(r.line, { className: 'rt', weight: 5, interactive: false }).addTo(map);
    }).catch(() => {});
  });
  return () => { alive = false; try { map.remove(); } catch (_) { /* 이미 지워짐 */ } };
}
