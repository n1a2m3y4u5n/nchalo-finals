// 내 예약의 탑승권형 티켓 (Figma 86:627 / 86:730). 값은 모두 예약 API(Booking)에서 온다. 없는 칸은 그리지 않는다.
// 서버 예약에는 도착지(집) 이름·도착 시각이 아직 없다. package.home = {name, arrive}가 오면 쓰고, 없으면 막차 역·막차 시각으로 대신한다.
import { tt } from './i18n.js';
import { esc, hm, dateLabel, people, fixJosa, dayKey, diffMin } from './format.js';
import { ICON } from './ui.js';

export const ordinal = (i) => tt(`${i + 1}차`, `Stop ${i + 1}`);
const AREA = { jamsil: ['잠실', 'Jamsil'], mapo: ['마포', 'Mapo'], yeouido: ['여의도', 'Yeouido'] };
const station = (s) => (s ? (/역$/.test(s) ? s : tt(`${s}역`, `${s} Stn`)) : '');
const bare = (s) => String(s || '').replace(/역$/, '').replace(/\s*Stn\.?$/, '');

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());
export const homePlanOf = (b) => b.package.home_plan || (b.package.ride_home && b.package.ride_home.home_plan) || null;

/** 막차 시각(ISO). "00:20" 같은 문자열을 마감 시각의 날짜에 붙인다(자정을 넘기면 다음 날). 문자열이 없을 때만 detail.last_train_iso. */
export function lastTrainAt(hp) {
  if (!hp) return null;
  const d = hp.detail || {};
  const base = hp.leave_by || hp.depart;
  if (!hp.last_train || !base) return d.last_train_iso || null; // 표시 문자열(막차 HH:MM)과 어긋나지 않게 문자열을 먼저 쓴다
  let t = new Date(`${dayKey(base)}T${hp.last_train}:00+09:00`);
  if (Number.isNaN(t.getTime())) return null;
  if (t < new Date(base)) t = new Date(t.getTime() + 86400000);
  return t.toISOString();
}

/** 도착지: package.home이 있으면 그 이름과 도착 시각, 없으면 막차 역과 막차 시각(라벨이 다르다). */
export function destOf(b) {
  const home = b.package.home;
  if (home && home.name) {
    const at = home.arrive_iso || home.arrive || home.eta; // arrive 는 "HH:MM" 표시 문자열이라 ISO 를 먼저
    return { kind: 'home', name: bare(home.name), full: home.name, at: okT(at) ? at : null };
  }
  const hp = homePlanOf(b);
  if (hp && hp.mode === 'subway' && hp.station) return { kind: 'train', name: bare(hp.station), full: station(hp.station), at: lastTrainAt(hp) };
  return null;
}

export function durationText(a, z) {
  const m = diffMin(a, z);
  if (m === null || m <= 0) return '';
  return m >= 60 ? tt(`${Math.floor(m / 60)}시간 ${m % 60}분`, `${Math.floor(m / 60)} h ${m % 60} min`) : tt(`${m}분`, `${m} min`);
}

export function leftText(iso) {
  const m = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (!Number.isFinite(m)) return '';
  if (m > 0) return m >= 60 ? tt(`${Math.floor(m / 60)}시간 ${m % 60}분`, `${Math.floor(m / 60)} h ${m % 60} min`) : tt(`${m}분`, `${m} min`);
  if (m > -30) return tt('지금 출발', 'Leave now');
  return '';
}

const gateName = (g) => String(g || '').replace(/\s*출구$/, '').replace(/^Exit\s+/i, '');
const gateLabel = (g) => (/출구$/.test(g) ? g : tt(`${g} 출구`, `Exit ${g}`));

function orderRows(b) {
  const done = new Map((b.checkins || []).map((c) => [c.stop_index, c]));
  const rows = (b.package.stops || []).map((s, i) => {
    const c = done.get(s.index);
    return { t: okT(s.eta) ? hm(s.eta) : '', text: `${ordinal(i + 1)} ${s.name}`, done: !!c, note: c ? tt(`체크인 ${hm(c.at)}`, `Checked in ${hm(c.at)}`) : '' };
  });
  const hp = homePlanOf(b);
  const r = b.package.ride_home || {};
  if (hp && hp.mode === 'subway' && hp.station && hp.last_train) {
    const lines = ((hp.detail && hp.detail.lines) || []).join('·');
    rows.push({ t: hp.last_train, text: lines ? tt(`${station(hp.station)} ${lines}호선 막차`, `${station(hp.station)} line ${lines} last train`) : tt(`${station(hp.station)} 막차`, `Last train, ${station(hp.station)}`), last: true });
  } else if (hp && hp.mode === 'taxi_share' && r.depart) {
    rows.push({ t: hm(r.depart), text: tt('동승 택시 출발', 'Shared taxi leaves'), last: true });
  }
  const d = destOf(b);
  if (d && d.kind === 'home' && okT(d.at)) rows.push({ t: hm(d.at), text: tt(`${d.full} 도착`, `Arrive ${d.full}`) });
  return rows;
}

