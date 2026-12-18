// 내 예약의 탑승권 (Figma 확인 10 · 217:465). 값은 모두 예약 API(Booking)에서 온다. 없는 칸은 그리지 않는다.
// 도착지는 집(package.home)뿐이다. 집이 없으면 막차 역으로 대신하지 않고 "집 정하기" 버튼을 둔다. 막차는 한 칸에 한 번만 보인다.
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

const gateLabel = (g) => (/출구$/.test(g) ? g : tt(`${g} 출구`, `Exit ${g}`));

// ------------------------------------------------------------------ 탑승권 (Figma 확인 10 · 217:465, 홈 탑승권 190:258과 같은 문법)
const WD = ['일', '월', '화', '수', '목', '금', '토'];
const kst = (iso) => { const d = new Date(new Date(iso).getTime() + 9 * 3600000); return Number.isNaN(d.getTime()) ? null : d; };
/** "12월 16일 수" */
export function dayText(iso) {
  const d = okT(iso) && kst(iso);
  return d ? tt(`${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일 ${WD[d.getUTCDay()]}`, dateLabel(iso)) : '';
}
const monthDay = (iso) => { const d = okT(iso) && kst(iso); return d ? tt(`${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일`, dateLabel(iso)) : ''; };
const lineText = (l) => (l == null || l === '' ? '' : /^\d+$/.test(String(l)) ? tt(`${l}호선`, `Line ${l}`) : String(l));
const MARK_IMG = '<img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20">';

/** 큰 출발 글자: 첫 가게 골목의 앞말("봉은사역 골목" → "봉은사"), 없으면 지역, 없으면 출발지. 작은 줄은 골목 이름 그대로. */
function fromOf(p) {
  const first = (p.stops || [])[0];
  const alley = String((first && first.alley_name) || '').split('(')[0].trim();
  if (alley) return { big: alley.replace(/역.*$/, '').split(/\s+/)[0] || alley, sub: alley };
  const area = AREA[p.area];
  if (area) return { big: tt(area[0], area[1]), sub: '' };
  return { big: bare((p.origin || {}).name || ''), sub: '' };
}

/**
 * 막차 한 칸(한 번만). 역·노선·방면·막차·여유. 수도권 집은 binding(#318)을 먼저, 지방 집(intercity)은 터미널 안내,
 * 집이 없으면 "집을 정하면 막차를 알려 드려요". 모르면 null.
 */
export function lastTrainBlock(b) {
  const hp = homePlanOf(b);
  const home = b.package.home;
  if (hp && hp.mode === 'intercity') {
    const t = hp.intercity || {};
    if (!t.terminal) return null;
    return { title: tt(`${t.terminal}까지 안내해요`, `We take you to ${t.terminal}`), sub: [t.kind, t.lines].filter(Boolean).join(' · ') + tt(' · 막차는 운영사 앱에서 확인해 주세요', ' · check the last departure with the operator') };
  }
  const d = (hp && hp.detail) || {};
  if (!home || !home.name) {
    const stn = (hp && hp.station) || d.station;
    const ln = (d.lines || []).map(lineText).filter(Boolean).join('·');
    return { title: tt('집을 정하면 막차를 알려 드려요', 'Set your home to see the last train'), sub: stn ? tt(`가까운 역은 ${station(stn)}${ln ? `(${ln})` : ''}이에요.`, `The nearest station is ${station(stn)}${ln ? ` (${ln})` : ''}.`) : '' };
  }
  const bd = hp && hp.binding && hp.binding.station && hp.binding.last_train ? hp.binding : null;
  const stn = bd ? bd.station : hp && hp.mode === 'subway' ? hp.station : null;
  const time = bd ? bd.last_train : hp && hp.last_train;
  if (!stn || !time) return null;
  const ln = bd ? lineText(bd.line) : (d.lines || []).map(lineText).filter(Boolean).join('·');
  const dir = bd ? bd.direction : (d.direction || hp.direction);
  const by = (bd && bd.leave_by) || hp.leave_by;
  const at = lastTrainAt({ ...hp, last_train: time, leave_by: by });
  const m = at && okT(by) ? diffMin(by, at) : null;
  return { title: tt(`${station(stn)} ${ln ? `${ln} ` : ''}막차`, `Last train, ${station(stn)}${ln ? ` ${ln}` : ''}`), dir: dir ? tt(`${bare(dir)} 방면`, `towards ${bare(dir)}`) : '', margin: m != null && m > 0 ? tt(`${m}분 여유`, `${m} min spare`) : '', time };
}

