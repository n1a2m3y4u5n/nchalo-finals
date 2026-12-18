// 공용 탑승권 컴포넌트: 예약 완료 화면(book.js)과 내 예약 목록(my.js)이 같은 함수로 같은 모양을 그린다.
// 값은 trip.js·my-ticket.js 한 곳에서 온다. 없는 칸은 그리지 않는다.
import { tt } from './i18n.js';
import { withTier } from './tier-word.js';
import { faceLabel } from './voucher.js';
import { esc, hm, dateLabel, people } from './format.js';
import { labelForName } from './place-label.js';
import { ordinal, startNameOf, startRowOf, exitWaveRowOf, departOf, homeArriveOf, homeSummaryOf, tripSpan, shortPlace } from './trip.js';
import { lastTrainBlock, dayText } from './my-ticket.js';
import { qrSvg } from './qr.js';

// 출발지 큰 글씨: "대학로스타릿홀"처럼 동네 이름으로 시작하는 공연장은 동네 이름만 크게 쓴다(전체 이름은 아래 줄)
const AREA_PREFIX = ['대학로', '홍대', '성수', '잠실', '강남', '신촌', '이태원', '건대', '합정', '연남', '여의도', '마포', '혜화', '을지로', '종로', '광화문', '명동', '용산', '왕십리', '삼성', '고척', '상암', '노원', '수원', '인천', '부산'];
export function areaPrefix(name) {
  const s = String(name || '');
  if (s.replace(/\s/g, '').length <= 5) return s;
  const hit = AREA_PREFIX.find((a) => s.startsWith(a));
  return hit || s;
}
/** 큰 글씨 칸 크기: 두 칸 중 긴 이름 글자 수로 정한다. 짧으면 CSS 그대로. */
export function bigFit(n) {
  if (n <= 4) return '';
  const px = n <= 5 ? 32 : n <= 6 ? 28 : n <= 8 ? 24 : 22;
  return ` style="font-size:${px}px;line-height:${px + 8}px"`;
}

const okT = (iso) => !!iso && !Number.isNaN(new Date(iso).getTime());
const kst = (iso) => { const d = new Date(new Date(iso).getTime() + 9 * 3600000); return Number.isNaN(d.getTime()) ? null : d; };
const monthDay = (iso) => { const d = okT(iso) && kst(iso); return d ? tt(`${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일`, dateLabel(iso)) : ''; };
const MARK_IMG = '<img src="assets/mark-ticket-sm.svg" alt="" width="28" height="20">';

/** 탑승권 순서 줄: 공연 끝(출발지, 차수 없음) → 가게 1차·2차… → 집 도착. */
function orderRows(b, failIndex = -1) {
  const p = b.package || {};
  const cks = b.checkins || [];
  const done = new Map(cks.map((c) => [c.stop_index, c]));
  const nowIdx = b.status === 'in_progress' && cks.length ? Math.max(...cks.map((c) => c.stop_index)) : null;
  const rows = [];
  const t0 = departOf(b);
  const sr = startRowOf(b);
  const ew = !b.departure && exitWaveRowOf(b); // 퇴장 순서(#688). 주최 측이 출구·시각을 따로 정했으면 그 줄을 쓴다
  if (ew) rows.push({ t: hm(t0 || ew.t), name: ew.more.length ? `${ew.text} · ${ew.more.join(' · ')}` : ew.text, sub: '', cls: 'start' });
  else if (t0 && sr.place) rows.push({ t: hm(t0), name: sr.text, sub: '', cls: 'start' });
  (p.stops || []).forEach((s, i) => {
    const c = done.get(s.index);
    const now = s.index === nowIdx;
    const sub = [ordinal(i), now ? tt('지금 여기', 'You are here') : null, c ? tt(`${hm(c.at)} 체크인`, `in ${hm(c.at)}`) : withTier(s, s.category), s.voucher_face ? faceLabel(s.voucher_face) : null].filter(Boolean).join(' · ');
    const bad = i === failIndex;
    rows.push({ t: okT(s.eta) ? hm(s.eta) : '', name: s.name, sub: bad ? tt(`${sub} · 마감`, `${sub} · full`) : sub, cls: bad ? 'bad' : now ? 'now' : c ? 'done' : '' });
  });
  const h = p.home;
  if (h && h.name && b.status !== 'cancelled') {
    const hs = homeSummaryOf(b);
    const at = hs.arriveIso || h.arrive_iso || h.arrive;
    rows.push({
      t: okT(at) ? hm(at) : (h.arrive || ''),
      name: h.name === '집' ? tt('집 도착', 'Home') : tt(`${h.name} 집 도착`, `Home, ${h.name}`),
      sub: hs.subText,
      cls: 'end',
    });
  }
  return rows;
}