const MARK = '<svg viewBox="0 0 26 18" aria-hidden="true"><path d="M2 3h22v4.2a2.6 2.6 0 0 0 0 5.2V16H2v-3.6a2.6 2.6 0 0 0 0-5.2z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M17 4.5v9" stroke="currentColor" stroke-width="2" stroke-dasharray="1.8 2.4"/></svg>';
const ROUTE = '<svg viewBox="0 0 28 28" aria-hidden="true"><circle cx="14" cy="14" r="14" fill="#fff"/><circle cx="9.5" cy="18.5" r="2" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="18.5" cy="9.5" r="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M11.4 17.6c3-1 1.5-3.6 3-4.6 1.3-.9 2.6-.9 2.6-1.4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';

/** 예약 상태에 맞는 안내(티켓 위): 결제 대기, 배정 대기, 출발 문장. 티켓과 같은 화면에 있어야 할 말만. */
export function leadHTML(b, st) {
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  const d = b.departure;
  const pay = `<a class="btn btn-primary btn-cta btn-block" href="#/book/${encodeURIComponent(b.package.package_id)}/pay/${encodeURIComponent(b.booking_id)}">${esc(tt('결제하기', 'Pay now'))}</a>`;
  if (b.status === 'pending_payment') return `<p class="tk-msg">${esc(tt('결제를 마치면 QR이 나와요.', 'Finish the payment to get your QR.'))}</p>${pay}`;
  if (live && !d) return `<p class="tk-msg">${esc(tt('공연이 끝나기 전에 주최 측이 출발 시각과 출구를 정해 여기에 띄워요.', 'Before the show ends, the organiser sets your time and exit here.'))}</p>`;
  if (live && d) return `<p class="tk-msg" data-tick="msg">${esc(fixJosa(d.message))}</p>`;
  return `<p class="tk-state">${esc(st.label)}</p>`;
}