function orderRows(b) {
  const p = b.package;
  const cks = b.checkins || [];
  const done = new Map(cks.map((c) => [c.stop_index, c]));
  const nowIdx = b.status === 'in_progress' && cks.length ? Math.max(...cks.map((c) => c.stop_index)) : null;
  const rows = (p.stops || []).map((s, i) => {
    const c = done.get(s.index);
    const now = s.index === nowIdx;
    const sub = [ordinal(i + 1), now ? tt('지금 여기', 'You are here') : null, c ? tt(`${hm(c.at)} 체크인`, `in ${hm(c.at)}`) : s.category].filter(Boolean).join(' · ');
    return { t: okT(s.eta) ? hm(s.eta) : '', name: s.name, sub, cls: now ? 'now' : c ? 'done' : '' };
  });
  const h = p.home;
  if (h && h.name && b.status !== 'cancelled') {
    const at = h.arrive_iso || h.arrive;
    rows.push({ t: okT(at) ? hm(at) : (h.arrive || ''), name: h.name === '집' ? tt('집 도착', 'Home') : tt(`${h.name} 집 도착`, `Home, ${h.name}`),
      sub: h.station && h.walk_min != null ? tt(`${station(h.station)}에서 걸어서 ${h.walk_min}분`, `${h.walk_min} min walk from ${station(h.station)}`) : '', cls: 'end' });
  }
  return rows;
}

function stubHTML(b) {
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  if (b.status === 'cancelled') {
    const when = okT(b.cancelled_at) ? tt(`${monthDay(b.cancelled_at)} ${hm(b.cancelled_at)} 취소`, `Cancelled ${monthDay(b.cancelled_at)} ${hm(b.cancelled_at)}`) : tt('취소한 예약', 'Cancelled');
    const money = b.paid_at ? tt('결제 금액은 모두 돌려 드렸어요', 'Your payment was refunded in full') : tt('결제 전에 취소했어요', 'Cancelled before payment');
    return `<div class="tk-stub tk-stub-off">
      <p class="tk-stamp" role="img" aria-label="${esc(tt('취소됨', 'Cancelled'))}"><i></i><b aria-hidden="true">${esc(tt('취소됨', 'CANCELLED'))}</b><i></i></p>
      <p class="tk-off-note">${esc(when)}<br>${esc(money)}</p>
      <p class="tk-off-code num">${esc(tt('예약 번호', 'Booking no.'))} ${esc(b.code)}</p>
    </div>`;
  }
  const qr = live && b.qr;
  return `<div class="tk-stub">
    ${qr ? `<div class="tk-qr"><div data-qr="${esc(b.qr.url)}"></div></div>` : ''}
    <div class="tk-code"><p class="tk-code-k">${esc(tt('예약 번호', 'Booking no.'))}</p><p class="tk-code-v num">${esc(b.code)}</p>
      ${qr ? `<p class="tk-code-n">${esc(tt('거점에서 이 QR을 보여 주세요', 'Show this QR at the shop'))}</p>` : ''}</div>
  </div>`;
}