/** 탑승권 오른쪽(모바일 아래) 떼는 칸: 결제 전은 한 줄 안내, 결제 후는 파란 QR·예약 번호, 완료·취소는 회색 칸. */
function stubHTML(b) {
  const live = b.status === 'confirmed' || b.status === 'in_progress';
  if (b.status === 'pending_payment') return `<div class="tk-stub tk-stub-pre"><p>${esc(tt('결제하면 QR이 나와요', 'Pay to get your QR'))}</p></div>`;
  if (b.status === 'cancelled') {
    const when = okT(b.cancelled_at) ? tt(`${monthDay(b.cancelled_at)} ${hm(b.cancelled_at)} 취소`, `Cancelled ${monthDay(b.cancelled_at)} ${hm(b.cancelled_at)}`) : tt('취소한 예약', 'Cancelled');
    const money = b.paid_at ? tt('결제 금액은 모두 돌려 드렸어요', 'Your payment was refunded in full') : tt('결제 전에 취소했어요', 'Cancelled before payment');
    return `<div class="tk-stub tk-stub-off">
      <p class="tk-off-note">${esc(when)}<br>${esc(money)}</p>
      <p class="tk-off-code num">${esc(tt('예약 번호', 'Booking no.'))} ${esc(b.code)}</p>
    </div>`;
  }
  if (b.status === 'completed') {
    return `<div class="tk-stub tk-stub-off">
      <p class="tk-off-note">${esc(tt('이용을 마쳤어요', 'Completed'))}</p>
      <p class="tk-off-code num">${esc(tt('예약 번호', 'Booking no.'))} ${esc(b.code)}</p>
    </div>`;
  }
  const qr = live && b.qr;
  return `<div class="tk-stub">
    ${qr ? `<div class="tk-qr" data-tour="my-qr"><div data-qr="${esc(b.qr.url)}"></div></div>` : ''}
    <div class="tk-code"><p class="tk-code-k">${esc(tt('예약 번호', 'Booking no.'))}</p><p class="tk-code-v num">${esc(b.code)}</p>
      ${qr ? `<p class="tk-code-n">${esc(tt('가게에서 이 QR을 보여 주세요', 'Show this QR at the shop'))}</p>` : ''}</div>
  </div>`;
}

/** 막차 한 줄(상자 없음): "시청역 2호선 막차 · 57분 여유"와 오른쪽 시각. */
function lastLineHTML(lt) {
  if (!lt) return '';
  const text = lt.time ? [lt.title, lt.margin].filter(Boolean).join(' · ') : [lt.title, lt.sub].filter(Boolean).join(' · ');
  return `<div class="tk-last${lt.time ? '' : ' plain'}"><p class="tk-last-h">${esc(text)}</p>${lt.time ? `<b class="tk-last-t num">${esc(lt.time)}</b>` : ''}</div>`;
}

/**
 * 공용 탑승권 HTML.
 * @param {object} b Booking 객체
 * @param {object} [opts]
 * @param {boolean} [opts.stub=true] 오른쪽/아래 QR 떼는 칸 표시 여부
 * @param {number} [opts.failIndex=-1] 마감된 가게 순번
 * @param {string} [opts.liveText=''] 진행 중일 때 붙이는 한 줄 (예: "지금 2차 만리성 · 21:06까지")
 * @param {string} [opts.href=''] 카드 전체를 누를 때 이동할 경로 (예: "#/my/b_xxx")
 */