export function ticketHTML(b) {
  const p = b.package;
  const d = b.departure;
  const o = p.origin || {};
  const dest = destOf(b);
  const hp = homePlanOf(b);
  const first = (p.stops || [])[0];
  const area = AREA[p.area];
  // 큰 출발 글자와 작은 줄은 같은 곳: 첫 가게의 골목, 없으면 지역, 없으면 출발지 이름
  const bigFrom = bare((first && first.alley_name) || '') || (area ? tt(area[0], area[1]) : bare(o.name || '')) || '';
  const date = d ? d.depart_at : first && first.eta;
  const gate = d && d.gate ? gateName(d.gate) : '';
  const fromLabel = gate ? tt(`출발 · ${gateLabel(d.gate)}`, `From · ${gateLabel(d.gate)}`) : bigFrom ? tt(`출발 · ${bigFrom}`, `From · ${bigFrom}`) : '';
  const toLabel = dest ? (dest.kind === 'home' ? tt(`도착 · ${dest.full}`, `To · ${dest.full}`) : tt(`막차 · ${dest.full}`, `Last train · ${dest.full}`)) : '';
  const t0 = d && okT(d.depart_at) ? hm(d.depart_at) : '';
  const t1 = dest && dest.at ? hm(dest.at) : '';
  const dur = d && dest && dest.at ? durationText(d.depart_at, dest.at) : '';
  const facts = [
    b.party_size ? [tt('인원', 'Party'), people(b.party_size), ''] : null,
    gate ? [tt('출구', 'Exit'), gate, ''] : null,
    hp && hp.last_train && hp.mode === 'subway' ? [tt('막차', 'Last train'), hp.last_train, 'acc'] : null,
  ].filter(Boolean);
  const rows = orderRows(b);
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  return `<article class="tk" data-id="${esc(b.booking_id)}" aria-labelledby="bk-h-${esc(b.booking_id)}">
    <div class="tk-top">
      <div class="tk-head"><span class="tk-logo">${MARK}<b>N차로</b></span>${date ? `<b class="tk-date">${esc(dateLabel(date))}</b>` : ''}</div>
      ${fromLabel || toLabel ? `<div class="tk-names"><span>${esc(fromLabel)}</span><span>${esc(toLabel)}</span></div>` : ''}
      ${bigFrom ? `<div class="tk-route"><b class="tk-city">${esc(bigFrom)}</b>${dest ? `<span class="tk-line" aria-hidden="true"><i></i>${ROUTE}<i></i></span><b class="tk-city">${esc(dest.name)}</b>` : ''}</div>` : ''}
      ${t0 || t1 ? `<div class="tk-times num"><b data-tick="t0">${esc(t0)}</b><span data-tick="dur">${esc(dur)}</span><b data-tick="t1">${esc(t1)}</b></div>` : ''}
    </div>
    <div class="tk-body">
      <h2 id="bk-h-${esc(b.booking_id)}">${esc(p.title)}</h2>
      ${facts.length ? `<dl class="tk-facts">${facts.map(([k, v, c]) => `<div><dt>${esc(k)}</dt><dd class="num ${c}">${esc(v)}</dd></div>`).join('')}</dl>` : ''}
      ${rows.length ? `<ol class="tk-order" aria-label="${esc(tt('오늘 밤 순서', 'Tonight'))}">${rows.map((r) => `<li class="${r.last ? 'last' : ''}${r.done ? ' done' : ''}"><b class="tk-t num">${esc(r.t || ' ')}</b><i class="tk-dot" aria-hidden="true"></i><span class="tk-nm">${esc(r.text)}${r.note ? `<em>${esc(r.note)}</em>` : ''}</span></li>`).join('')}</ol>` : ''}
    </div>
    <div class="tk-perf" aria-hidden="true"><i></i><i></i></div>
    <div class="tk-stub">
      ${live && b.qr ? `<div class="tk-qr" data-qr="${esc(b.qr.url)}"></div>` : ''}
      <div class="tk-code"><p class="tk-code-k">${esc(tt('예약 번호', 'Booking no.'))}</p><p class="tk-code-v num">${esc(b.code)}</p>
        ${live && b.qr ? `<p class="tk-code-n">${esc(tt('거점에서 이 QR을 보여 주세요. 스캔이 안 되면 번호를 알려 주세요.', 'Show this QR at the shop. If it will not scan, read out the number.'))}</p>` : ''}</div>
    </div>
  </article>`;
}

/** 티켓 아래 두 칸: 모이는 곳(출구)과 출발까지. 출발 배정이 없으면 없다. */
export function metaCardsHTML(b) {
  const d = b.departure;
  if (!d || (b.status !== 'confirmed' && b.status !== 'in_progress')) return '';
  const left = leftText(d.depart_at);
  return `<div class="tk-cards">
    ${d.gate ? `<div class="tk-card"><p class="tk-card-k">${ICON.pin}${esc(tt('모이는 곳', 'Meet at'))}</p><p class="tk-card-v" data-tick="gate">${esc(gateLabel(d.gate))}</p></div>` : ''}
    ${left ? `<div class="tk-card"><p class="tk-card-k">${ICON.clock || ''}${esc(tt('출발까지', 'Leaves in'))}</p><p class="tk-card-v acc num" data-left="${esc(d.depart_at)}">${esc(left)}</p></div>` : ''}
  </div>`;
}

/** 2차 → 3차 한 칸: 도착 예정 시각과 걸어서 걸리는 시간(/api/route 결과가 오면 채운다). */
export function legCardHTML(b) {
  const s = (b.package.stops || []);
  if (s.length < 2 || !s[0].eta || !s[1].eta || (b.status !== 'confirmed' && b.status !== 'in_progress')) return '';
  const done = new Set((b.checkins || []).map((c) => c.stop_index));
  const tag = (x) => (done.has(x.index) ? `<span class="tk-leg-s done">${esc(tt('체크인 완료', 'Checked in'))}</span>` : `<span class="tk-leg-s">${esc(tt('자리 확보', 'Table held'))}</span>`);
  return `<section class="tk-leg" aria-label="${esc(`${ordinal(1)} → ${ordinal(2)}`)}">
    <h2>${esc(ordinal(1))} → ${esc(ordinal(2))}</h2>
    <div class="tk-leg-row">${tag(s[0])}<span class="tk-leg-mid"></span>${tag(s[1])}</div>
    <div class="tk-leg-row tk-leg-times num"><b>${esc(hm(s[0].eta))}</b><span class="tk-leg-walk" data-walk-min></span><b>${esc(hm(s[1].eta))}</b></div>
    <div class="tk-leg-row tk-leg-names"><b>${esc(s[0].name)}</b><b>${esc(s[1].name)}</b></div>
  </section>`;
}