export function ticketHTML(b) {
  const p = b.package;
  const d = b.departure;
  const off = b.status === 'cancelled';
  const first = (p.stops || [])[0];
  const from = fromOf(p);
  const home = p.home && p.home.name ? p.home : null;
  const t0 = d && okT(d.depart_at) ? d.depart_at : first && okT(first.eta) ? first.eta : null;
  const t1 = home && okT(home.arrive_iso) ? home.arrive_iso : null;
  const dur = t0 && t1 ? durationText(t0, t1) : '';
  const prog = b.status === 'in_progress';
  const facts = [
    t0 ? [tt('출발', 'Leave'), hm(t0)] : null,
    b.party_size ? [tt('인원', 'Party'), people(b.party_size)] : null,
    (p.stops || []).length ? [tt('거점', 'Stops'), tt(`${p.stops.length}곳`, `${p.stops.length}`)] : null,
    home ? [tt('도착', 'Home'), t1 ? hm(t1) : (home.arrive || '—')] : null,
  ].filter(Boolean);
  const lt = off ? null : lastTrainBlock(b);
  const rows = orderRows(b);
  const name = `${from.sub || from.big} ${(p.stops || []).map((_, i) => i + 2).join('·')}${tt('차', '')}`;
  const to = home
    ? `<div class="tk-end tk-to"><b class="tk-city${from.big.length + home.name.length > 6 ? ' long' : ''}">${esc(home.name === '집' ? tt('집', 'Home') : home.name)}</b><span class="tk-sub">${esc(tt('집', 'Home'))}</span></div>`
    : off ? '' : `<a class="tk-sethome" href="#/start"><span class="tk-plus" aria-hidden="true">+</span>${esc(tt('집 정하기', 'Set home'))}</a>`;
  return `<article class="tk${off ? ' tk-off' : ''}" data-id="${esc(b.booking_id)}" aria-label="${esc(name)}">
    <div class="tk-main">
      <div class="tk-head"><span class="tk-logo">${MARK_IMG}<b>${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b></span>${t0 ? `<span class="tk-date">${esc(dayText(t0))}</span>` : ''}</div>
      <div class="tk-cols">
        <div class="tk-left">
          <div class="tk-route">
            <div class="tk-end"><b class="tk-city${from.big.length + (home ? home.name.length : 4) > 6 ? ' long' : ''}">${esc(from.big)}</b>${from.sub ? `<span class="tk-sub">${esc(from.sub)}</span>` : ''}</div>
            <div class="tk-mid"><span class="tk-line${prog ? ' prog' : ''}" aria-hidden="true"><i></i>${MARK_IMG}<i></i></span>${dur ? `<span class="tk-dur" data-tick="dur">${esc(dur)}</span>` : ''}</div>
            ${to}
          </div>
          <hr class="tk-rule">
          ${facts.length ? `<dl class="tk-facts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd class="num">${esc(v)}</dd></div>`).join('')}</dl>` : ''}
          ${lt ? `<div class="tk-last${lt.time ? '' : ' plain'}"><div><p class="tk-last-h">${esc(lt.title)}</p>${lt.time ? `<p class="tk-last-s">${esc(lt.dir)}${lt.dir && lt.margin ? ' · ' : ''}${lt.margin ? `<b>${esc(lt.margin)}</b>` : ''}</p>` : lt.sub ? `<p class="tk-last-s">${esc(lt.sub)}</p>` : ''}</div>${lt.time ? `<b class="tk-last-t num">${esc(lt.time)}</b>` : ''}</div>` : ''}
        </div>
        ${rows.length ? `<ol class="tk-order" aria-label="${esc(tt('오늘 밤 순서', 'Tonight'))}">${rows.map((r) => `<li class="${r.cls}"><b class="tk-t num">${esc(r.t || ' ')}</b><i class="tk-dot" aria-hidden="true"></i><span class="tk-nm"><b>${esc(r.name)}</b>${r.sub ? `<span>${esc(r.sub)}</span>` : ''}</span></li>`).join('')}</ol>` : ''}
      </div>
    </div>
    ${stubHTML(b)}
  </article>`;
}

/** 티켓 아래 두 칸: 모이는 곳(출구)과 출발까지. 출발 배정이 없으면 없다. */
export function metaCardsHTML(b) {
  const d = b.departure;
  if (!d || (b.status !== 'confirmed' && b.status !== 'in_progress')) return '';
  const left = leftText(d.depart_at);
  return `<div class="tk-cards">
    ${d.gate ? `<div class="tk-card"><p class="tk-card-k">${ICON.pin}${esc(tt('모이는 곳', 'Meet at'))}</p><p class="tk-card-v" data-tick="gate">${esc(d.exit && d.exit.name ? d.exit.name : gateLabel(d.gate))}</p></div>` : ''}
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