export function ticketHTML(b, { stub = true, failIndex = -1, liveText = '', href = '' } = {}) {
  const p = b.package || {};
  const off = b.status === 'cancelled';
  const home = p.home && p.home.name ? p.home : null;
  const t0 = departOf(b);
  const t1 = homeArriveOf(b);
  const span = tripSpan(b);
  const prog = b.status === 'in_progress' || !!liveText;
  const start = startNameOf({ event_id: b.event_id, area: p.area, venue: p.origin && p.origin.name });
  const venue = p.origin && p.origin.name ? shortPlace(p.origin.name) : '';
  const facts = [
    t0 ? [tt('출발', 'Leave'), hm(t0)] : null,
    b.party_size ? [tt('인원', 'Party'), people(b.party_size)] : null,
    (p.stops || []).length ? [tt('가게', 'Shops'), tt(`${p.stops.length}곳`, `${p.stops.length}`)] : null,
    home ? [tt('귀가', 'Home'), t1 ? hm(t1) : (home.arrive || '—')] : null,
  ].filter(Boolean);
  const lt = off ? null : lastTrainBlock(b);
  const rows = orderRows(b, failIndex);
  const name = `${start} ${(p.stops || []).map((_, i) => i + 1).join('·')}${tt('차', '')}`;
  const startBig = areaPrefix(start);
  const homeBig = home ? (home.name === '집' ? tt('집', 'Home') : labelForName(home.name)) : '';
  const long = startBig.length + (home ? homeBig.length : 4) > 6 ? ' long' : '';
  // 이름이 길면 두 칸을 같은 크기로 줄이고(넘치면 ...), 전체 이름은 아래 작은 줄에 둔다
  const fit = bigFit(Math.max(startBig.length, home ? homeBig.length : 0));
  const homeSub = home && homeBig.length > 5 && home.name !== '집' ? `${home.name} · ${tt('집', 'Home')}` : tt('집', 'Home');
  const to = home
    ? `<div class="tk-end tk-to"><b class="tk-city${long}"${fit} title="${esc(home.name)}">${esc(homeBig)}</b><span class="tk-sub">${esc(homeSub)}</span></div>`
    : off ? '' : `<a class="tk-sethome" href="#/start"><span class="tk-plus" aria-hidden="true">+</span>${esc(tt('집 정하기', 'Set home'))}</a>`;
  const dIso = t0 || b.created_at;
  const dateStr = dIso ? dayText(dIso) : '';
  let headRight = '';
  if (off) headRight = `<span class="tk-head-r">${dateStr ? `<span class="tk-date">${esc(dateStr)}</span>` : ''}<span class="tk-flag">${esc(tt('취소됨', 'Cancelled'))}</span></span>`;
  else if (b.status === 'completed') headRight = `<span class="tk-head-r">${dateStr ? `<span class="tk-date">${esc(dateStr)}</span>` : ''}<span class="tk-date">${esc(tt('완료', 'Done'))}</span></span>`;
  else if (b.status === 'pending_payment' && stub) headRight = `<span class="tk-head-r">${dateStr ? `<span class="tk-date">${esc(dateStr)}</span>` : ''}<span class="tk-date">${esc(tt('결제 전', 'Not paid'))}</span></span>`;
  else if (dateStr) headRight = `<span class="tk-date">${esc(dateStr)}</span>`;
  return `<article class="tk${off ? ' tk-off' : ''}${href ? ' tk-link' : ''}" data-id="${esc(b.booking_id)}"${href ? ` data-href="${esc(href)}"` : ''} aria-label="${esc(name)}">
    <div class="tk-main">
      <div class="tk-head"><span class="tk-logo">${MARK_IMG}<b>${esc(tt('N차로 탑승권', 'N-charo boarding pass'))}</b></span>${headRight}</div>
      ${liveText ? `<p class="tk-live num">${esc(liveText)}</p>` : ''}
      <div class="tk-cols">
        <div class="tk-left">
          <div class="tk-route">
            <div class="tk-end tk-from"><b class="tk-city${long}"${fit} title="${esc(start)}">${esc(startBig)}</b>${venue && venue !== startBig ? `<span class="tk-sub">${esc(venue)}</span>` : ''}</div>
            <div class="tk-mid"><span class="tk-line${prog ? ' prog' : ''}" aria-hidden="true"><i></i>${MARK_IMG}<i></i></span></div>
            ${to}
          </div>
          <hr class="tk-rule">
          ${facts.length ? `<dl class="tk-facts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd class="num">${esc(v)}</dd></div>`).join('')}</dl>` : ''}
          ${span.text ? `<p class="tk-span" data-tick="dur">${esc(span.text)}</p>` : ''}
          ${lastLineHTML(lt)}
        </div>
        ${rows.length ? `<ol class="tk-order" aria-label="${esc(tt('오늘 밤 순서', 'Tonight'))}">${rows.map((r) => `<li class="${r.cls}"><b class="tk-t num">${esc(r.t || ' ')}</b><i class="tk-dot" aria-hidden="true"></i><span class="tk-nm"><b>${esc(r.name)}</b>${r.sub ? `<span>${esc(r.sub)}</span>` : ''}</span></li>`).join('')}</ol>` : ''}
      </div>
    </div>
    ${stub ? stubHTML(b) : ''}
  </article>`;
}

/** 화면 안의 모든 [data-qr] 칸에 체크인 QR SVG를 그린다. */
export function mountTicketQRs(root) {
  if (!root) return;
  root.querySelectorAll('[data-qr]').forEach((el) => {
    const url = el.dataset.qr;
    if (!url || el.dataset.qrReady === url) return;
    el.dataset.qrReady = url;
    qrSvg(url, tt('체크인 QR', 'Check-in QR'))
      .then((svg) => { if (el.isConnected) el.innerHTML = svg; })
      .catch(() => {
        if (el.isConnected) el.innerHTML = `<p class="caption">${esc(tt('QR을 그리지 못했어요. 예약 번호로 체크인해 주세요.', 'Could not draw the QR. Use the booking number to check in.'))}</p>`;
      });
  });
}
